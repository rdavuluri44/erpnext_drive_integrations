package com.example.erp.app

import android.content.Context
import com.example.erp.core.Asserted
import com.example.erp.core.AuthFlow
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.Door
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.RekeyForm
import com.example.erp.core.RekeyReason
import com.example.erp.core.Signup
import com.example.erp.core.SignupForm
import com.example.erp.core.SignupState
import com.example.erp.core.SignIn
import com.example.erp.core.SignInConfig
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WebAuthn
import java.net.CookieManager
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URI
import java.net.URLDecoder
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.util.Base64
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog


/** Addresses are written from parts, so no host stands in the source as a link (repository rule). */
private const val WEB = "https:" + "//"

/**
 * The P82 sign-up, the key's enrolment and the app's own sign-in, through the real connection against a pretend
 * server on this computer that plays the ERP's `mobile_signup` (API.md 06100d2) and the sign-in service's flow API
 * (contract d6097fb) with their answers' exact shapes (numbers as numbers, base64url as text, Frappe's "message").
 * The key is a software stand-in ([keys]): the computer has no chip and no fingerprint; the camera is never started.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SignUpTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val rp = "sso.example.invalid"
    private val scope = KeyScope.of(rp)!!
    private val photo = "data:image/jpeg;base64," + Base64.getEncoder().encodeToString(ByteArray(2000) { 1 })
    private val form = SignupForm("name@example.invalid", "+91 90000 00000", "Ravi", "", photo)
    private val signupId = "S".repeat(40) + "abcdefgh"
    private val token = "3fa85f64-5717-4562-b3fc-2c963f66afa6"

    private class Request(val method: String, val target: String, val headers: Map<String, String>, val body: String) {
        val path: String get() = target.substringBefore('?')
        val query: String get() = target.substringAfter('?', "")
        val json: JSONObject get() = JSONObject(body)
        fun param(name: String): String? = query.split('&').firstOrNull { it.startsWith("$name=") }?.let { URLDecoder.decode(it.substringAfter('='), "UTF-8") }
    }

    private class Answer(val status: Int, val body: String = "{}", val headers: List<String> = emptyList())

    /** P395: a request that arrived, and nothing comes back. */
    private val NO_ANSWER = Answer(0)

    /** One loopback server, the ERP or the sign-in service; [route] answers each request. A failed check inside is kept in [errors]. */
    private inner class Pretend : AutoCloseable {
        private val socket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        val base: String = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
        val requests = CopyOnWriteArrayList<Request>()
        val errors = CopyOnWriteArrayList<Throwable>()

        @Volatile var route: (Request) -> Answer = { Answer(404) }

        init {
            thread(isDaemon = true) {
                while (!socket.isClosed) {
                    val client = try {
                        socket.accept()
                    } catch (e: java.io.IOException) {
                        break
                    }
                    client.use {
                        val input = it.getInputStream().bufferedReader(Charsets.UTF_8)
                        val first = input.readLine() ?: return@use
                        val headers = mutableMapOf<String, String>()
                        while (true) {
                            val line = input.readLine() ?: break
                            if (line.isEmpty()) break
                            headers[line.substringBefore(':').lowercase()] = line.substringAfter(':').trim()
                        }
                        val length = headers["content-length"]?.toInt() ?: 0
                        val chars = CharArray(length)
                        var read = 0
                        while (read < length) {
                            val n = input.read(chars, read, length - read)
                            if (n < 0) break
                            read += n
                        }
                        val request = Request(first.substringBefore(' '), first.split(' ')[1], headers, String(chars, 0, read))
                        requests += request
                        val answer = try {
                            route(request)
                        } catch (e: Throwable) { // an assertion of the pretend server: reported by the test, not lost here
                            errors += e
                            Answer(500)
                        }
                        if (answer === NO_ANSWER) return@use // the connection ends without a word
                        val bytes = answer.body.toByteArray()
                        val head = "HTTP/1.1 ${answer.status} Answer\r\nContent-Type: application/json\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n" +
                            answer.headers.joinToString("") { h -> "$h\r\n" } + "\r\n"
                        it.getOutputStream().apply { write(head.toByteArray() + bytes); flush() }
                    }
                }
            }
        }

        override fun close() = socket.close()
    }

    private lateinit var server: Pretend
    private lateinit var sso: Pretend
    private lateinit var account: Account
    private lateinit var desk: SignupDesk
    private val config get() = SignInConfig(server.base, "client-1", "erp.example.invalid", "/signed-in")

    /** The stand-in for the fingerprint and the chip: a software key per credential, kept here. */
    private inner class Keys : KeyAsk {
        val pairs = mutableMapOf<String, java.security.KeyPair>()
        var handle = ByteArray(0)
        var confirmedIds = mutableListOf<String>()
        var discarded = mutableListOf<String>()
        var confirmAnswer = true
        var cancelMaking = false
        var signTrouble: String? = null

        /** The look for the key got no answer below Android 12 ([KeyOutcome.Trouble.mayBeLost]). */
        var mayBeLost = false
        var notNamed = false
        var gone = false
        var asked = 0

        /** P395: the ID the assertion carries instead of the key's own. */
        var signsAs: ByteArray? = null

        /** P395: the fingerprint question of a sign-in stays open; its answer, already signed, comes when the test runs this. */
        var heldSign: (() -> Unit)? = null
        var holdSign = false

        override fun confirm(what: String, done: (Boolean, String?) -> Unit) {
            asked++
            assertEquals(Signup.CONFIRMATION, what)
            done(confirmAnswer, if (confirmAnswer) null else "Cancelled.")
        }

        val names = mutableListOf<String>()

        override fun make(request: CreateRequest, userName: String, done: (KeyOutcome<Created>) -> Unit) {
            asked++
            names += userName
            if (cancelMaking) return done(KeyOutcome.Cancelled)
            if (alreadyRegistered) return done(KeyOutcome.AlreadyRegistered)
            val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
            val id = ByteArray(32).also { java.security.SecureRandom().nextBytes(it) }
            pairs[WebAuthn.b64url(id)] = pair
            handle = request.userHandle
            val auth = WebAuthn.registrationData(request.rpId, request.aaguid, id, pair.public as ECPublicKey)
            val sig = Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(WebAuthn.signedBytes(auth, request.clientData.hash)) }.sign()
            done(KeyOutcome.Done(Created(id, request.clientData.json, auth, sig, listOf("leaf".toByteArray()))))
        }

        override fun sign(request: GetRequest, done: (KeyOutcome<Asserted>) -> Unit) {
            if (holdSign) {
                holdSign = false
                return sign(request) { outcome -> heldSign = { done(outcome) } }
            }
            asked++
            if (gone) return done(KeyOutcome.Gone)
            signTrouble?.let { return done(KeyOutcome.Trouble(it, mayBeLost)) }
            if (notNamed) return done(KeyOutcome.NotNamed)
            val (name, pair) = pairs.entries.single().toPair()
            val id = Base64.getUrlDecoder().decode(name)
            if (!request.allows(id)) return done(KeyOutcome.Gone)
            val auth = WebAuthn.assertionData(request.rpId, 1)
            val sig = Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(WebAuthn.signedBytes(auth, request.clientData.hash)) }.sign()
            done(KeyOutcome.Done(Asserted(signsAs ?: id, request.clientData.json, auth, sig, handle)))
        }

        override fun confirmed(credentialId: ByteArray): Boolean = pairs.containsKey(WebAuthn.b64url(credentialId)).also { if (it) confirmedIds += WebAuthn.b64url(credentialId) }

        override fun discard(credentialId: ByteArray): Boolean = (pairs.remove(WebAuthn.b64url(credentialId)) != null).also { if (it) discarded += WebAuthn.b64url(credentialId) }

        var givenUp = mutableListOf<String>()

        /** b109: true: the record cannot be removed this time (as AppKey's giveUp answering false). */
        var giveUpFails = false

        override fun giveUp(credentialId: ByteArray): Boolean {
            if (giveUpFails) return false
            if (pairs.remove(WebAuthn.b64url(credentialId)) != null) givenUp += WebAuthn.b64url(credentialId)
            return true
        }
    }

    private val keys = Keys()

    // ---- what the pretend server says (each test changes what it needs) ----
    private var statusState = "pending_identity"

    // The re-key's pretend answers (round 8): a status without a check code, a cue and the face check.
    private var rekeyStatus = false
    private val nonce = "N0nce_AbCdEfGhIjKlMn-Qr1"
    private var cueRoute: () -> Answer = { Answer(200, message("nonce" to nonce, "action" to "turn_left", "expires_at" to soon())) }
    private var faceRoute: () -> Answer = { Answer(200, message("signup_id" to signupId, "state" to "face_matched")) }
    private fun soon() = java.time.Instant.now().plusSeconds(100).truncatedTo(java.time.temporal.ChronoUnit.SECONDS).toString()
    private var handLink = false
    private var enrolRefusal: String? = null
    private var signInRefusal: String? = null
    private val challenge = ByteArray(32) { 4 }
    private val userHandle = ByteArray(32) { 6 }
    private var stateParam: String? = null

    private fun message(vararg fields: Pair<String, Any?>) = JSONObject().put("message", JSONObject(mapOf(*fields))).toString()

    private var promptFails = 0
    private var keyFails = 0
    private var finishedAnyway = false
    /** As authentik's `stage_ok`: a passed stage answers a plain 302 to the executor itself (FL19); [elsewhere] instead of it. */
    private var stageOk = false
    private var invitationPassed = false
    private var elsewhere: String? = null
    private var consent = false
    private var consented = false
    private var alreadyRegistered = false
    private var registersFor = "name@example.invalid"

    private fun erp(request: Request): Answer = when (request.path.removePrefix("/api/method/")) {
        Signup.REQUEST -> Answer(200, message("signup_id" to signupId, "check_code" to "042517", "state" to "pending_identity", "expires_at" to "2026-12-05T10:00:00Z"))
        Signup.REKEY_REQUEST -> Answer(200, message("signup_id" to signupId, "state" to "face_needed", "expires_at" to "2026-12-05T10:00:00Z"))
        Signup.REKEY_CUE -> cueRoute()
        Signup.REKEY_FACE -> faceRoute()
        Signup.STATUS -> Answer(
            200,
            message(
                *listOfNotNull(
                    "signup_id" to signupId, "state" to statusState, ("check_code" to "042517").takeUnless { rekeyStatus }, "expires_at" to "2026-12-05T10:00:00Z",
                    ("invitation_url" to "${WEB}erp.example.invalid/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment").takeIf { handLink.also { handLink = false } },
                ).toTypedArray(),
            ),
        )
        SignIn.AUTHORISE -> {
            request.param("state")?.let { stateParam = it }
            // The sign-in service's page for an unauthenticated person, then back here (contract 3a.1).
            if (request.param("again") == "1") Answer(302, headers = listOf("Location: ${WEB}erp.example.invalid/signed-in?code=code-1&state=$stateParam"))
            else Answer(302, headers = listOf("Location: ${sso.base}/if/flow/erp-sign-in/?next=%2Fapi%2Fmethod%2F" + SignIn.AUTHORISE))
        }
        SignIn.TOKEN -> Answer(200, """{"access_token": "access-1", "refresh_token": "refresh-1", "token_type": "Bearer", "expires_in": 3600}""")
        SignIn.BOOTSTRAP -> Answer(200, message("user" to "name@example.invalid", "full_name" to "Name", "contract" to SignIn.KNOWN_CONTRACTS.first()))
        else -> Answer(404)
    }

    private val csrf = "csrf-123"

    private fun webauthnRegistration() = JSONObject(
        mapOf(
            "component" to "ak-stage-authenticator-webauthn",
            "registration" to mapOf(
                "rp" to mapOf("id" to rp, "name" to "Sign-in"), "user" to mapOf("id" to WebAuthn.b64url(userHandle), "name" to registersFor, "displayName" to "Name"),
                "challenge" to WebAuthn.b64url(challenge), "pubKeyCredParams" to listOf(mapOf("type" to "public-key", "alg" to -7)),
                "excludeCredentials" to emptyList<Any>(), "authenticatorSelection" to mapOf("residentKey" to "required", "userVerification" to "required"), "attestation" to "direct",
            ),
        ),
    ).toString()

    private var sentKey: JSONObject? = null

    private fun signInService(request: Request): Answer = when {
        request.path.startsWith("/api/v3/flows/executor/") -> flow(request)
        // authentik's authorize after the flow: back to the ERP (contract 3a.4).
        // An explicit consent flow first when the test asks for one (the owner, b1b67a5: run it through, never prompt=consent).
        request.path == "/application/o/authorize/" && consent && !consented -> Answer(302, headers = listOf("Location: /if/flow/provider-consent/?next=%2Fapplication%2Fo%2Fauthorize%2F"))
        request.path == "/application/o/authorize/" -> Answer(302, headers = listOf("Location: ${server.base}/api/method/${SignIn.AUTHORISE}?again=1"))
        else -> Answer(404)
    }

    private fun flow(request: Request): Answer {
        val slug = request.path.removePrefix("/api/v3/flows/executor/").removeSuffix("/")
        val cookie = listOf("Set-Cookie: authentik_csrf=$csrf; Path=/")
        if (request.method == "POST") assertEquals("the CSRF header on every POST", csrf, request.headers["x-authentik-csrf"])
        if (slug == "provider-consent") {
            if (request.method == "GET") return Answer(200, """{"component": "ak-stage-consent", "token": "consent-1", "permissions": []}""", cookie)
            assertEquals("consent-1", request.json.getString("token"))
            consented = true
            return Answer(200, """{"component": "xak-flow-redirect", "to": "/application/o/authorize/?client_id=erp"}""")
        }
        if (slug == Signup.FLOW) {
            val again = Answer(302, body = "", headers = listOf("Location: " + (elsewhere ?: request.target)))
            if (request.method == "GET") {
                assertEquals("itoken=$token", request.param("query"))
                if (stageOk && !invitationPassed) return again.also { invitationPassed = true }
                // The same session opened again: authentik answers the step it is at.
                if (sentKey != null && finishedAnyway) return Answer(200, """{"component": "xak-flow-redirect", "to": "/if/user/"}""")
                if (sentKey != null && promptFails < 0) return Answer(200, """{"component": "ak-stage-access-denied", "error_message": "Invalid invite/invite not found"}""")
                if (sentKey != null) return Answer(200, """{"component": "ak-stage-prompt", "fields": [{"field_key": "app_key_attestation_object"}, {"field_key": "app_key_client_data"}]}""")
                return Answer(200, webauthnRegistration(), cookie)
            }
            val body = request.json
            return when (body.getString("component")) {
                "ak-stage-authenticator-webauthn" -> {
                    if (keyFails > 0) {
                        keyFails--
                        return Answer(502, "<html>Bad gateway</html>")
                    }
                    sentKey = body.getJSONObject("response")
                    if (stageOk) return again
                    Answer(200, """{"component": "ak-stage-prompt", "fields": [{"field_key": "app_key_attestation_object"}, {"field_key": "app_key_client_data"}]}""")
                }
                "ak-stage-prompt" -> {
                    if (promptFails > 0) {
                        promptFails--
                        return Answer(502, "<html>Bad gateway</html>")
                    }
                    val inner = sentKey!!.getJSONObject("response")
                    assertEquals("the same attestation again", inner.getString("attestationObject"), body.getString("app_key_attestation_object"))
                    assertEquals(inner.getString("clientDataJSON"), body.getString("app_key_client_data"))
                    if (stageOk) return again.also { finishedAnyway = true }
                    enrolRefusal?.let { Answer(200, """{"component": "ak-stage-access-denied", "error_message": "$it: the key did not pass"}""") }
                        ?: Answer(200, """{"component": "xak-flow-redirect", "to": "/if/user/"}""")
                }
                else -> Answer(400)
            }
        }
        // The sign-in flow (3a).
        if (request.method == "GET") {
            assertEquals("next=%2Fapi%2Fmethod%2F" + SignIn.AUTHORISE, request.param("query"))
            return Answer(200, """{"component": "ak-stage-identification", "user_fields": ["username", "email"]}""", cookie)
        }
        val body = request.json
        return when (body.getString("component")) {
            "ak-stage-identification" -> {
                assertEquals("name@example.invalid", body.getString("uid_field"))
                signInRefusal?.let { Answer(200, """{"component": "ak-stage-access-denied", "error_message": "$it"}""") }
                    ?: Answer(200, JSONObject(mapOf("component" to "ak-stage-authenticator-validate", "device_challenges" to listOf(mapOf("device_class" to "webauthn", "device_uid" to "1",
                        "challenge" to mapOf("challenge" to WebAuthn.b64url(challenge), "rpId" to rp, "allowCredentials" to keys.pairs.keys.map { mapOf("id" to it, "type" to "public-key") }, "userVerification" to "required"))))).toString())
            }
            "ak-stage-authenticator-validate" -> {
                val webauthn = body.getJSONObject("webauthn")
                assertEquals(WebAuthn.b64url(userHandle), webauthn.getJSONObject("response").getString("userHandle"))
                val clientData = JSONObject(String(Base64.getUrlDecoder().decode(webauthn.getJSONObject("response").getString("clientDataJSON"))))
                assertEquals("https://$rp", clientData.getString("origin"))
                assertEquals("webauthn.get", clientData.getString("type"))
                Answer(200, """{"component": "xak-flow-redirect", "to": "/application/o/authorize/?client_id=erp"}""")
            }
            else -> Answer(400)
        }
    }

    @Before
    fun start() {
        server = Pretend()
        sso = Pretend()
        server.route = ::erp
        sso.route = ::signInService
        app.getSharedPreferences(SignupStore.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        account = Account(app, config, "0.1.0", PhoneLock(app), Tracer())
        desk = opened()
    }

    /** P395: the pauses before the app read a step again by itself; no test waits for them. */
    private val pauses = mutableListOf<Long>()
    private var atPause: () -> Unit = {}

    /** The app opened (again): only what the phone keeps in its files is there. */
    private fun opened(invitations: Boolean = true, http: HttpTransport = HttpTransport(server.base, "0.1.0", sso.base)) =
        SignupDesk(app, account, http, scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() }, invitations = invitations, rest = { pauses += it; atPause() })

    @After
    fun stop() {
        Account.wipeStepFault = {}
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().clear().commit()
        server.close()
        sso.close()
        assertEquals("the pretend servers' own checks", emptyList<Throwable>(), server.errors + sso.errors)
    }

    private fun sent(path: String) = server.requests.filter { it.path == "/api/method/$path" }

    @Test
    fun theInstallIdIsMadeOnceAndKept() {
        val first = InstallId.of(app)
        assertTrue(Signup.installIdOk(first))
        assertEquals(first, InstallId.of(app))
        // Sign-out's wipe leaves it: only uninstalling removes it.
        SignupStore.forget(app)
        assertEquals(first, InstallId.of(app))
    }

    @Test
    fun aFormWithProblemsSendsNothingAndAsksNoFingerprint() {
        desk.send(form.copy(email = "nope", photo = null), keys)
        assertEquals(setOf("email", "photo"), desk.problems.keys)
        assertEquals(0, keys.asked)
        assertTrue(sent(Signup.REQUEST).isEmpty())
    }

    @Test
    fun aCancelledConfirmationSendsNothing() {
        keys.confirmAnswer = false
        desk.send(form, keys, size = 640 to 480)
        assertTrue(sent(Signup.REQUEST).isEmpty())
        assertEquals("Cancelled.", desk.trouble)
    }

    @Test
    fun theRequestGoesWithApiMdsFieldsAndTheCodeIsKept() {
        desk.send(form, keys, size = 640 to 480)
        val request = sent(Signup.REQUEST).single()
        assertNull("open: no token", request.headers["authorization"])
        val body = request.json
        assertEquals(setOf("email", "mobile", "first_name", "surname", "photo", "install_id", "confirmation_version", "request_id"), body.keys().asSequence().toSet())
        assertEquals("the request ID is also the tracking number", body.getString("request_id"), request.headers["x-request-id"])
        assertEquals(InstallId.of(app), body.getString("install_id"))
        assertEquals("042517", desk.record?.checkCode)
        assertEquals(desk.record, SignupStore(app).record)
        assertFalse(desk.form)
    }

    @Test
    fun aLostAnswerIsSentAgainWithTheSameRequestId() {
        server.route = { if (it.path == "/api/method/${Signup.REQUEST}") Answer(503, "<html>") else erp(it) }
        desk.send(form, keys, size = 640 to 480)
        assertNull(desk.record)
        assertNotNull(desk.trouble)
        server.route = { erp(it) }
        desk.send(form, keys, size = 640 to 480)
        val ids = sent(Signup.REQUEST).map { it.json.getString("request_id") }
        assertEquals(2, ids.size)
        assertEquals("the same request: done once", ids[0], ids[1])
    }

    @Test
    fun aRefusalSaysItsSentenceAndAMismatchSpendsTheId() {
        server.route = { if (it.path == "/api/method/${Signup.REQUEST}") Answer(417, """{"exc_type": "ValidationError", "code": "request_id_mismatch"}""") else erp(it) }
        desk.send(form, keys, size = 640 to 480)
        assertEquals(Signup.refusal("request_id_mismatch").sentence, desk.trouble)
        desk.send(form, keys, size = 640 to 480)
        val ids = sent(Signup.REQUEST).map { it.json.getString("request_id") }
        assertTrue("a new ID after the mismatch", ids[0] != ids[1])
    }

    @Test
    fun pollingReadsTheStateAndForgetsAnUnknownRequest() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "identity_confirmed"
        desk.poll(keys)
        val status = sent(Signup.STATUS).single().json
        assertEquals(signupId, status.getString("signup_id"))
        assertEquals(InstallId.of(app), status.getString("install_id"))
        assertEquals(SignupState.IDENTITY_CONFIRMED, desk.record?.state)
        server.route = { if (it.path == "/api/method/${Signup.STATUS}") Answer(404, """{"exc_type": "DoesNotExistError", "code": "not_found"}""") else erp(it) }
        desk.poll(keys)
        assertNull(desk.record)
        assertNull(SignupStore(app).record)
    }

    @Test
    fun approvedRunsTheEnrolmentAndSignsTheAppIn() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        desk.poll(keys)
        // The key's answer: the contract's shape and the exact client data with the sign-in host's origin.
        val response = sentKey!!
        assertEquals(response.getString("id"), response.getString("rawId"))
        assertEquals("platform", response.getString("authenticatorAttachment"))
        assertEquals("internal", response.getJSONObject("response").getJSONArray("transports").getString(0))
        val clientData = JSONObject(String(Base64.getUrlDecoder().decode(response.getJSONObject("response").getString("clientDataJSON"))))
        assertEquals("https://$rp", clientData.getString("origin"))
        assertEquals(WebAuthn.b64url(challenge), clientData.getString("challenge"))
        // The owner's AAGUID inside the attestation's authenticator data (contract 1, P173), sent again in the prompt step.
        val attestation = Base64.getUrlDecoder().decode(response.getJSONObject("response").getString("attestationObject"))
        val aaguid = WebAuthn.aaguid(KeyScope.AAGUID)!!
        assertTrue("the AAGUID is in the attestation", (0..attestation.size - 16).any { i -> attestation.copyOfRange(i, i + 16).contentEquals(aaguid) })
        // Taken: confirmed, the request done, and the sign-in ran at once with the same key.
        assertEquals(listOf(response.getString("id")), keys.confirmedIds.distinct())
        assertTrue(desk.hasKey)
        assertNull(SignupStore(app).record)
        assertEquals(1, sent(SignIn.TOKEN).size)
        assertTrue(account.door is Door.In)
        // Nothing of the invitation or the code was kept.
        val kept = app.getSharedPreferences(SignupStore.FILE, Context.MODE_PRIVATE).all.values.joinToString()
        assertFalse(kept.contains(token) || kept.contains("code-1"))
    }

    @Test
    fun fl19_authentiksPlain302sToTheExecutorAreFollowedToTheEnd() {
        stageOk = true
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        desk.poll(keys)
        assertTrue("the invitation's 302, then the key's, then the prompt's: each followed", invitationPassed && finishedAnyway)
        assertNotNull(sentKey)
        assertTrue(desk.hasKey)
        assertTrue(account.door is Door.In)
    }

    /**
     * b121 review: every step of the enrolment (open, the 302 follows, the key and the prompt) waits the enrolment's longer
     * limit; every step of the app's own sign-in that follows (its walk, the flow, the signature) keeps the normal one.
     */
    @Test
    fun onlyTheEnrolmentsStepsWaitTheLongerLimit() {
        stageOk = true
        val hops = java.util.concurrent.CopyOnWriteArrayList<Triple<Boolean, String, Boolean>>() // enrol, path, POST
        val recording = object : HttpTransport(server.base, "0.1.0", sso.base) {
            override fun hop(jar: CookieManager, address: String, json: Map<String, Any?>?, enrol: Boolean): com.example.erp.core.Page? {
                hops += Triple(enrol, java.net.URI(address).path, json != null)
                return super.hop(jar, address, json, enrol)
            }
        }
        desk = SignupDesk(app, account, recording, scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        desk.poll(keys)
        assertTrue(desk.hasKey)
        assertTrue(account.door is Door.In)
        val enrolment = hops.filter { it.second.endsWith("/${Signup.FLOW}/") }
        val signIn = hops.filterNot { it.second.endsWith("/${Signup.FLOW}/") }
        assertTrue("open and follows (GET), key and prompt (POST): $enrolment", enrolment.count { !it.third } >= 2 && enrolment.count { it.third } >= 2)
        assertTrue("every enrolment step: $enrolment", enrolment.all { it.first })
        assertTrue("the sign-in's walk and its signature POST: $signIn", signIn.any { !it.third } && signIn.any { it.third })
        assertTrue("no sign-in step: $signIn", signIn.none { it.first })
    }

    @Test
    fun fl19_a302AwayFromTheExecutorStopsAndIsNotFollowed() {
        stageOk = true
        elsewhere = "/if/user/"
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        desk.poll(keys)
        assertEquals(AuthFlow.UNKNOWN_STEP, desk.words)
        assertTrue("never opened", sso.requests.none { it.path == "/if/user/" })
        assertNull("no key was made", sentKey)
        assertEquals("unknown step: branch=redirect-off-executor status=302 body=no", ShadowLog.getLogsForTag("KeyFlow").single { it.msg.startsWith("unknown step") }.msg)
    }

    @Test
    fun aRefusedKeyIsDeletedAndTheInvitationIsSpent() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        enrolRefusal = "APP_KEY_REFUSED"
        desk.poll(keys)
        assertEquals(1, keys.discarded.size)
        assertFalse(desk.enrolling)
        assertFalse(desk.hasKey)
        assertEquals(com.example.erp.core.FlowRefusal.KEY.sentence, desk.words)
        assertTrue("no sign-in was tried", sent(SignIn.TOKEN).isEmpty())
    }

    @Test
    fun aCancelledFingerprintKeepsTheInvitationForMakeMyKey() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        keys.cancelMaking = true
        desk.poll(keys)
        assertTrue(desk.enrolling)
        assertEquals(SignupDesk.NOT_MADE, desk.trouble)
        keys.cancelMaking = false
        desk.makeAgain(keys)
        assertTrue(desk.hasKey)
        assertEquals("the invitation was opened once", 1, sso.requests.count { it.path.endsWith("/${Signup.FLOW}/") && it.method == "GET" })
    }

    @Test
    fun anInvitationLinkForNoRequestOfThisPhoneIsNotUsed() {
        // A real build (no test invitations): not used, signed out as signed in.
        val real = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() }, invitations = false)
        assertTrue(real.link("${WEB}erp.example.invalid/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment", keys))
        assertEquals(SignupDesk.NOT_ASKED, real.trouble)
        assertNull(real.offered)
        assertTrue(server.requests.isEmpty() && sso.requests.isEmpty())
        assertFalse("another link is not the sign-up's", desk.link("${WEB}erp.example.invalid/signed-in?code=1", keys))
        // Nor while this phone's request still waits for the project manager (second review: an invitation slipped in).
        desk.send(form, keys, size = 640 to 480)
        assertTrue(desk.link("${WEB}erp.example.invalid/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment", keys))
        assertEquals(SignupDesk.NOT_ASKED, desk.trouble)
        assertTrue(sso.requests.isEmpty())
    }

    private val inviteLink get() = "${WEB}erp.example.invalid/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment"

    /** b102: a test build makes the key from an administrator's invitation without a request of its own, by the sign-up's steps. */
    @Test
    fun aTestBuildMakesTheKeyFromAnAdministratorsInvitation() {
        org.robolectric.shadows.ShadowLog.clear()
        val given = Signup.invitation(inviteLink, "erp.example.invalid")!!
        assertFalse("never printed", given.toString().contains(token))
        desk.testInvitation(given, keys)
        assertNull(desk.trouble)
        assertEquals("the fingerprint question names the invitation's account", listOf("name@example.invalid"), keys.names)
        assertNotNull(sentKey)
        assertTrue(desk.hasKey)
        assertFalse(desk.enrolling)
        assertTrue("signed in at once with the new key", account.door is Door.In)
        assertTrue("no request was sent", sent(Signup.REQUEST).isEmpty() && sent(Signup.STATUS).isEmpty())
        // The token is in no log and in nothing kept.
        assertTrue(org.robolectric.shadows.ShadowLog.getLogs().none { token in (it.msg ?: "") || token in (it.throwable?.toString() ?: "") })
        val kept = (app.getSharedPreferences(SignupStore.FILE, Context.MODE_PRIVATE).all.values + app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).all.values).joinToString()
        assertFalse(kept.contains(token))
    }

    /** b102: another person's data is named first and wiped only on the tap, as on the sign-up's path (Account S24). */
    @Test
    fun aTestInvitationForAnotherPersonWipesOnlyAfterTheTap() {
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "other@example.invalid").commit()
        desk.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertEquals("other@example.invalid", desk.erases)
        assertEquals("nothing made before the tap", 0, keys.pairs.size)
        desk.makeAgain(keys)
        assertNull(desk.erases)
        assertTrue(desk.hasKey)
        assertEquals("name@example.invalid", account.user)
    }

    /** b102 review 1: a phone that holds its key takes no second invitation (its confirmed key's record would be replaced). */
    @Test
    fun aPhoneThatHoldsItsKeyTakesNoSecondInvitation() {
        desk.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertTrue(desk.hasKey)
        val requests = sso.requests.size
        val name = SignupStore(app).name
        desk.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertEquals(SignupDesk.ALREADY_HOLDS, desk.trouble)
        assertTrue(desk.hasKey)
        assertEquals(name, SignupStore(app).name)
        assertEquals("one key", 1, keys.pairs.size)
        assertEquals("nothing went to the login service", requests, sso.requests.size)
    }

    /** b102 review 2: a link one person opened is not offered to the next after a wipe (sign-out, another person). */
    @Test
    fun aWipeTakesTheOfferedLinkWithIt() {
        approve()
        assertTrue(desk.link(inviteLink, keys))
        assertNotNull(desk.offered)
        account.forgetEarlier("someone-else@example.invalid") // the wipe of another person's sign-in
        assertNull(desk.offered)
        assertTrue(desk.link(inviteLink, keys))
        assertNotNull("b121: offered again signed out, only on its own new opening", desk.offered)
        desk.keyLost()
        assertNull(desk.offered)
    }

    /** b102 review 3: after the erase tap the earlier person's closed request goes with the wipe; it is not kept again. */
    @Test
    fun theEarlierPersonsClosedRequestIsNotKeptAfterTheWipe() {
        SignupStore(app).keep(com.example.erp.core.SignupRecord(signupId, "042517", SignupState.REFUSED, java.time.Instant.parse("2026-12-05T10:00:00Z")))
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "other@example.invalid").commit()
        val fresh = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        assertEquals(SignupState.REFUSED, fresh.record?.state)
        fresh.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertEquals("other@example.invalid", fresh.erases)
        fresh.makeAgain(keys)
        assertTrue(fresh.hasKey)
        assertNull(fresh.record)
        assertNull(SignupStore(app).record)
    }

    /**
     * b121 (Samsung, 16 Dec): the erase before a key for another person never touches the flow's own session: the key
     * goes to the same executor with the flow's cookie after the wipe, and is taken. A name in another case is the same
     * person; a name with a non-ASCII letter is another person.
     */
    @Test
    fun theKeyAfterTheEraseGoesInTheFlowsOwnSession() {
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "other@example.invalid").commit()
        val fresh = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        fresh.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertEquals("other@example.invalid", fresh.erases)
        val opened = sso.requests.last { it.method == "GET" && it.path.endsWith("/${Signup.FLOW}/") }
        fresh.makeAgain(keys)
        assertFalse("the earlier person was wiped (the new one signed in after the key)", account.user == "other@example.invalid")
        val sent = sso.requests.first { it.method == "POST" && it.path.endsWith("/${Signup.FLOW}/") }
        assertEquals("the same executor", opened.target, sent.target)
        assertTrue("the flow's cookie after the wipe", sent.headers["cookie"].orEmpty().contains("authentik_csrf=$csrf"))
        assertTrue(fresh.hasKey)
        assertFalse(Account.samePerson("a@example.invalid", "b@example.invalid"))
        assertTrue(Account.samePerson("A@Example.INVALID", "a@example.invalid"))
        assertFalse("a non-ASCII letter is never the same", Account.samePerson("İlker", "i̇lker"))
        assertFalse(Account.samePerson("ilker", "ılker"))
    }

    /** b121: the names are compared with Locale.ROOT, never the phone's language (Turkish lower-cases I to a dotless i). */
    @Test
    fun theSamePersonUnderATurkishPhoneLanguage() {
        val before = java.util.Locale.getDefault()
        try {
            java.util.Locale.setDefault(java.util.Locale.forLanguageTag("tr"))
            assertTrue(Account.samePerson("ILKER@example.invalid", "ilker@example.invalid"))
            assertFalse(Account.samePerson("ILKER@example.invalid", "ilkir@example.invalid"))
        } finally {
            java.util.Locale.setDefault(before)
        }
    }

    /**
     * b121 (Samsung, 16 Dec, third run): signed out, the tap on the invitation page sends its first step to the sign-in
     * service's executor with the invitation (the build's own sign-in host, never one from a start answer).
     */
    @Test
    fun signedOutTheInvitationsFirstStepGoesToTheSignInService() {
        assertNull(account.user)
        assertTrue(desk.link(inviteLink, keys))
        desk.testInvitation(desk.offered!!, keys)
        val first = sso.requests.first()
        assertEquals("GET", first.method)
        assertEquals("/api/v3/flows/executor/${Signup.FLOW}/", first.path)
        assertEquals("itoken=$token", first.param("query"))
        assertTrue("nothing to the ERP before it", server.requests.none { it.path.contains(Signup.STATUS) })
        assertTrue(desk.hasKey)
    }

    /** b102 review 4: signed in, with this phone's own request still pending, a link is not offered. */
    @Test
    fun aLinkWhileTheOwnRequestIsPendingIsNotOffered() {
        approve()
        desk.send(form, keys, size = 640 to 480)
        assertEquals(SignupState.PENDING_IDENTITY, desk.record?.state)
        assertNotNull(account.user)
        assertTrue(desk.link(inviteLink, keys))
        assertEquals(SignupDesk.NOT_ASKED, desk.trouble)
        assertNull(desk.offered)
    }

    /** b102: never while this phone's own request is open (its invitation comes from `status`). */
    @Test
    fun aTestInvitationIsNotTakenWhileTheOwnRequestIsOpen() {
        desk.send(form, keys, size = 640 to 480)
        desk.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertEquals(SignupDesk.NOT_ASKED, desk.trouble)
        assertTrue(sso.requests.isEmpty())
    }

    /** b102: a real build ([SignupDesk] without invitations) takes no administrator's invitation, by the page or the link. */
    @Test
    fun aRealBuildTakesNoAdministratorsInvitation() {
        approve() // signed in, the request done: what would open the test page in a test build
        val requests = sso.requests.size
        val real = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() }, invitations = false)
        assertTrue(real.link(inviteLink, keys))
        assertEquals(SignupDesk.NOT_ASKED, real.trouble)
        assertNull(real.offered)
        real.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertEquals(SignupDesk.NOT_ASKED, real.trouble)
        assertFalse(real.enrolling)
        assertEquals("nothing went to the login service", requests, sso.requests.size)
    }

    /**
     * b102, b121: in a test build with no open request the link waits for the test page, signed out (b121, Samsung 16 Dec:
     * the Welcome screens read it as a sign-up's link) as signed in; nothing is used before the tap. A wrong one does not.
     */
    @Test
    fun aTestBuildSendsTheLinkToTheTestPageSignedOutAndSignedIn() {
        assertNull(account.user)
        assertTrue(desk.link(inviteLink, keys))
        assertNull(desk.trouble)
        assertEquals(token, desk.offered?.token)
        assertFalse(desk.enrolling)
        assertTrue("nothing is used before the tap", server.requests.isEmpty() && sso.requests.isEmpty())
        desk.dropOffered() // Back on the page: the link goes, unused
        assertNull(desk.offered)
        assertTrue(server.requests.isEmpty() && sso.requests.isEmpty())
        approve()
        val requests = sso.requests.size
        desk.trouble = null
        assertTrue(desk.link(inviteLink, keys))
        assertNull(desk.trouble)
        assertEquals(token, desk.offered?.token)
        assertEquals("nothing runs before the tap", requests, sso.requests.size)
        // Wrong path, query or flow: not taken; another host is not an invitation link at all.
        for (bad in listOf(
            "${WEB}erp.example.invalid/erp-mobile-invite?itoken=$token&flow=erp-mobile-enrollment",
            "${WEB}erp.example.invalid/erp-mobile-invite/#itoken=$token&flow=erp-mobile-enrollment",
            "${WEB}erp.example.invalid/erp-mobile-invite#itoken=$token&flow=default-enrollment",
        )) {
            assertTrue(bad, desk.link(bad, keys))
            assertEquals(bad, SignupDesk.NOT_ASKED, desk.trouble)
            assertNull(bad, desk.offered)
        }
        assertFalse(desk.link("${WEB}other.example.invalid/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment", keys))
        assertNull(Signup.invitation("${WEB}other.example.invalid/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment", "erp.example.invalid"))
        assertEquals(requests, sso.requests.size)
    }

    private fun approve() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        desk.poll(keys)
    }

    /** The owner's P1 (4b916c8): a lost `status` answer; the next poll gets the same link once more and the key is made. */
    @Test
    fun aLostStatusAnswerIsAskedAgainAndTheLinkComesOnceMore() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        server.route = { if (it.path == "/api/method/${Signup.STATUS}") Answer(502, "<html>Bad gateway</html>") else erp(it) }
        desk.poll(keys)
        assertEquals(SignupDesk.CANNOT_CHECK, desk.trouble)
        assertEquals(Signup.POLL_SLOW_MS, desk.pollMs)
        assertFalse(desk.enrolling)
        server.route = ::erp // the server hands the same invitation once more to this install
        desk.poll(keys)
        assertTrue(desk.hasKey)
        assertEquals(2, sent(Signup.STATUS).size)
    }

    @Test
    fun theFingerprintQuestionNamesTheAccountAndALinkDuringTheEnrolmentIsNotUsed() {
        keys.cancelMaking = true
        approve()
        assertEquals(listOf("name@example.invalid"), keys.names)
        assertTrue(desk.link("${WEB}erp.example.invalid/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment", keys))
        assertEquals(SignupDesk.ALREADY_MAKING, desk.trouble)
        assertEquals(1, sso.requests.count { it.method == "GET" })
    }

    @Test
    fun aGatewayFailureDuringTheEnrolmentKeepsTheInvitationAndMakeMyKeyGoesOn() {
        promptFails = 1
        approve()
        assertTrue(desk.enrolling)
        assertEquals("true when the key was made and sent (N5)", KeyFlow.KEY_SENT_LOST, desk.trouble)
        desk.makeAgain(keys)
        assertTrue(desk.hasKey)
        assertEquals("one key made", 1, keys.pairs.size)
        assertTrue(account.door is Door.In)
    }

    /** Second review, S1: each "Make my key" counts its own steps, so many lost answers never spend the invitation. */
    @Test
    fun manyLostAnswersNeverReachTooManySteps() {
        promptFails = com.example.erp.core.AuthFlow.MOST_HOPS + 4
        approve()
        repeat(com.example.erp.core.AuthFlow.MOST_HOPS + 3) {
            desk.makeAgain(keys)
            assertTrue("the invitation is kept at retry $it", desk.enrolling)
            assertEquals(KeyFlow.KEY_SENT_LOST, desk.trouble)
        }
        desk.makeAgain(keys)
        assertTrue(desk.hasKey)
        assertEquals("one key made", 1, keys.pairs.size)
    }

    /** FL18, the owner b1b67a5: the key's answer lost; the same session asks for a new key, and the unsent one is deleted. */
    @Test
    fun aLostKeyAnswerMakesANewKeyAndDeletesTheUnsentOne() {
        keyFails = 1
        approve()
        assertTrue(desk.enrolling)
        assertEquals(1, keys.pairs.size + keys.discarded.size)
        desk.makeAgain(keys)
        assertEquals("the unsent key deleted", 1, keys.discarded.size)
        assertEquals("the new key kept", 1, keys.pairs.size)
        assertTrue(desk.hasKey)
    }

    /** FL18: the prompt step's answer lost, but the service had finished: the session answers xak-flow-redirect. */
    @Test
    fun aLostPromptAnswerOfAFinishedEnrolmentIsEnrolled() {
        promptFails = 1
        approve()
        finishedAnyway = true
        desk.makeAgain(keys)
        assertTrue(desk.hasKey)
        assertEquals(1, keys.confirmedIds.distinct().size)
        assertTrue(account.door is Door.In)
    }

    /** FL18, P395: a new attempt (the session gone) keeps the key of the unfinished one until the service asks for a new key. */
    @Test
    fun aNewInvitationDeletesTheOldKeyWhenTheServiceAsksForANewOne() {
        promptFails = 9
        approve()
        assertEquals(1, keys.pairs.size)
        // The app's process ended: the session and the invitation are gone; the admin approves again.
        desk = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        promptFails = 0
        sentKey = null
        handLink = true
        desk.poll(keys)
        assertEquals("the unfinished key deleted: the service asked for a new one", 1, keys.discarded.size)
        assertTrue(desk.hasKey)
        assertEquals("one key at a time", 1, keys.pairs.size)
    }

    // ---- P395: the sign-up survives a second start and a lost answer ----

    private val flowPath = "/api/v3/flows/executor/${Signup.FLOW}/"
    private fun flowSent(method: String) = sso.requests.filter { it.path == flowPath && it.method == method }
    private fun components() = flowSent("POST").map { it.json.getString("component") }

    /** The service took the key and finished, and nothing of that ever came back. Answers the key's ID. */
    private fun takenWithoutAnswer(start: () -> Unit): String {
        sso.route = { if (it.path == flowPath && sentKey != null) NO_ANSWER else signInService(it) }
        start()
        assertEquals(KeyFlow.KEY_SENT_LOST, desk.trouble)
        val id = WebAuthn.b64url(SignupStore(app).keyId!!)
        assertEquals("the service holds this key", id, sentKey!!.getString("id"))
        return id
    }

    private fun flowRefuses(words: String) {
        sso.route = { if (it.path == flowPath) Answer(200, JSONObject(mapOf("component" to "ak-stage-access-denied", "error_message" to words)).toString()) else signInService(it) }
    }

    private val invite get() = Signup.invitation(inviteLink, "erp.example.invalid")!!

    /** The same link opened again after the app was closed: the service says it was used already. */
    private fun linkOpenedAgain(): String {
        val key = takenWithoutAnswer { desk.testInvitation(invite, keys) }
        desk = opened()
        flowRefuses("Invalid invite/invite not found")
        assertTrue(desk.link(inviteLink, keys))
        desk.testInvitation(desk.offered!!, keys)
        return key
    }

    /** Point 1: whatever a second start is answered but "make a new key", the key the service may hold stays. */
    @Test
    fun p395_aSecondStartKeepsTheKeyTheServiceMayHold() {
        val key = takenWithoutAnswer { desk.testInvitation(invite, keys) }
        for (answer in listOf("APP_KEY_INVITATION_REFUSED: expired", "Invalid invite/invite not found", "something else")) {
            desk = opened()
            flowRefuses(answer)
            desk.testInvitation(invite, keys)
            assertFalse(answer, desk.enrolling)
            assertEquals(answer, emptyList<String>(), keys.discarded + keys.givenUp)
            assertEquals(answer, key, SignupStore(app).keyId?.let { WebAuthn.b64url(it) })
        }
        assertNull("and it signs no document", SignupStore.enrolledKey(app))
        assertFalse(desk.hasKey)
    }

    /** Point 1, an own request: approved once more, no signal at the new start: the server's "enrolled" finds the key. */
    @Test
    fun p395_aNewApprovalWithoutSignalKeepsTheKeyAndEnrolledFindsIt() {
        val key = takenWithoutAnswer { approve() }
        desk = opened()
        handLink = true
        sso.route = { NO_ANSWER }
        desk.poll(keys)
        assertEquals(setOf(key), keys.pairs.keys)
        desk = opened()
        statusState = "enrolled"
        desk.poll(keys)
        assertTrue(desk.hasKey)
        assertEquals(listOf(key), keys.confirmedIds)
    }

    /** Point 1: the service names the account's keys and this one is not among them: it goes, and the person is told. */
    @Test
    fun p395_aKeyTheServiceDoesNotHoldIsDeleted() {
        val key = linkOpenedAgain()
        keys.notNamed = true
        // It could not be removed this time: never said to be deleted, its name stays, and the next tap tries again.
        keys.giveUpFails = true
        desk.signIn(keys)
        assertEquals(SignupDesk.NOT_GIVEN_UP, desk.trouble)
        assertEquals(key, SignupStore(app).keyId?.let { WebAuthn.b64url(it) })
        assertTrue(desk.tryKey)
        keys.giveUpFails = false
        desk.signIn(keys)
        assertEquals(listOf(key), keys.givenUp)
        assertNull(SignupStore(app).keyId)
        assertEquals(SignupDesk.NOT_HELD, desk.trouble)
        assertFalse(desk.tryKey)
        assertFalse("no new-key question: the account never had this key", desk.newKey)
        assertTrue(account.door is Door.Out)
    }

    /** Point 1: a refusal of this very key gives it up; the service's generic "no key" only ends the offer. */
    @Test
    fun p395_aRefusedOfferedKeyGoesAndAGenericRefusalOnlyEndsTheOffer() {
        val key = linkOpenedAgain()
        signInRefusal = "No (allowed) MFA authenticator configured."
        desk.signIn(keys)
        assertEquals(com.example.erp.core.FlowRefusal.NO_KEY.sentence, desk.trouble)
        assertFalse(desk.tryKey)
        assertEquals("kept", setOf(key), keys.pairs.keys)
        signInRefusal = "APP_KEY_SIGNIN_REFUSED: not an enrolled key"
        desk.signIn(keys)
        assertEquals(listOf(key), keys.givenUp)
        assertNull(SignupStore(app).keyId)
        assertFalse(desk.tryKey)
    }

    /** Point 2: "Invalid invite" after a link opened again: the account is named, nothing runs, and one tap signs in with that key. */
    @Test
    fun p395_afterInvalidInviteTheSignInWithTheKeyIsOfferedAndNeverSilent() {
        val key = linkOpenedAgain()
        val before = keys.asked
        assertTrue("offered", desk.tryKey)
        assertEquals("the account is named", "name@example.invalid", desk.name)
        assertNull("no word that the approval ran out", desk.words)
        assertTrue("nothing went to the sign-in", sso.requests.all { it.path == flowPath } && sent(SignIn.TOKEN).isEmpty())
        assertFalse("not the person's confirmed key yet", desk.hasKey)
        desk.signIn(keys)
        assertEquals("one fingerprint", before + 1, keys.asked)
        assertTrue(account.door is Door.In)
        assertTrue(desk.hasKey)
        assertFalse(desk.tryKey)
        assertEquals("the same key, confirmed now", listOf(key), keys.confirmedIds)
        assertArrayEquals(Base64.getUrlDecoder().decode(key), SignupStore.enrolledKey(app))
        assertTrue(keys.discarded.isEmpty() && keys.givenUp.isEmpty())
    }

    /** Point 2, an own request: `status` is asked and the sign-in offered beside it; a cancelled fingerprint or no signal keeps the offer. */
    @Test
    fun p395_anOwnRequestIsAskedAndTheOfferStaysUntilItIsUsed() {
        val key = takenWithoutAnswer { approve() }
        flowRefuses("Invalid invite/invite not found")
        val asked = sent(Signup.STATUS).size
        desk.makeAgain(keys)
        assertEquals(asked + 1, sent(Signup.STATUS).size)
        assertEquals("still approved", SignupState.APPROVED, desk.record?.state)
        assertTrue(desk.tryKey)
        val route = sso.route
        sso.route = { NO_ANSWER }
        desk.signIn(keys)
        assertEquals(com.example.erp.core.SignInFailure.NO_CONNECTION.sentence, desk.trouble)
        assertTrue("no signal: still offered", desk.tryKey)
        sso.route = route
        desk.signIn(keys)
        assertTrue(account.door is Door.In)
        assertEquals(listOf(key), keys.confirmedIds)
        assertNull("the request is done", desk.record)
    }

    /** A refused or expired request still drops its key: no offer from then on, and "Ask again" gives the key up. */
    @Test
    fun p395_aRefusedOrExpiredRequestStillDropsItsKey() {
        for (end in listOf("refused", "expired")) {
            sentKey = null
            keys.givenUp.clear()
            val key = takenWithoutAnswer { approve() }
            flowRefuses("Invalid invite/invite not found")
            statusState = end
            desk.makeAgain(keys)
            assertFalse(end, desk.tryKey)
            assertFalse(end, desk.hasKey)
            desk.startOver(keys)
            assertEquals(end, listOf(key), keys.givenUp)
            assertNull(end, SignupStore(app).keyId)
            assertTrue(end, desk.form)
        }
    }

    /** A wipe wins: after it nothing is offered and nothing signs, also while it cannot finish. */
    @Test
    fun p395_aWipeTakesTheOfferAndTheKeyWithIt() {
        linkOpenedAgain()
        assertTrue(desk.tryKey)
        wipeCannotFinish()
        account.signOut()
        assertFalse(desk.tryKey)
        val asked = keys.asked
        val requests = sso.requests.size
        desk.signIn(keys)
        assertEquals("no fingerprint", asked, keys.asked)
        assertEquals("nothing sent", requests, sso.requests.size)
        Account.wipeStepFault = {}
        assertFalse("finished now", account.wipeHolds())
        assertNull(SignupStore(app).name)
        assertFalse(desk.tryKey)
        desk = opened()
        assertFalse(desk.tryKey)
    }

    /** A key of another person: never offered over someone else's data, and gone once the service asks for the new person's key. */
    @Test
    fun p395_aKeyOfAnotherPersonIsNeverReused() {
        val key = takenWithoutAnswer { desk.testInvitation(invite, keys) }
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "other@example.invalid").commit()
        desk = opened()
        flowRefuses("Invalid invite/invite not found")
        desk.testInvitation(invite, keys)
        assertFalse("not over the other person's data", desk.tryKey)
        assertEquals(com.example.erp.core.FlowRefusal.INVITE_UNKNOWN.sentence, desk.words)
        // The next link is the other person's: the first person's key goes before theirs is made, and never signs.
        sentKey = null
        sso.route = ::signInService
        registersFor = "other@example.invalid"
        keys.cancelMaking = true
        val asked = keys.asked
        desk.testInvitation(invite, keys)
        assertEquals(listOf("name@example.invalid", "other@example.invalid"), keys.names)
        assertEquals(listOf(key), keys.discarded)
        assertNull(SignupStore(app).keyId)
        assertEquals("only the question for the new key", asked + 1, keys.asked)
        assertFalse(desk.tryKey)
    }

    /** A fingerprint answer that comes after a new invitation started goes nowhere, also while that new session lives. */
    @Test
    fun p395_aSignatureNeverGoesIntoAnotherSession() {
        takenWithoutAnswer { approve() }
        flowRefuses("Invalid invite/invite not found")
        desk.makeAgain(keys)
        keys.holdSign = true
        desk.signIn(keys)
        // Approved once more: the next status starts a new session while the question is open, and it stays at the key's step.
        sentKey = null
        sso.route = ::signInService
        keys.cancelMaking = true
        handLink = true
        desk.poll(keys)
        assertTrue("the new session lives", desk.enrolling)
        assertEquals(SignupDesk.NOT_MADE, desk.trouble)
        val posts = flowSent("POST").size
        keys.heldSign!!()
        assertEquals("the late signature is not sent to the enrolment", posts, flowSent("POST").size)
        assertTrue("and the new session is as it was", desk.enrolling)
        assertFalse(account.door is Door.In)
    }

    /** P392 with P395: a sign-in beside a waiting request, its fingerprint question open; every step's cookie jar in the list. */
    private fun signInAtTheFingerprint(): List<CookieManager> {
        val jars = mutableListOf<CookieManager>()
        desk = opened(http = object : HttpTransport(server.base, "0.1.0", sso.base) {
            override fun hop(jar: CookieManager, address: String, json: Map<String, Any?>?, enrol: Boolean) = super.hop(jar, address, json, enrol).also { jars += jar }
        })
        takenWithoutAnswer { approve() }
        flowRefuses("Invalid invite/invite not found")
        desk.makeAgain(keys)
        keys.holdSign = true
        desk.signIn(keys)
        assertNotNull("the question is open", keys.heldSign)
        assertTrue("with the cookies of its session", jars.last().cookieStore.cookies.isNotEmpty())
        // Approved once more: the next status hands a link the service takes.
        sentKey = null
        sso.route = ::signInService
        handLink = true
        return jars
    }

    /** P392 with P395: the new invitation's session replaces the sign-in at its fingerprint, and that sign-in's cookies are gone at once. */
    @Test
    fun p392_aNewInvitationEndsTheCookiesOfTheSignInItReplaces() {
        val jars = signInAtTheFingerprint()
        val old = jars.last()
        keys.cancelMaking = true
        desk.poll(keys)
        assertTrue("the new session lives", desk.enrolling)
        assertTrue("the replaced sign-in's cookies are gone", old.cookieStore.cookies.isEmpty())
        assertFalse("a session of its own", jars.last() === old)
        assertTrue("with its own cookies", jars.last().cookieStore.cookies.isNotEmpty())
    }

    /** P392 with P395: the replaced sign-in's late signature is ignored and does not end the cookies of the newer sign-in. */
    @Test
    fun p392_aLateSignatureLeavesTheCookiesOfANewerSignIn() {
        val jars = signInAtTheFingerprint()
        val old = jars.last()
        val late = keys.heldSign!!
        keys.holdSign = true
        desk.poll(keys) // the new key is made and taken; its own sign-in waits at the fingerprint
        assertTrue(desk.hasKey)
        val newer = jars.last()
        assertFalse(newer === old)
        assertTrue(newer.cookieStore.cookies.isNotEmpty())
        val steps = jars.size
        late()
        assertEquals("nothing is sent", steps, jars.size)
        assertTrue("the newer sign-in keeps its cookies", newer.cookieStore.cookies.isNotEmpty())
        keys.heldSign!!()
        assertTrue("and comes back", account.door is Door.In)
    }

    /** Only the key that signed is confirmed: a sign-in made with another key says nothing about this one. */
    @Test
    fun p395_aSignInWithAnotherKeyConfirmsNothing() {
        val key = linkOpenedAgain()
        keys.signsAs = ByteArray(32) { 9 }
        desk.signIn(keys)
        assertTrue(account.door is Door.In)
        assertTrue("nothing confirmed", keys.confirmedIds.isEmpty())
        assertFalse(desk.hasKey)
        assertNull(SignupStore.enrolledKey(app))
        assertEquals("the key stays unconfirmed", key, SignupStore(app).keyId?.let { WebAuthn.b64url(it) })
    }

    /** The service's word on an earlier key says nothing about the next one; without an offer the refusal's own sentence is said. */
    @Test
    fun p395_aNewKeyIsOfferedAgainAfterAnEarlierOneWasNot() {
        linkOpenedAgain()
        signInRefusal = "No (allowed) MFA authenticator configured."
        desk.signIn(keys)
        assertTrue(desk.newKey)
        desk.testInvitation(invite, keys)
        assertFalse(desk.tryKey)
        assertEquals("never silent", com.example.erp.core.FlowRefusal.INVITE_UNKNOWN.sentence, desk.words)
        sentKey = null
        takenWithoutAnswer { desk.testInvitation(invite, keys) }
        flowRefuses("Invalid invite/invite not found")
        desk.makeAgain(keys)
        assertTrue(desk.tryKey)
    }

    /** The phone no longer has the unconfirmed key: said without naming the new-phone check, which is for a key that was in use. */
    @Test
    fun p395_anOfferedKeyThatIsGoneSaysWhoHelps() {
        linkOpenedAgain()
        keys.gone = true
        desk.signIn(keys)
        assertEquals("The key on this phone is gone. Ask your admin to approve your request again.", desk.trouble)
        assertNull(SignupStore(app).keyId)
        assertFalse(desk.tryKey)
    }

    /** The company system no longer knows the request: its key is not offered any more. */
    @Test
    fun p395_aForgottenRequestEndsTheOffer() {
        takenWithoutAnswer { approve() }
        flowRefuses("Invalid invite/invite not found")
        desk.makeAgain(keys)
        assertTrue(desk.tryKey)
        server.route = { if (it.path == "/api/method/${Signup.STATUS}") Answer(404, """{"exc_type": "DoesNotExistError", "code": "not_found"}""") else erp(it) }
        desk.poll(keys)
        assertNull(desk.record)
        assertFalse(desk.tryKey)
    }

    /** The service took the key's sign-in and only the start answer was lost: the phone knows it holds the key. */
    @Test
    fun p395_theOfferedKeyIsConfirmedAlsoWhenTheStartAnswerIsLost() {
        val key = linkOpenedAgain()
        server.route = { if (it.path == "/api/method/${SignIn.BOOTSTRAP}") Answer(502, "<html>") else erp(it) }
        desk.signIn(keys)
        assertTrue(account.door is Door.Stuck)
        assertTrue(desk.hasKey)
        assertEquals(listOf(key), keys.confirmedIds)
    }

    /** Point 3: the last answer lost after the service finished: read again by itself, never sent again, and signed in. */
    @Test
    fun p395_aLostLastAnswerIsReadAgainByItself() {
        var lose = 2
        sso.route = { request ->
            when {
                request.path != flowPath || sentKey == null -> signInService(request)
                request.method == "POST" -> NO_ANSWER.also { finishedAnyway = true } // taken, and the answer lost
                lose-- > 0 -> Answer(502, "<html>Bad gateway</html>") // a gateway's page is no answer either
                else -> signInService(request)
            }
        }
        approve()
        assertEquals("the pauses grow", KeyFlow.READ_PAUSES_MS, pauses)
        assertEquals("each sent once", listOf("ak-stage-authenticator-webauthn", "ak-stage-prompt"), components())
        assertTrue("no tap was needed", desk.hasKey)
        assertEquals(1, keys.names.size)
        assertTrue(account.door is Door.In)
    }

    /** Point 3: the second line comes after the first minute of the wait, not before, and goes with the wait. */
    @Test
    fun p395_afterTheFirstMinuteTheWaitSaysThatTheAppKeepsTrying() {
        val long = "Talking to the login service…\nNo answer yet. The app keeps trying for a few minutes. Please keep it open."
        val seen = mutableListOf<String?>()
        atPause = { // each pause here: half a minute of waiting
            later(29)
            seen += desk.busyWords
            later(1)
            seen += desk.busyWords
        }
        promptFails = 1
        approve()
        assertEquals("29, 30, 59, 60, 89, 90 seconds", listOf(SignupDesk.WORKING, SignupDesk.WORKING, SignupDesk.WORKING, long, long, long), seen)
        assertNull("gone with the wait", desk.busyWords)
        assertEquals(KeyFlow.KEY_SENT_LOST, desk.trouble)
        // The next wait starts its own minute: its answer is there at once.
        seen.clear()
        desk.makeAgain(keys)
        assertTrue(desk.hasKey)
        later(120)
        assertNull(desk.busyWords)
    }

    /** However a long wait ended, the next wait of another kind is said by its own words only. */
    @Test
    fun p395_theSecondLineNeverStandsUnderTheNextWait() {
        for (end in listOf("refused", "the key lost")) {
            var hold = false
            desk = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid",
                main = { it() }, worker = { if (hold) jobs += it else it() }, rest = { atPause() })
            sentKey = null
            var long: String? = null
            atPause = {
                later(61)
                long = desk.busyWords
                if (end == "the key lost") desk.keyLost()
            }
            enrolRefusal = "APP_KEY_REFUSED"
            var lose = true
            sso.route = { request -> signInService(request).let { if (request.path == flowPath && request.method == "POST" && lose) NO_ANSWER.also { lose = false } else it } }
            approve()
            assertEquals(end, SignupDesk.WORKING + "\n" + SignupDesk.STILL_TRYING, long)
            assertFalse(end, desk.enrolling)
            assertNull(end, desk.busyWords)
            hold = true
            desk.send(form, keys, size = 640 to 480)
            assertEquals(end, SignupDesk.SENDING, desk.busyWords)
            later(61)
            assertEquals(end, SignupDesk.SENDING, desk.busyWords)
            jobs.clear()
        }
    }

    /** The line speaks of a key on its way: a long wait of the sign-in, or before a key was made, does not say it. */
    @Test
    fun p395_aLongWaitWithoutAKeyOnItsWayHasNoSecondLine() {
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        val slow = deferredDesk()
        slow.signIn(keys)
        later(61)
        assertEquals(SignupDesk.WORKING, slow.busyWords)
        jobs.clear()
        SignupStore.forget(app)
        val fresh = deferredDesk()
        fresh.testInvitation(invite, keys)
        later(61)
        assertEquals(SignupDesk.WORKING, fresh.busyWords)
        jobs.clear()
    }

    /** Point 3: the key's own answer lost, but it arrived: the reading finds the next step, which was not sent yet. */
    @Test
    fun p395_aLostKeyAnswerGoesOnWithTheNextStep() {
        sso.route = { request -> signInService(request).let { if (request.method == "POST" && request.path == flowPath && components().size == 1) NO_ANSWER else it } }
        approve()
        assertEquals(1, pauses.size)
        assertEquals(listOf("ak-stage-authenticator-webauthn", "ak-stage-prompt"), components())
        assertTrue(desk.hasKey)
    }

    /** Point 3: a few times only, then the person is told; the service still waiting for a step gets nothing by itself. */
    @Test
    fun p395_theReadingEndsAndSendsNothingTwice() {
        promptFails = 1
        approve()
        assertEquals(KeyFlow.READ_PAUSES_MS, pauses)
        assertEquals(listOf("ak-stage-authenticator-webauthn", "ak-stage-prompt"), components())
        assertEquals(1 + pauses.size, flowSent("GET").size)
        assertEquals(KeyFlow.KEY_SENT_LOST, desk.trouble)
        // The key's step: no second key and no second fingerprint question by itself.
        desk = opened()
        pauses.clear()
        sentKey = null
        promptFails = 0
        keyFails = 1
        handLink = true
        val made = keys.names.size
        desk.poll(keys)
        assertEquals(KeyFlow.READ_PAUSES_MS, pauses)
        assertEquals("one key for this start", made + 1, keys.names.size)
        assertNotNull("kept until the person taps", SignupStore(app).keyId)
        assertTrue(desk.enrolling)
    }

    /** Point 3: a lost key or a wipe that begins ends the reading. */
    @Test
    fun p395_theReadingEndsWithTheSessionOrAWipe() {
        promptFails = 1
        atPause = { desk.keyLost() }
        approve()
        assertEquals("nothing read after the key was lost", 1, flowSent("GET").size)
        assertFalse(desk.enrolling)
        desk = opened()
        sentKey = null
        promptFails = 1
        atPause = { app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit() }
        handLink = true
        desk.poll(keys)
        assertEquals("nor once a wipe is due", 2, flowSent("GET").size)
    }

    /** Point 3: the key lost, or a wipe begun, while a read is on its way: its answer sends no next step. */
    @Test
    fun p395_nothingIsSentAfterAKeyLostOrAWipeInsideARead() {
        val wipe = { app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit() }
        for ((what, inside) in listOf<Pair<String, () -> Unit>>("lost" to { desk.keyLost() }, "wipe" to { wipe() })) {
            desk = opened()
            sentKey = null
            val before = components().size
            sso.route = { request ->
                when {
                    request.path != flowPath || sentKey == null -> signInService(request).let { if (sentKey != null && request.method == "POST") NO_ANSWER else it }
                    else -> signInService(request).also { if (request.method == "GET") inside() } // the read says: the next step
                }
            }
            approve()
            assertEquals(what, listOf("ak-stage-authenticator-webauthn"), components().drop(before))
        }
    }

    /** Point 4: why no answer came is one line with the error's class name, never its words. */
    @Test
    fun p395_theKindOfConnectionErrorIsInTheAppsLog() {
        fun lines() = ShadowLog.getLogsForTag("KeyFlow").map { it.msg }.filter { it.startsWith("no answer") }
        val http = HttpTransport(server.base, "0.1.0", sso.base, limit = { _, _ -> 400L })
        ShadowLog.clear()
        sso.route = { NO_ANSWER }
        assertNull(http.hop(CookieManager(), sso.base + flowPath))
        assertEquals("one line", 1, lines().size)
        assertTrue(lines().single(), Regex("no answer: [A-Za-z]*Exception").matches(lines().single()))
        ShadowLog.clear()
        sso.route = { Thread.sleep(1_500); NO_ANSWER }
        assertNull(http.hop(CookieManager(), sso.base + flowPath))
        assertEquals(listOf("no answer: TimeoutException"), lines())
        ShadowLog.clear()
        sso.close()
        assertNull(http.hop(CookieManager(), sso.base + flowPath + "?query=itoken%3D$token"))
        assertEquals(listOf("no answer: ConnectException"), lines())
        ShadowLog.clear()
        assertNull("a chat or mail round's step as well (P392)", http.roundHop(CookieManager(), sso.base + flowPath + "?query=itoken%3D$token"))
        assertEquals(listOf("no answer: ConnectException"), lines())
        assertTrue(ShadowLog.getLogs().none { token in it.msg.orEmpty() })
    }

    /** FL17, the owner b1b67a5: a consent flow at the own sign-in is run through the executor, never asked for. */
    @Test
    fun aConsentFlowAtTheOwnSignInIsRunThrough() {
        consent = true
        approve()
        assertTrue(consented)
        assertTrue(account.door is Door.In)
        assertFalse("never prompt=consent", server.requests.any { it.target.contains("prompt=") } || sso.requests.any { it.target.contains("prompt=") })
    }

    @Test
    fun aLostLastAnswerIsConfirmedByStatusEnrolled() {
        promptFails = 1
        approve()
        promptFails = -1 // the service had finished: the invitation is spent
        statusState = "enrolled"
        desk.makeAgain(keys)
        assertFalse(desk.enrolling)
        assertTrue("the key was taken: status said enrolled", desk.hasKey)
        assertEquals(1, keys.confirmedIds.size)
    }

    /**
     * b109: the app stopped between the key's confirmation and the sign-up marking it taken (the Enrolled step): the
     * key is confirmed, `enrolled` is not, so it signs no document yet. The next `status` (enrolled) repairs `enrolled`,
     * the key is kept and named as the owner's, never refused or given up.
     */
    @Test
    fun b109_aStopBetweenConfirmedAndTakenIsRepairedByTheNextStatus() {
        promptFails = 1
        approve()
        val store = SignupStore(app)
        val id = store.keyId!!
        keys.confirmed(id) // what the Enrolled step did before the stop
        assertFalse("not marked taken yet", store.enrolled)
        assertNull("so no document is signed with it", SignupStore.enrolledKey(app))
        promptFails = -1
        statusState = "enrolled"
        desk.makeAgain(keys)
        assertTrue("repaired", store.enrolled)
        assertArrayEquals("the same key is the owner's", id, SignupStore.enrolledKey(app))
        assertTrue("nothing given up", keys.givenUp.isEmpty())
    }

    @Test
    fun anotherPersonsDataIsErasedOnlyAfterTheTapAndTheRequestStays() {
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("user", "other@example.invalid").commit()
        approve()
        assertEquals("other@example.invalid", desk.erases)
        assertEquals("nothing made before the tap", 0, keys.pairs.size)
        assertEquals("other@example.invalid", account.user)
        desk.makeAgain(keys)
        assertNull(desk.erases)
        assertTrue(desk.hasKey)
        assertEquals("name@example.invalid", account.user)
    }

    @Test
    fun aKeyTheServiceAlreadyHoldsEndsTheEnrolment() {
        alreadyRegistered = true
        approve()
        assertFalse(desk.enrolling)
        assertEquals(SignupDesk.ALREADY, desk.words)
        // b99 (Opus review Q): the ended enrolment's reason stays only while the state stays; a new state clears it.
        handLink = false
        desk.poll(keys)
        assertEquals("still approved: the reason stays", SignupDesk.ALREADY, desk.words)
        statusState = "expired"
        desk.poll(keys)
        assertNull("the state changed: the reason goes", desk.words)
    }

    @Test
    fun anExpiredInvitationSaysAskTheAdminToApproveAgain() {
        sso.route = { if (it.method == "GET" && it.path.endsWith("/${Signup.FLOW}/")) Answer(200, """{"component": "ak-stage-access-denied", "error_message": "APP_KEY_INVITATION_REFUSED: expired"}""") else signInService(it) }
        approve()
        assertFalse(desk.enrolling)
        assertEquals(com.example.erp.core.FlowRefusal.INVITATION.sentence, desk.words)
    }

    @Test
    fun aSignInTheServiceRefusesOffersTheSignUpAgain() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        signInRefusal = "APP_KEY_SIGNIN_REFUSED: not an enrolled key"
        desk.poll(keys)
        assertFalse(desk.hasKey)
        assertEquals(com.example.erp.core.FlowRefusal.SIGN_IN.sentence, desk.trouble)
        assertTrue(account.door is Door.Out)
        assertTrue(sent(SignIn.TOKEN).isEmpty())
    }

    /** b109: the service no longer takes the key (SIGN_IN): its record on the phone goes too, never to sign again. */
    @Test
    fun b109_aKeyTheServiceNoLongerTakesIsGivenUpOnThePhone() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        signInRefusal = "APP_KEY_SIGNIN_REFUSED: not an enrolled key"
        desk.poll(keys)
        assertEquals("the made key's record went", 1, keys.givenUp.size)
        assertNull(SignupStore.enrolledKey(app))
    }

    /** The key is enrolled, and the sign-in that follows at once is answered [refusal]. */
    private fun enrolledThenRefused(refusal: String) {
        signInRefusal = refusal
        approve()
        assertTrue(account.door is Door.Out)
    }

    /** Nothing offers a new key, and asking for one anyway gives up nothing. */
    private fun theKeyStays() {
        assertTrue("the key is kept", desk.hasKey)
        assertFalse("no new key is offered", desk.newKey)
        desk.startOver(keys)
        assertTrue("the key is still kept", desk.hasKey)
        assertTrue("b109: nothing given up", keys.givenUp.isEmpty())
        assertFalse(desk.form)
    }

    /** Second review, B1: a failure the key survives never offers "Ask for a new key". */
    @Test
    fun aSuspendedSignInKeepsTheKeyAndOffersNoNewOne() {
        enrolledThenRefused("APP_KEY_SUSPENDED: suspended")
        assertEquals(com.example.erp.core.FlowRefusal.SUSPENDED.sentence, desk.trouble)
        theKeyStays()
    }

    @Test
    fun anEndedSessionKeepsTheKeyAndOffersNoNewOne() {
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        assertEquals(com.example.erp.core.FlowRefusal.SESSION.sentence, desk.trouble)
        theKeyStays()
    }

    @Test
    fun aSignInWithoutAConnectionKeepsTheKeyAndOffersNoNewOne() {
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        sso.close() // the sign-in service cannot be reached
        desk.signIn(keys)
        assertEquals(com.example.erp.core.SignInFailure.NO_CONNECTION.sentence, desk.trouble)
        theKeyStays()
    }

    /** B1: a key that lost its count can never sign in again: the new key is offered, and given up only by [SignupDesk.startOver]. */
    @Test
    fun aKeyThatLostItsCountOffersANewOne() {
        keys.signTrouble = AppKey.NO_COUNT
        approve()
        assertEquals(AppKey.NO_COUNT, desk.trouble)
        assertTrue("kept until the person says so", desk.hasKey)
        assertTrue(desk.newKey)
        val enrolled = WebAuthn.b64url(SignupStore(app).keyId!!)
        desk.startOver(keys)
        assertEquals("b109: the enrolled key given up on the phone", listOf(enrolled), keys.givenUp)
        assertFalse(desk.hasKey)
        assertTrue(desk.form)
        assertFalse(desk.newKey)
    }

    /** Below Android 12 a lost sign-in key looks like a silent key store: it is kept, and the person may ask for a new one at once. */
    @Test
    fun belowAndroid12AKeyWithoutAnAnswerIsKeptAndANewOneOffered() = onAndroid(30) {
        keys.signTrouble = AppKey.CHIP
        keys.mayBeLost = true
        approve()
        assertEquals(AppKey.CHIP, desk.trouble)
        assertTrue("kept until the person says so", desk.hasKey)
        assertTrue(desk.newKey)
    }

    /** A key that was found is good: the same sentence at its making ready, or a fault after the match, offers nothing. */
    @Test
    fun belowAndroid12AFoundKeyThatFailsOffersNoNewOne() = onAndroid(30) {
        for (sentence in listOf(AppKey.CHIP, "The phone's secure chip did not answer. Try again.")) {
            keys.signTrouble = sentence
            if (sentence == AppKey.CHIP) approve() else desk.signIn(keys)
            assertEquals(sentence, desk.trouble)
            theKeyStays()
        }
    }

    /** A key no sign-in service has confirmed yet is not the one to replace there: no "Ask for a new key" for it. */
    @Test
    fun belowAndroid12AnUnconfirmedKeyWithoutAnAnswerOffersNoNewOne() = onAndroid(30) {
        val key = linkOpenedAgain()
        keys.signTrouble = AppKey.CHIP
        keys.mayBeLost = true
        desk.signIn(keys)
        assertEquals(AppKey.CHIP, desk.trouble)
        assertFalse(SignupStore(app).enrolled)
        assertFalse(desk.newKey)
        assertEquals("the key stays", key, SignupStore(app).keyId?.let { WebAuthn.b64url(it) })
    }

    /** From Android 12 on a passing fault offers nothing: the key is there. */
    @Test
    fun fromAndroid12AKeyWithoutAnAnswerStaysAndOffersNoNewOne() {
        keys.signTrouble = AppKey.CHIP
        approve()
        assertEquals(AppKey.CHIP, desk.trouble)
        theKeyStays()
    }

    /** S-a: a count that could not be kept this time (a full phone) is no reason to give up a working key. */
    @Test
    fun aKeyWhoseCountCouldNotBeKeptThisTimeStaysAndOffersNoNewOne() {
        keys.signTrouble = AppKey.NOT_KEPT
        approve()
        assertEquals(AppKey.NOT_KEPT, desk.trouble)
        theKeyStays()
    }

    /**
     * S-b: the service's generic "no key configured" text is not proof of a dead key: the key is kept, the refusal
     * said, and the new key offered, given up only by the person ([SignupDesk.startOver] after the question).
     */
    @Test
    fun aServiceThatNamesNoKeyKeepsTheKeyAndOffersANewOne() {
        enrolledThenRefused("No (allowed) MFA authenticator configured.")
        assertEquals(com.example.erp.core.FlowRefusal.NO_KEY.sentence, desk.trouble)
        assertTrue("kept until the person says so", desk.hasKey)
        assertTrue(desk.newKey)
        val enrolled = WebAuthn.b64url(SignupStore(app).keyId!!)
        desk.startOver(keys)
        assertEquals("b109: the enrolled key given up on the phone", listOf(enrolled), keys.givenUp)
        assertFalse(desk.hasKey)
        assertTrue(desk.form)
        assertFalse(desk.newKey)
    }

    /** b109: Start again while `status` gives no answer: "Checking..." each time, and the made key is never given up. */
    @Test
    fun b109_startAgainWithoutAStatusAnswerGivesNothingUp() {
        promptFails = 1
        approve()
        val id = SignupStore(app).keyId!!
        keys.confirmed(id)
        desk = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        server.route = { if (it.path == "/api/method/${Signup.STATUS}") Answer(502, "<html>Bad gateway</html>") else erp(it) }
        desk.startOver(keys)
        assertEquals(SignupDesk.CHECKING, desk.words)
        desk.startOver(keys)
        assertEquals(SignupDesk.CHECKING, desk.words)
        assertTrue("nothing given up", keys.givenUp.isEmpty())
        assertArrayEquals("the name stays", id, SignupStore(app).keyId)
        assertFalse(desk.form)
    }

    /** b109: a key whose record cannot be removed keeps its name; the next tap tries again and only then forgets it. */
    @Test
    fun b109_aFailedGiveUpKeepsTheNameAndTriesAgain() {
        keys.signTrouble = AppKey.NO_COUNT
        approve()
        val enrolled = WebAuthn.b64url(SignupStore(app).keyId!!)
        keys.giveUpFails = true
        desk.startOver(keys)
        assertEquals(SignupDesk.NOT_GIVEN_UP, desk.trouble)
        assertEquals("the name stays", enrolled, SignupStore(app).keyId?.let { WebAuthn.b64url(it) })
        assertFalse(desk.form)
        keys.giveUpFails = false
        desk.startOver(keys)
        assertEquals(listOf(enrolled), keys.givenUp)
        assertNull(SignupStore(app).keyId)
        assertTrue(desk.form)
    }

    /**
     * b109: Start again on a kept request while a key made for it is not marked taken: `status` is asked first; when it
     * says enrolled the key is repaired and kept, never given up.
     */
    @Test
    fun b109_startAgainAsksTheStatusFirstAndRepairsAConfirmedKey() {
        promptFails = 1
        approve()
        val id = SignupStore(app).keyId!!
        keys.confirmed(id) // the stop between the confirmation and `taken`; then the app restarted
        desk = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        assertFalse(desk.enrolling)
        assertFalse(desk.hasKey)
        statusState = "enrolled"
        desk.startOver(keys)
        assertTrue("repaired, kept", desk.hasKey)
        assertArrayEquals(id, SignupStore.enrolledKey(app))
        assertTrue("nothing given up", keys.givenUp.isEmpty())
        desk.startOver(keys)
        assertTrue("an enrolled key is not given up by Start again", desk.hasKey)
    }

    /** SF3: the service asking for other keys than this phone's is not a lost key: kept, and given up only by the person. */
    @Test
    fun aKeyTheServiceDidNotNameIsKeptAndOffersANewOne() {
        keys.notNamed = true
        approve()
        assertEquals(SignupDesk.NOT_NAMED, desk.trouble)
        assertTrue("kept until the person says so", desk.hasKey)
        assertTrue(desk.newKey)
        assertTrue(account.door is Door.Out)
        val enrolled = WebAuthn.b64url(SignupStore(app).keyId!!)
        desk.startOver(keys)
        assertEquals("b109: the enrolled key given up on the phone", listOf(enrolled), keys.givenUp)
        assertFalse(desk.hasKey)
        assertTrue(desk.form)
        assertFalse(desk.newKey)
    }

    /** A wipe (sign-out, another person) takes the offer of a new key with it. */
    @Test
    fun aWipeTakesTheOfferOfANewKeyWithIt() {
        keys.signTrouble = AppKey.NO_COUNT
        approve()
        assertTrue(desk.newKey)
        account.signOut()
        assertFalse(desk.newKey)
    }

    /** SF1: sign-out leaves no "enrolled" behind, and the lock's own forget drops it before the keys go. */
    @Test
    fun signOutLeavesNoEnrolledKeyBehind() {
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        assertTrue(SignupStore(app).enrolled)
        // The app stopped inside the wipe, after the lock forgot its keys: nothing says a key is enrolled.
        PhoneLock(app).forget()
        assertFalse(SignupStore(app).enrolled)
        assertNull(SignupStore(app).name)
        account.signOut()
        assertFalse(desk.hasKey)
        assertNull(desk.name)
        assertFalse(SignupStore(app).enrolled)
    }

    /** K1: "Ask for a new key" after the lock was erased drops a sign-in answer still on its way: nothing is signed with the lost key. */
    @Test
    fun aKeyLostDropsASignInAnswerStillOnItsWay() {
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        signInRefusal = null
        val waiting = mutableListOf<() -> Unit>()
        val slow = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { waiting += it })
        val asked = keys.asked
        slow.signIn(keys)
        assertEquals(SignupDesk.WORKING, slow.busy)
        assertEquals("the sign-in service is being asked", 1, waiting.size)
        slow.keyLost()
        assertNull(slow.busy)
        waiting.removeAt(0)() // the answer comes now: the step that asks the key to sign
        assertEquals("the lost key is not asked to sign", asked, keys.asked)
        assertNull(slow.busy)
        assertNull(slow.trouble)
        assertFalse(slow.hasKey)
        assertTrue(account.door is Door.Out)
    }

    /** SF2: the erase notes whether an enrolled sign-in key went with the lock's key, and a restart still knows. */
    @Test
    fun anErasedLockRemembersWhetherAnEnrolledKeyWentWithIt() {
        assertFalse("no sign-in key was ever enrolled", eraseTheLock().lostEnrolled)
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        val lock = eraseTheLock()
        assertTrue(lock.lostEnrolled)
        assertEquals("a later look at the empty phone does not take it back", com.example.erp.core.KeyState.LOST, PhoneLock(app).state())
        assertTrue("also after a restart", PhoneLock(app).lostEnrolled)
        lock.forgetLoss()
        assertFalse(PhoneLock(app).lostEnrolled)
    }

    /** What the signed-out phone shows (`MainActivity`'s rule for a build that can sign up). */
    private fun front(of: SignupDesk = desk) =
        com.example.erp.core.signedOut(com.example.erp.core.Welcome.NeedsSignIn(), of.hasKey, of.record, of.enrolling, of.form, of.words)

    /** The lock's key is erased by the set number of misses in a row (5), as at the door or at a sign-in. */
    private fun eraseTheLock(): PhoneLock {
        SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
        val lock = PhoneLock(app)
        repeat(4) { assertFalse(lock.countMiss()) }
        assertTrue("the fifth miss erases", lock.countMiss())
        assertEquals(com.example.erp.core.KeyLoss.MISSES, lock.loss)
        return lock
    }

    /** K1: an erased lock takes the enrolled key with it, so "Ask for a new key" leads to Request access, not to a sign-in that cannot work. */
    @Test
    fun afterTheLockIsErasedAskForANewKeyLeadsToRequestAccess() {
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        assertTrue(desk.hasKey)
        assertTrue("signed out with a key: the sign-in", front() is com.example.erp.core.Welcome.NeedsSignIn)
        val lock = eraseTheLock()
        // "Ask for a new key" on "Your key is gone" (`MainActivity`'s requestAgain).
        lock.forgetLoss()
        desk.keyLost()
        assertFalse(desk.hasKey)
        assertNull(desk.name)
        assertFalse(desk.newKey)
        assertNull(desk.trouble)
        assertEquals(com.example.erp.core.Welcome.RequestAccess, front())
        desk.startOver(keys)
        assertTrue("and the form opens", desk.form)
    }

    /** K1: the same when the app's process ended between the erase and the tap: the erase itself dropped the record. */
    @Test
    fun afterTheLockIsErasedAndTheAppRestartedTheNextScreenIsRequestAccess() {
        enrolledThenRefused("APP_KEY_SESSION_REFUSED: ended")
        assertTrue(desk.hasKey)
        val lock = eraseTheLock()
        // A new process: a new desk reads what the phone kept; nobody tapped anything yet.
        val restarted = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        assertFalse(restarted.hasKey)
        assertEquals(com.example.erp.core.Welcome.RequestAccess, front(restarted))
        lock.forgetLoss()
        restarted.keyLost()
        assertFalse(restarted.hasKey)
        assertEquals(com.example.erp.core.Welcome.RequestAccess, front(restarted))
    }

    /** N4: a wipe (sign-out, another person) clears what the desk holds in memory of the request. */
    @Test
    fun aWipeClearsTheRequestInTheDesksMemory() {
        desk.send(form, keys, size = 640 to 480)
        assertNotNull(desk.record)
        account.signOut()
        assertNull(desk.record)
    }

    /** S2: the applicant's photo is shown at about 1280 px, and a huge one is not decoded at all. */
    @Test
    fun aHugePhotoIsRefusedAndALargeOneIsMadeSmaller() {
        assertNull(photoSample(4001, 100))
        assertNull(photoSample(100, 4001))
        assertNull(photoSample(0, 0))
        assertNull("no picture at all", photoSample(-1, -1))
        assertEquals(1, photoSample(640, 480))
        assertEquals(1, photoSample(2000, 1500))
        assertEquals(2, photoSample(4000, 3000))
        assertEquals(2, photoSample(1500, 2560))
    }

    /** The project manager's side (P82, API.md 91d5286): `detail` read strictly, `confirm_identity` once per request ID. */
    @Test
    fun theProjectManagerConfirmsOnceAndBusyIsTriedAgainWithTheSameId() {
        var busyOnce = true
        server.route = { request ->
            when (request.path.removePrefix("/api/method/")) {
                com.example.erp.core.SignupChecks.DETAIL -> Answer(200, message("name" to "PSR-0001", "state" to "Pending identity", "person_name" to "Ravi Kumar", "email" to "name@example.invalid",
                    "version" to "2026-12-02 10:00:00.123456", "actions" to org.json.JSONArray(listOf("confirm_identity", "refuse")), "photo" to photo))
                com.example.erp.core.SignupChecks.CONFIRM -> if (busyOnce) {
                    busyOnce = false
                    Answer(409, """{"exc_type": "QueryDeadlockError", "code": "busy"}""")
                } else Answer(200, message("code" to "done", "name" to "PSR-0001", "state" to "Identity confirmed", "version" to "2026-12-02 10:05:00.000001"))
                else -> Answer(404)
            }
        }
        val http = HttpTransport(server.base, "0.1.0") { "token-1" }
        val reader = Transport { method, args, id -> http.callAs("token-1", method, args, id, read = true) }
        val signups = ServerSignups(reader, http, Tracer()) { null }
        val item = signups.detail("PSR-0001")!!
        assertEquals(setOf("confirm_identity", "refuse"), item.actions)
        assertEquals(photo, item.photo)
        assertEquals("GET", server.requests.last().method)
        val decision = com.example.erp.core.SignupDecision.CONFIRM
        val key = com.example.erp.core.SignupChecks.idKey(decision, item, "042517", "Passport", "")
        val first = signups.decide(decision, InboxIds.of(key), com.example.erp.core.SignupChecks.args(decision, item, "042517", "Passport", "", InboxIds.of(key)))
        assertTrue(first.keepId)
        val second = signups.decide(decision, InboxIds.of(key), com.example.erp.core.SignupChecks.args(decision, item, "042517", "Passport", "", InboxIds.of(key)))
        assertTrue(second.done)
        val sent = server.requests.filter { it.path.endsWith(com.example.erp.core.SignupChecks.CONFIRM) }.map { it.json }
        assertEquals("the same request ID both times", sent[0].getString("request_id"), sent[1].getString("request_id"))
        assertEquals(sent[0].getString("request_id"), server.requests.last().headers["x-request-id"])
        assertEquals("1", sent[0].getString("phone_list_seen"))
        assertNull("an answer about another request is not shown (N3)", signups.detail("PSR-0002"))
        assertNull("a damaged detail is unreadable", run { server.route = { Answer(200, message("name" to "PSR-0001")) }; signups.detail("PSR-0001") })
        InboxIds.clear()
    }

    @Test
    fun aHopKeepsCookiesSendsTheCsrfAndFollowsNoRedirect() {
        server.route = { Answer(302, "{}", listOf("Set-Cookie: authentik_csrf=abc; Path=/", "Location: ${WEB}evil.example.invalid/x")) }
        val http = HttpTransport(server.base, "0.1.0", sso.base)
        val jar = CookieManager()
        val page = http.hop(jar, server.base + "/api/v3/flows/executor/x/")!!
        assertEquals(302, page.status)
        assertEquals("${WEB}evil.example.invalid/x", page.location)
        http.hop(jar, server.base + "/api/v3/flows/executor/x/", mapOf("component" to "ak-stage-identification"))
        val post = server.requests.last()
        assertEquals("abc", post.headers["x-authentik-csrf"])
        assertTrue(post.headers["cookie"].orEmpty().contains("authentik_csrf=abc"))
        assertNull("no app version or token on a hop", post.headers["x-app-version"] ?: post.headers["authorization"])
        assertEquals(2, server.requests.size)
        assertNull("only the two hosts", http.hop(jar, "${WEB}evil.example.invalid/x"))
    }

    @Test
    fun aHopAnswerNestedTooDeepIsUnreadableNotACrash() {
        // b64, L3: deep enough to overflow the reader's stack, still under the size limit.
        server.route = { Answer(200, "[".repeat(500_000)) }
        val page = HttpTransport(server.base, "0.1.0", sso.base).hop(CookieManager(), server.base + "/api/v3/flows/executor/x/")!!
        assertEquals(200, page.status)
        assertNull("read as a page, not an answer of the flow", page.body)
        // Opus S1: brackets JsonDepth cannot see (a single-quoted string) still end as a page with no body.
        server.route = { Answer(200, HttpTransportTest.HIDDEN_DEEP) }
        val hidden = HttpTransport(server.base, "0.1.0", sso.base).hop(CookieManager(), server.base + "/api/v3/flows/executor/x/")!!
        assertNull(hidden.body)
    }

    // ---- The re-key (P172): rows RK1-RK24 of core Signup.kt that are the app's ----

    private val rekeyForm = RekeyForm("name@example.invalid", "+91 90000 00000", RekeyReason.NEW_PHONE)
    private val straight = "data:image/jpeg;base64," + Base64.getEncoder().encodeToString(ByteArray(2000) { 2 })
    private val turned = "data:image/jpeg;base64," + Base64.getEncoder().encodeToString(ByteArray(2000) { 3 })
    private fun later(seconds: Long) = org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(seconds))

    /** The re-key sent and waiting for its face check; its status answers have no check code. */
    private fun rekeyed() {
        rekeyStatus = true
        statusState = "face_needed"
        desk.rekey(rekeyForm, keys)
        assertEquals(SignupState.FACE_NEEDED, desk.record?.state)
    }

    /** The whole path: form, face check, the project manager's confirmation, the invitation, the key, signed in. */
    @Test
    fun theWholeReKeyMakesTheKeyThroughTheSignUpsOwnPath() {
        rekeyed()
        val request = sent(Signup.REKEY_REQUEST).single()
        assertEquals(setOf("email", "mobile", "install_id", "reason", "confirmation_version", "request_id"), request.json.keys().asSequence().toSet())
        assertEquals("new_phone", request.json.getString("reason"))
        assertNull(desk.record?.checkCode)
        assertEquals("the re-key's record is kept without a code", desk.record, SignupStore(app).record)
        assertNull("the face check waits for the person", desk.pollMs)
        desk.faceCheck()
        val asked = desk.cue!!
        assertEquals(com.example.erp.core.Cue.TURN_LEFT, asked.cue)
        desk.face(straight, turned)
        assertNull("the camera closed", desk.cue)
        val face = sent(Signup.REKEY_FACE).single().json
        assertEquals(setOf("signup_id", "install_id", "nonce", "photo", "cue_photo", "request_id"), face.keys().asSequence().toSet())
        assertEquals(nonce, face.getString("nonce"))
        assertEquals(straight, face.getString("photo"))
        assertEquals(turned, face.getString("cue_photo"))
        assertEquals(SignupState.FACE_MATCHED, desk.record?.state)
        assertEquals(Signup.POLL_MS, desk.pollMs)
        for (method in listOf(Signup.REKEY_REQUEST, Signup.REKEY_CUE, Signup.REKEY_FACE)) assertNull("open: no token on $method", sent(method).single().headers["authorization"])
        // Nothing of the cue or the photos was written.
        val kept = app.getSharedPreferences(SignupStore.FILE, Context.MODE_PRIVATE).all.values.joinToString()
        assertFalse(kept.contains(nonce) || kept.contains(straight.takeLast(20)))
        statusState = "approved"
        handLink = true
        desk.poll(keys)
        assertTrue(desk.hasKey)
        assertTrue(account.door is Door.In)
    }

    @Test
    fun rk1_aCancelledFingerprintSendsNoReKey() {
        keys.confirmAnswer = false
        desk.rekey(rekeyForm, keys)
        assertTrue(sent(Signup.REKEY_REQUEST).isEmpty())
        assertEquals("Cancelled.", desk.trouble)
        desk.rekey(rekeyForm.copy(reason = null), keys)
        assertEquals(Signup.REASON_NEEDED, desk.problems["reason"])
    }

    @Test
    fun rk2_aLostReKeyAnswerIsSentAgainWithTheSameRequestId() {
        server.route = { if (it.path == "/api/method/${Signup.REKEY_REQUEST}") Answer(503, "<html>") else erp(it) }
        desk.rekey(rekeyForm, keys)
        assertNull(desk.record)
        assertEquals(SignupDesk.LOST, desk.trouble)
        server.route = ::erp
        desk.rekey(rekeyForm, keys)
        val ids = sent(Signup.REKEY_REQUEST).map { it.json.getString("request_id") }
        assertEquals(2, ids.size)
        assertEquals(ids[0], ids[1])
    }

    @Test
    fun rk4_aLostOrLimitedCueOpensNoCamera() {
        rekeyed()
        cueRoute = { Answer(503, "<html>") }
        desk.faceCheck()
        assertNull(desk.cue)
        assertEquals(SignupDesk.CUE_LOST, desk.trouble)
        cueRoute = { Answer(429, """{"code": "rate_limited"}""") }
        desk.faceCheck()
        assertNull(desk.cue)
        assertEquals(Signup.refusal("rate_limited").sentence, desk.trouble)
        assertTrue(sent(Signup.REKEY_FACE).isEmpty())
    }

    @Test
    fun rk5_theCueRunsOutTheCameraClosesAndNothingIsSent() {
        rekeyed()
        desk.faceCheck()
        assertNotNull(desk.cue)
        later(101)
        assertNull(desk.cue)
        assertEquals(SignupDesk.CUE_RAN_OUT, desk.trouble)
        desk.face(straight, turned)
        assertTrue("photos for a cue that ran out go nowhere", sent(Signup.REKEY_FACE).isEmpty())
    }

    @Test
    fun rk8_aLostFaceAnswerSendsTheSamePhotosAgainOnlyWhileTheCueLives() {
        rekeyed()
        faceRoute = { Answer(502, "<html>") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertTrue(desk.photosWaiting)
        assertEquals(SignupDesk.FACE_LOST, desk.trouble)
        faceRoute = { Answer(200, message("signup_id" to signupId, "state" to "face_matched", "repeated" to "true")) }
        desk.sendFace()
        val two = sent(Signup.REKEY_FACE).map { it.json }
        assertEquals(2, two.size)
        assertEquals("the same check: counted once", two[0].getString("request_id"), two[1].getString("request_id"))
        assertEquals(two[0].getString("cue_photo"), two[1].getString("cue_photo"))
        assertEquals(SignupState.FACE_MATCHED, desk.record?.state)
        assertFalse(desk.photosWaiting)
        // After the cue's end the waiting photos go.
        statusState = "face_needed"
        desk.startOver(keys)
        rekeyed()
        faceRoute = { Answer(502, "<html>") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertTrue(desk.photosWaiting)
        later(101)
        assertFalse(desk.photosWaiting)
        assertEquals(SignupDesk.CUE_RAN_OUT, desk.trouble)
        val before = sent(Signup.REKEY_FACE).size
        desk.sendFace()
        assertEquals(before, sent(Signup.REKEY_FACE).size)
    }

    @Test
    fun rk11_tooManyChecksTodayHidesTheFaceCheckUntilTheNextDay() {
        var day = java.time.LocalDate.of(2026, 12, 6)
        desk = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() }, today = { day })
        rekeyed()
        faceRoute = { Answer(429, """{"code": "rekey_tries_exceeded"}""") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertEquals(Signup.rekeyRefusal("rekey_tries_exceeded").sentence, desk.trouble)
        assertTrue(desk.faceLocked)
        desk.faceCheck()
        assertEquals("no new cue today", 1, sent(Signup.REKEY_CUE).size)
        day = day.plusDays(1)
        assertFalse(desk.faceLocked)
        desk.faceCheck()
        assertEquals(2, sent(Signup.REKEY_CUE).size)
    }

    @Test
    fun rk12_theAppClosedWithTheCameraOpenKeepsTheRequestNotThePhotos() {
        rekeyed()
        desk.faceCheck()
        assertNotNull(desk.cue)
        // The app's process ends: a new desk reads only the kept record.
        desk = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        assertNull(desk.cue)
        assertEquals(SignupState.FACE_NEEDED, desk.record?.state)
        desk.poll(keys)
        assertNull("asked once, then the person acts", desk.pollMs)
        desk.faceCheck()
        assertNotNull(desk.cue)
        assertEquals(2, sent(Signup.REKEY_CUE).size)
    }

    @Test
    fun rk13_theAppClosedAfterThePhotosWentLearnsTheMatchFromStatus() {
        rekeyed()
        desk.faceCheck()
        desk = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        statusState = "face_matched"
        desk.poll(keys)
        assertEquals(SignupState.FACE_MATCHED, desk.record?.state)
        assertEquals(Signup.POLL_MS, desk.pollMs)
    }

    @Test
    fun rk18_aLostInvitationAnswerComesOnceMore() {
        rekeyed()
        statusState = "approved"
        handLink = true
        server.route = { if (it.path == "/api/method/${Signup.STATUS}") Answer(502, "<html>Bad gateway</html>") else erp(it) }
        desk.poll(keys)
        assertEquals(SignupDesk.CANNOT_CHECK, desk.trouble)
        server.route = ::erp
        desk.poll(keys)
        assertTrue(desk.hasKey)
    }

    @Test
    fun rk19_anExpiredReKeyAsksAgainOnTheReKeysForm() {
        rekeyed()
        statusState = "expired"
        desk.poll(keys)
        assertTrue(desk.record!!.state.closed)
        desk.startOver(keys)
        assertNotNull(desk.rekeyForm)
        assertFalse(desk.form)
        assertNull(desk.record)
    }

    @Test
    fun rk20_aCancelledKeyKeepsTheReKeysInvitation() {
        rekeyed()
        statusState = "approved"
        handLink = true
        keys.cancelMaking = true
        desk.poll(keys)
        assertTrue(desk.enrolling)
        assertEquals(SignupDesk.NOT_MADE, desk.trouble)
        keys.cancelMaking = false
        desk.makeAgain(keys)
        assertTrue(desk.hasKey)
    }

    @Test
    fun rk21_aFaceThatNeverMatchesNamesHrAfterTheSecondTry() {
        rekeyed()
        faceRoute = { Answer(403, """{"code": "face_not_matched"}""") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertEquals(Signup.FACE_NOT_MATCHED, desk.trouble)
        desk.faceCheck()
        desk.face(straight, turned)
        assertEquals("${Signup.FACE_NOT_MATCHED} ${Signup.NEVER_MATCHES}", desk.trouble)
        assertEquals("a new cue each time", 2, sent(Signup.REKEY_CUE).size)
    }

    @Test
    fun rk24_aWipeDropsTheFormTheCueAndThePhotosAtOnce() {
        rekeyed()
        desk.faceCheck()
        assertNotNull(desk.cue)
        account.onWipe!!.invoke() // sign-out, another person
        assertNull("the camera closes", desk.cue)
        faceRoute = { Answer(502, "<html>") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertTrue(desk.photosWaiting)
        account.onWipe!!.invoke()
        assertFalse(desk.photosWaiting)
        val before = sent(Signup.REKEY_FACE).size
        desk.sendFace()
        assertEquals("nothing left to send", before, sent(Signup.REKEY_FACE).size)
        desk.rekeyForm = com.example.erp.core.Welcome.ReKey(RekeyReason.LOST_KEY)
        account.onWipe!!.invoke()
        assertNull(desk.rekeyForm)
    }

    // ---- Review of 4216f569 ----

    /** A desk whose network steps wait until the test runs them: answers that come after a wipe or an end. */
    private val jobs = mutableListOf<() -> Unit>()
    private fun deferredDesk() = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { jobs += it })
    private fun runJobs() {
        val now = jobs.toList()
        jobs.clear()
        now.forEach { it() }
    }

    @Test
    fun aCueThatArrivesAfterAWipeOpensNoCamera() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        realWipe()
        runJobs()
        assertNull("the answer left before the wipe", desk.cue)
    }

    @Test
    fun aFaceAnswerAfterAWipeChangesNothing() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        runJobs()
        desk.face(straight, turned)
        realWipe()
        runJobs()
        assertNull("the late answer keeps nothing", desk.record)
        assertNull(SignupStore(app).record)
    }

    @Test
    fun aReKeyAnswerAfterAWipeKeepsNoRecordInTheDesk() {
        desk = deferredDesk()
        rekeyStatus = true
        desk.rekey(rekeyForm, keys)
        realWipe()
        runJobs()
        assertNull(desk.record)
        assertNull("the late answer is not written after the wipe", SignupStore(app).record)
    }

    @Test
    fun photosAreNotSentAgainAfterTheCuesEndEvenBeforeTheTimer() {
        rekeyed()
        faceRoute = { Answer(502, "<html>") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertTrue(desk.photosWaiting)
        // The clock passes the end without the timer running (deep sleep).
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(121))
        desk.sendFace()
        assertEquals("only the first, lost one", 1, sent(Signup.REKEY_FACE).size)
        assertFalse(desk.photosWaiting)
        assertEquals(SignupDesk.CUE_RAN_OUT, desk.trouble)
    }

    @Test
    fun theCuesEndIsCheckedOnReturnToTheFront() {
        rekeyed()
        desk.faceCheck()
        assertNotNull(desk.cue)
        desk.checkCue()
        assertNotNull("still inside its time", desk.cue)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(121))
        desk.checkCue()
        assertNull(desk.cue)
        assertEquals(SignupDesk.CUE_RAN_OUT, desk.trouble)
    }

    @Test
    fun aLockKeyThePhoneErasedTakesTheCueAndThePhotosAtOnce() {
        rekeyed()
        faceRoute = { Answer(502, "<html>") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertTrue(desk.photosWaiting)
        desk.lockLost()
        assertFalse(desk.photosWaiting)
        desk.sendFace()
        assertEquals(1, sent(Signup.REKEY_FACE).size)
        desk.faceCheck()
        desk.lockLost()
        assertNull(desk.cue)
    }

    @Test
    fun whileAStatusRunsTheFaceCheckSaysWhyNothingHappens() {
        rekeyed()
        desk = deferredDesk()
        desk.poll(keys)
        desk.faceCheck()
        assertEquals(SignupDesk.CHECKING_NOW, desk.trouble)
        assertTrue("no cue asked", sent(Signup.REKEY_CUE).isEmpty())
        runJobs()
    }

    /** As `Account.wipe`: the sign-up's file first, then the desk's memory. */
    private fun realWipe() {
        SignupStore.forget(app)
        account.onWipe!!.invoke()
    }

    // ---- Review of 2a01e953 ----

    @Test
    fun aCueThatArrivesAfterTheLockKeyWasLostOpensNoCamera() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        desk.lockLost()
        runJobs()
        assertNull(desk.cue)
    }

    @Test
    fun theBackgroundTakesTheCueAndThePhotos_andACueOnItsWayOpensNothing() {
        rekeyed()
        faceRoute = { Answer(502, "<html>") }
        desk.faceCheck()
        desk.face(straight, turned)
        assertTrue(desk.photosWaiting)
        desk.left()
        assertFalse(desk.photosWaiting)
        desk.sendFace()
        assertEquals(1, sent(Signup.REKEY_FACE).size)
        desk.faceCheck()
        assertNotNull(desk.cue)
        desk.left()
        assertNull(desk.cue)
        desk = deferredDesk()
        desk.faceCheck()
        desk.left()
        runJobs()
        assertNull("asked before the background", desk.cue)
    }

    @Test
    fun aFaceMissIsCountedByItsCodeNeverByItsWords() {
        rekeyed()
        val other = com.example.erp.core.SignupAnswer.Refused("Other words.", code = "face_not_matched")
        desk.faceTrouble(other)
        desk.faceTrouble(other)
        assertEquals("Other words. ${Signup.NEVER_MATCHES}", desk.trouble)
        val words = com.example.erp.core.SignupAnswer.Refused(Signup.FACE_NOT_MATCHED, code = "cue_not_followed")
        desk.faceTrouble(words)
        desk.faceTrouble(words)
        assertEquals("the same words, another code", Signup.FACE_NOT_MATCHED, desk.trouble)
    }

    @Test
    fun photosSentWhileAStatusRunsWaitAndSayWhy() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        runJobs()
        faceRoute = { Answer(502, "<html>") }
        desk.face(straight, turned)
        runJobs()
        assertTrue(desk.photosWaiting)
        desk.poll(keys)
        desk.trouble = null
        desk.sendFace()
        assertEquals(SignupDesk.CHECKING_NOW, desk.trouble)
        assertTrue("kept for later", desk.photosWaiting)
        runJobs()
    }

    // ---- Review of e3895940 ----

    @Test
    fun aFaceAnswerAfterTheBackgroundStillCounts_andNoPhotoIsKept() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        runJobs()
        faceRoute = { Answer(403, """{"code": "face_not_matched"}""") }
        desk.face(straight, turned)
        desk.left()
        runJobs()
        assertEquals("the sentence of the answer", Signup.FACE_NOT_MATCHED, desk.trouble)
        assertFalse(desk.photosWaiting)
        desk.sendFace()
        assertEquals("nothing kept to send again", 1, sent(Signup.REKEY_FACE).size)
        desk.faceCheck()
        runJobs()
        faceRoute = { Answer(200, message("signup_id" to signupId, "state" to "face_matched")) }
        desk.face(straight, turned)
        desk.lockLost()
        runJobs()
        assertEquals("the record of the answer", SignupState.FACE_MATCHED, desk.record?.state)
        assertNull(desk.cue)
    }

    @Test
    fun aSecondMissAfterTheBackgroundStillNamesHr() {
        rekeyed()
        desk = deferredDesk()
        faceRoute = { Answer(403, """{"code": "face_not_matched"}""") }
        repeat(2) {
            desk.faceCheck()
            runJobs()
            desk.face(straight, turned)
            desk.left()
            runJobs()
        }
        assertEquals("${Signup.FACE_NOT_MATCHED} ${Signup.NEVER_MATCHES}", desk.trouble)
    }

    @Test
    fun tooManyTriesAfterAStopStillLocksTheFaceCheckToday() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        runJobs()
        faceRoute = { Answer(429, """{"code": "rekey_tries_exceeded"}""") }
        desk.face(straight, turned)
        desk.lockLost()
        runJobs()
        assertEquals(Signup.rekeyRefusal("rekey_tries_exceeded").sentence, desk.trouble)
        assertTrue("the tries-over date is set", desk.faceLocked)
    }

    @Test
    fun aLostFaceAnswerAfterTheBackgroundIsSaid_andNothingIsKept() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        runJobs()
        faceRoute = { Answer(502, "<html>") }
        desk.face(straight, turned)
        desk.left()
        runJobs()
        // Never "Send the photos again": that button went with the photos.
        assertEquals(SignupDesk.FACE_LOST_STOPPED, desk.trouble)
        assertFalse(desk.photosWaiting)
        desk.sendFace()
        assertEquals("nothing kept to send again", 1, sent(Signup.REKEY_FACE).size)
    }

    @Test
    fun aLostFaceAnswerAfterTheCueRanOutWithNoStopSaysItRanOut() {
        rekeyed()
        desk = deferredDesk()
        desk.faceCheck()
        runJobs()
        faceRoute = { Answer(502, "<html>") }
        desk.face(straight, turned)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(121))
        runJobs()
        assertEquals(SignupDesk.CUE_RAN_OUT, desk.trouble)
        assertFalse(desk.photosWaiting)
    }

    /** RK27 (S10): below the automatic line: waits for the project manager, said in plain words, also after a `status`. */
    @Test
    fun rk27_aFaceForTheProjectManagerSaysSoAndKeepsSayingIt() {
        rekeyed()
        faceRoute = { Answer(200, message("signup_id" to signupId, "state" to "face_mismatch_review")) }
        desk.faceCheck()
        desk.face(straight, turned)
        assertEquals(SignupState.FACE_MATCHED, desk.record?.state)
        assertEquals(Signup.REKEY_REVIEW, desk.words)
        statusState = "face_matched"
        desk.poll(keys)
        assertEquals("the same state: the same words", Signup.REKEY_REVIEW, desk.words)
    }

    /** RK26 (S10): accepted at once: `approved`, "Your new phone is ready.", and the next `status` makes the key. */
    @Test
    fun rk26_aNewPhoneAcceptedAtOnceSaysItIsReadyAndMakesTheKey() {
        rekeyed()
        faceRoute = { Answer(200, message("signup_id" to signupId, "state" to "approved")) }
        desk.faceCheck()
        desk.face(straight, turned)
        assertEquals(SignupState.APPROVED, desk.record?.state)
        assertEquals(Signup.REKEY_READY, desk.words)
        statusState = "approved"
        handLink = true
        desk.poll(keys)
        assertTrue(desk.hasKey)
    }

    /** P323: a sign-out's wipe left unfinished, with a step that still fails. */
    private fun wipeCannotFinish() {
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit()
        Account.wipeStepFault = { if (it == 3) throw IllegalStateException("broken step") }
    }

    /** P323 (Opus re-review of 8d02ee56a, 1): an invitation while a wipe cannot finish is never opened nor spent. */
    @Test
    fun p323_anInvitationIsNotSpentWhileAWipeCannotFinish() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        wipeCannotFinish()
        desk.poll(keys)
        assertEquals(Account.SIGNOUT_UNFINISHED, desk.trouble)
        assertTrue("the invitation was never opened", sso.requests.none { it.path.endsWith("/${Signup.FLOW}/") })
        assertTrue("no key made", keys.names.isEmpty())
        assertNull("no key sent", sentKey)
        assertNull("no key written", SignupStore(app).keyId)
        assertTrue(Account.wipeDue(app))
    }

    /**
     * P323 (Opus re-review of 8d02ee56a, 1): "Make my key" with nobody's data named (the earlier person is not known)
     * while a wipe cannot finish: no key, nothing sent, nothing written, the sign-out's sentence shown.
     */
    @Test
    fun p323_makeMyKeyMakesNoKeyWhileAWipeCannotFinish() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        keys.cancelMaking = true
        desk.poll(keys)
        assertEquals(SignupDesk.NOT_MADE, desk.trouble)
        keys.cancelMaking = false
        val before = sso.requests.size
        val made = keys.names.size
        wipeCannotFinish()
        desk.makeAgain(keys)
        assertEquals(Account.SIGNOUT_UNFINISHED, desk.trouble)
        assertEquals("no call to the sign-in service", before, sso.requests.size)
        assertEquals("no key made", made, keys.names.size)
        assertNull("no key sent", sentKey)
        assertNull("no key written", SignupStore(app).keyId)
        assertTrue(Account.wipeDue(app))
    }

    /**
     * P323 (the owner's agent's review, 22 December 2026): a wipe that finishes on its rerun at the invitation took the
     * open request; it is not stored again and its invitation is not used: the next person asks for their own.
     */
    @Test
    fun p323_aWipeFinishedAtTheInvitationNeverGoesOnWithTheEarlierRequest() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit()
        desk.poll(keys)
        assertFalse("finished on the rerun", Account.wipeDue(app))
        assertNull("not stored again", SignupStore(app).record)
        assertNull("nor in memory", desk.record)
        assertTrue("the invitation was never opened", sso.requests.none { it.path.endsWith("/${Signup.FLOW}/") })
        assertTrue("no key made", keys.names.isEmpty())
        assertFalse(desk.hasKey)
        assertEquals(SignupDesk.NOT_ASKED, desk.trouble)
    }

    /** P323 (Opus re-review of 798c37461, 2): no request is sent while a wipe cannot finish; once it can, the same tap sends. */
    @Test
    fun p323_aRequestIsSentOnlyOnceNoWipeIsLeft() {
        wipeCannotFinish()
        desk.send(form, keys, size = 640 to 480)
        assertEquals(Account.SIGNOUT_UNFINISHED, desk.trouble)
        assertTrue("nothing sent", sent(Signup.REQUEST).isEmpty())
        assertEquals("no fingerprint asked", 0, keys.asked)
        Account.wipeStepFault = {}
        desk.send(form, keys, size = 640 to 480)
        assertFalse("finished on the rerun", Account.wipeDue(app))
        assertEquals("sent once the wipe finished", 1, sent(Signup.REQUEST).size)
        assertFalse(desk.trouble == Account.SIGNOUT_UNFINISHED)
    }

    /**
     * P323 (Opus re-review of 798c37461, 3): "Make my key" after a lost answer opens the invitation again (not the key
     * step): while a wipe cannot finish, it is not opened.
     */
    @Test
    fun p323_makeMyKeyDoesNotOpenTheInvitationAgainWhileAWipeCannotFinish() {
        promptFails = 1
        approve()
        assertTrue(desk.enrolling)
        val step = SignupDesk::class.java.getDeclaredField("step").apply { isAccessible = true }.get(desk)
        assertFalse("the invitation branch, not the key step: $step", step is KeyFlow.Step.MakeKey)
        val before = sso.requests.size
        wipeCannotFinish()
        desk.makeAgain(keys)
        assertEquals(Account.SIGNOUT_UNFINISHED, desk.trouble)
        assertEquals("no call to the sign-in service", before, sso.requests.size)
        assertFalse(desk.hasKey)
    }

    /** P323: an invitation that belongs to no open request (test builds) still goes on once the wipe finished on its rerun. */
    @Test
    fun p323_aTestInvitationGoesOnOnceTheWipeIsFinished() {
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit()
        desk.testInvitation(Signup.invitation(inviteLink, "erp.example.invalid")!!, keys)
        assertFalse(Account.wipeDue(app))
        assertTrue(desk.hasKey)
    }

    /**
     * P323 (the owner's agent's review, 22 December 2026): the wipe could not delete the earlier person's open request:
     * neither this desk nor the one after a restart holds it, asks its `status` or gets its invitation, before the wipe
     * is finished and after.
     */
    @Test
    fun p323_aRequestTheWipeCouldNotDeleteIsNeverTheNextPersons() {
        desk.send(form, keys, size = 640 to 480)
        statusState = "approved"
        handLink = true
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit()
        Account.wipeStepFault = { if (it == 6) throw IllegalStateException("the sign-up's file") }
        assertTrue(account.wipeHolds())
        assertNotNull("still on the storage", SignupStore(app).record)
        assertNull("not in memory", desk.record)
        val asked = sent(Signup.STATUS).size
        desk.poll(keys)
        val fresh = SignupDesk(app, account, HttpTransport(server.base, "0.1.0", sso.base), scope, server.base to sso.base, "erp.example.invalid", main = { it() }, worker = { it() })
        assertNull("nor after a restart", fresh.record)
        fresh.poll(keys)
        Account.wipeStepFault = {}
        assertFalse("finished", account.wipeHolds())
        fresh.poll(keys)
        assertEquals("its status is never asked", asked, sent(Signup.STATUS).size)
        assertNull(SignupStore(app).record)
        assertTrue("no key made", keys.names.isEmpty())
        assertNull(fresh.record)
    }

    /** P323 (Opus review of dadb92dd3, 2): no re-key request and no fingerprint question while a wipe cannot finish. */
    @Test
    fun p323_noRekeyWhileAWipeCannotFinish() {
        wipeCannotFinish()
        desk.rekey(rekeyForm, keys)
        assertEquals(Account.SIGNOUT_UNFINISHED, desk.trouble)
        assertTrue("nothing sent", sent(Signup.REKEY_REQUEST).isEmpty())
        assertEquals("no fingerprint asked", 0, keys.asked)
    }

    /** P323 (Opus review of dadb92dd3, 3): once the wipe is finished, the earlier sentence goes; only the form's problems stay. */
    @Test
    fun p323_theSignOutSentenceGoesOnceTheWipeIsFinished() {
        wipeCannotFinish()
        desk.send(form, keys, size = 640 to 480)
        assertEquals(Account.SIGNOUT_UNFINISHED, desk.trouble)
        Account.wipeStepFault = {}
        desk.send(form, keys, size = 10 to 10) // a photo too small: a problem of the form
        assertFalse(Account.wipeDue(app))
        assertTrue("the form's problem is said", desk.problems.isNotEmpty())
        assertNull("no sign-out sentence left beside it", desk.trouble)
        assertTrue("nothing sent", sent(Signup.REQUEST).isEmpty())
    }
}
