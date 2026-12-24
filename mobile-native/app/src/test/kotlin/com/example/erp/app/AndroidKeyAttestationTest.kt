package com.example.erp.app

import android.content.Context
import androidx.biometric.BiometricPrompt
import com.example.erp.core.Asserted
import com.example.erp.core.AttestationCheck
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.Page
import com.example.erp.core.SignInConfig
import com.example.erp.core.Signup
import com.example.erp.core.Tracer
import com.example.erp.core.WebAuthn
import java.math.BigInteger
import java.net.CookieManager
import java.net.URLDecoder
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.SecureRandom
import java.security.Signature
import java.security.cert.CertificateFactory
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.util.Base64
import java.util.UUID
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog
import org.robolectric.shadows.ShadowLooper.idleMainLooper

/** Addresses are written from parts, so no host stands in the source as a link (repository rule). */
private const val WEB = "https:" + "//"

/**
 * b122: the sign-in service refused a phone key with py_webauthn's "Could not verify attestation statement signature
 * (Android Key)", on about half the tries of a real Samsung. These run the app's real enrolment (SignupDesk, KeyFlow,
 * the real JSON of HttpTransport, AppKey's makeCredential) against a pretend authentik that redoes py_webauthn 3.0's
 * registration checks in the same order, with the signature and leaf-key checks of `verify_android_key` (the chain and
 * extension checks are not reproduced), with a software key and a self-signed X.509 leaf standing in for the Keystore's.
 * Two relying parties of the two real hosts' lengths (stand-in names), and the real try's order: a first invitation
 * refused at its first step, then a new one. PK36: the app checks its own attestation before it sends it.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AndroidKeyAttestationTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val erpHost = "erp.example.com"

    /** The same lengths as the two real sign-in hosts (17 and 20 characters). */
    private val hosts = listOf("ptest.examplex.in", "test-sso.examplex.in")

    @Before
    fun clean() {
        for (file in listOf(SignupStore.FILE, Account.FILE, AppKey.FILE)) app.getSharedPreferences(file, Context.MODE_PRIVATE).edit().clear().commit()
        java.io.File(app.noBackupFilesDir, AppKey.COUNTERS).delete()
        ShadowLog.clear()
    }

    @Test
    fun bothRelyingPartiesKeysPassTheServersSignatureCheckEveryTime() {
        for (rp in hosts) repeat(10) {
            clean()
            val run = Run(rp)
            run.desk.testInvitation(run.invitation(), run.keys)
            assertEquals("$rp: one key, accepted", listOf<String?>(null), run.server.results)
            assertTrue(run.desk.hasKey)
        }
    }

    @Test
    fun aFirstInvitationRefusedAtItsFirstStepThenANewOneVerifies() {
        for (rp in hosts) {
            clean()
            val run = Run(rp)
            val first = run.invitation()
            run.server.refused += first.token
            run.desk.testInvitation(first, run.keys)
            assertFalse(run.desk.enrolling)
            assertEquals("nothing made at a refused first step", 0, run.chip.keys.size)
            run.desk.testInvitation(run.invitation(), run.keys)
            assertEquals("$rp: the second invitation's key is accepted", listOf<String?>(null), run.server.results)
            assertTrue(run.desk.hasKey)
        }
    }

    /** The service answers the key stage again with an error: the test build's one line; the next key passes. */
    @Test
    fun aKeyAnsweredWithAnErrorLogsTheCheckAndTheNextKeyVerifies() {
        val run = Run(hosts[1])
        run.server.refuseNext = 1
        val given = run.invitation()
        run.desk.testInvitation(given, run.keys)
        val line = ShadowLog.getLogsForTag("KeyFlow").map { it.msg }.single { it.startsWith("key check:") }
        assertTrue(line, Regex("key check: authData=\\d+ clientData=\\d+ attestation=\\d+ verifies=true sameKey=true strictDer=true").matches(line))
        run.desk.makeAgain(run.keys)
        assertEquals(listOf<String?>(null, null), run.server.results)
        assertTrue(run.desk.hasKey)
        // Fixed words, lengths and true/false only: no token, challenge or key in any line.
        val logs = ShadowLog.getLogs().joinToString("\n") { it.msg.orEmpty() }
        assertFalse(given.token in logs || run.server.issued.any { WebAuthn.b64url(it) in logs })
    }

    /** PK36: a signature in loose DER (the same r and s) is re-encoded by the app, and the server takes it at once. */
    @Test
    fun aLooseDerSignatureIsReEncodedAndVerifies() {
        val run = Run(hosts[1])
        run.chip.looseDer = 1
        run.desk.testInvitation(run.invitation(), run.keys)
        assertEquals("one key, accepted; no second fingerprint", listOf<String?>(null), run.server.results)
        assertEquals(1, run.asked)
        assertTrue(run.desk.hasKey)
        assertEquals(listOf("key self-check: der fixed"), selfCheckLines())
    }

    /** PK36: a signature not by x5c[0]'s key (the server's refusal) is never sent: one new key, and it is accepted. */
    @Test
    fun aSignatureThatDoesNotVerifyIsRemadeOnceThenSent() {
        val run = Run(hosts[1])
        run.chip.otherKey = 1
        run.desk.testInvitation(run.invitation(), run.keys)
        idleMainLooper()
        assertEquals(listOf<String?>(null), run.server.results)
        assertEquals(listOf("key self-check: failed, remade once"), selfCheckLines())
        assertEquals("the first question, then the remake's", listOf(AppKey.MAKE, AppKey.MAKE_AGAIN), run.titles)
        assertEquals("the remake says why as its second line", listOf(AppKey.MAKE_AGAIN_WHAT), run.whats)
        assertTrue(run.desk.hasKey)
        assertEquals("only the accepted key is left", 1, run.chip.keys.size)
    }

    /** PK36: two keys that do not verify: exactly one remake, then a stop with nothing sent and nothing kept. */
    @Test
    fun twoSignaturesThatDoNotVerifyStopWithNothingSent() {
        val run = Run(hosts[1])
        run.chip.otherKey = 5
        val given = run.invitation()
        run.desk.testInvitation(given, run.keys)
        idleMainLooper()
        assertEquals("nothing sent", emptyList<String?>(), run.server.results)
        assertEquals(2, run.asked)
        assertEquals(AppKey.SELF_CHECK, run.desk.trouble)
        assertFalse(run.desk.hasKey)
        assertEquals("no key left on the chip", 0, run.chip.keys.size)
        assertTrue(app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).all.isEmpty())
        assertEquals(listOf("key self-check: failed, remade once", "key self-check: failed again, nothing sent"), selfCheckLines())
        val logs = ShadowLog.getLogs().joinToString("\n") { it.msg.orEmpty() + " " + it.throwable?.toString().orEmpty() }
        assertFalse(given.token in logs || run.server.issued.any { WebAuthn.b64url(it) in logs })
    }

    /**
     * The real Samsung's refusal ("verifies=false sameKey=true strictDer=true"): "Make my key" tapped again, touches that
     * missed the sensor, and the earlier system prompt's answer arriving at the latest question. A tap while a question
     * is open makes no second key; an answer of an earlier question signs nothing; the next clean try is accepted.
     */
    @Test
    fun aDoubleTapAndAnEarlierPromptsAnswerNeverSignTheNewKey() {
        val host = Host()
        val run = Run(hosts[1], host.ask)
        val given = run.invitation()
        run.desk.testInvitation(given, run.keys)
        assertEquals(1, host.prompts.size)
        run.desk.makeAgain(run.keys)
        assertEquals("a second tap while the question is open: no second key, no second question", 1, run.chip.keys.size)
        assertEquals(1, host.prompts.size)
        assertTrue(ShadowLog.getLogsForTag("KeyFlow").any { it.msg == "make-key: second tap ignored" })
        host.cancel() // touches on the screen: the app's question ends, the system prompt stays alive
        assertEquals(SignupDesk.NOT_MADE, run.desk.trouble)
        assertEquals(0, run.chip.keys.size)
        host.launch = false // "Not launching prompt. Client activity was null"
        run.desk.makeAgain(run.keys)
        assertEquals(1, run.chip.keys.size)
        host.touch(0) // the earlier prompt answers into the new question
        assertEquals("nothing sent", emptyList<String?>(), run.server.results)
        assertEquals(PhoneLock.EARLIER, run.desk.trouble)
        assertEquals("the new key is deleted unsigned", 0, run.chip.keys.size)
        host.launch = true
        run.desk.makeAgain(run.keys)
        host.touch(host.prompts.size - 1)
        idleMainLooper()
        assertEquals(listOf<String?>(null), run.server.results)
        assertTrue(run.desk.hasKey)
        val logs = ShadowLog.getLogs().joinToString("\n") { it.msg.orEmpty() + " " + it.throwable?.toString().orEmpty() }
        assertFalse(given.token in logs || run.server.issued.any { WebAuthn.b64url(it) in logs })
    }

    @Test
    fun aMatchIsUsedOnlyWithTheQuestionsOwnObject() {
        val mine = Signature.getInstance("SHA256withECDSA")
        val earlier = Signature.getInstance("SHA256withECDSA")
        var used = 0
        val use: (BiometricPrompt.CryptoObject) -> LockResult = { used++; LockResult.Confirmed }
        assertEquals(LockResult.Confirmed, PhoneLock.answer(BiometricPrompt.CryptoObject(mine), BiometricPrompt.CryptoObject(mine), use))
        assertEquals(PhoneLock.EARLIER, (PhoneLock.answer(BiometricPrompt.CryptoObject(mine), BiometricPrompt.CryptoObject(earlier), use) as LockResult.Trouble).sentence)
        assertEquals(PhoneLock.EARLIER, (PhoneLock.answer(BiometricPrompt.CryptoObject(mine), null, use) as LockResult.Trouble).sentence)
        val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        assertTrue(PhoneLock.answer(BiometricPrompt.CryptoObject(cipher), BiometricPrompt.CryptoObject(javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")), use) is LockResult.Trouble)
        assertEquals("only the own object was used", 1, used)
    }

    /**
     * Every way a key's question can end (or never end) leaves the next tap working: it opens a new question, and that
     * key is accepted. "never answers" is the phone's case: the prompt went away and no answer came at all.
     */
    @Test
    fun everyEndOfAKeysQuestionLetsTheNextTapWork() {
        val ends: List<Pair<String, (Host) -> Unit>> = listOf(
            "cancelled or dismissed" to { h -> h.end(LockResult.Cancelled) },
            "a sensor error" to { h -> h.end(LockResult.Trouble("The fingerprint sensor did not answer (code 5). Try again.")) },
            "an earlier prompt's answer" to { h -> h.prompts += Signature.getInstance("SHA256withECDSA"); h.touch(h.prompts.lastIndex) },
            "never answers" to { _ -> },
        )
        for ((how, end) in ends) {
            clean()
            val host = Host()
            val run = Run(hosts[0], host.ask)
            run.desk.testInvitation(run.invitation(), run.keys)
            end(host)
            run.now += 2_000
            run.desk.makeAgain(run.keys)
            assertEquals("$how: the next tap opens a new question", 2, host.questions.size)
            host.touch(host.prompts.lastIndex)
            idleMainLooper()
            assertEquals(how, listOf<String?>(null), run.server.results)
            assertTrue(how, run.desk.hasKey)
        }
        assertTrue(ShadowLog.getLogsForTag("KeyFlow").any { it.msg == "make-key: unanswered question dropped" })
    }

    /** The remake's question (PK36) cancelled: plain words, and the next tap makes a key that is accepted. */
    @Test
    fun theRemakesQuestionCancelledLeavesTheNextTapWorking() {
        val host = Host()
        val run = Run(hosts[1], host.ask)
        run.chip.otherKey = 1
        run.desk.testInvitation(run.invitation(), run.keys)
        host.touch(0) // the first key fails the app's own check: the remake asks
        assertEquals(2, host.questions.size)
        host.cancel()
        assertEquals(SignupDesk.NOT_MADE, run.desk.trouble)
        assertEquals("nothing sent", emptyList<String?>(), run.server.results)
        run.desk.makeAgain(run.keys) // at once: the question has ended, so this is no double tap
        assertEquals(3, host.questions.size)
        host.touch(host.prompts.lastIndex)
        assertEquals(listOf<String?>(null), run.server.results)
        assertTrue(run.desk.hasKey)
    }

    /** A dropped question that answers after all: its key goes, nothing is sent, the accepted key stays. */
    @Test
    fun aDroppedQuestionsLateAnswerIsIgnoredAndItsKeyDeleted() {
        val host = Host()
        val run = Run(hosts[1], host.ask)
        run.desk.testInvitation(run.invitation(), run.keys)
        run.now += 2_000
        run.desk.makeAgain(run.keys)
        host.touch(host.prompts.lastIndex)
        assertEquals(listOf<String?>(null), run.server.results)
        host.late(0)
        assertEquals("nothing more sent", listOf<String?>(null), run.server.results)
        assertTrue(ShadowLog.getLogsForTag("KeyFlow").any { it.msg == "make-key: stale result ignored" })
        assertEquals("only the accepted key has a record", 1, app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).all.size)
        assertTrue(run.desk.hasKey)
    }

    /**
     * androidx's one callback per screen, as the phone showed it: each question replaces the callback; a system prompt
     * still alive answers into the latest question, through PhoneLock's real [PhoneLock.answer]. [launch] false: the
     * new question's prompt is never shown.
     */
    private class Host {
        val questions = mutableListOf<Triple<Signature, (LockResult) -> Unit, (Signature) -> LockResult>>()
        val prompts = mutableListOf<Signature>()
        var launch = true

        val ask: AskFingerprint = { _, signature, done, onMatch ->
            questions += Triple(signature, done, onMatch)
            if (launch) prompts += signature
        }

        /** The sensor touched on system prompt [prompt]: the answer reaches the latest question. */
        fun touch(prompt: Int) {
            val (asked, done, onMatch) = questions.last()
            done(PhoneLock.answer(BiometricPrompt.CryptoObject(asked), BiometricPrompt.CryptoObject(prompts[prompt])) { onMatch(it.signature!!) })
        }

        fun end(result: LockResult) = questions.last().second(result)

        fun cancel() = end(LockResult.Cancelled)

        /** Question [index]'s own callback answers late, with its own object. */
        fun late(index: Int) {
            val (asked, done, onMatch) = questions[index]
            done(PhoneLock.answer(BiometricPrompt.CryptoObject(asked), BiometricPrompt.CryptoObject(asked)) { onMatch(it.signature!!) })
        }
    }

    /** OpenSSL (the server) refuses a non-canonical DER signature that some verifiers take; the check sees it. */
    @Test
    fun theCheckSeesANonCanonicalSignature() {
        val chip = CertChip()
        val rp = hosts[0]
        val scope = KeyScope.of(rp)!!
        val key = AppKey(app, chip, lockReady = { true }, owner = { null }, scope = { scope })
        var made: KeyOutcome<Created>? = null
        val challenge = ByteArray(32).also { SecureRandom().nextBytes(it) }
        key.makeCredential(CreateRequest.own(scope, rp, WEB + rp, challenge, ByteArray(64) { 0x61 }, listOf(-7L), emptyList())!!, touch) { made = it }
        val good = (made as KeyOutcome.Done).value
        assertTrue(AttestationCheck.of(good).run { verifies && sameKey && strictDer })
        assertTrue(canonicalDer(good.signature))
        val padded = Created(good.credentialId, good.clientDataJson, good.authenticatorData, padR(good.signature), good.chain)
        assertFalse(AttestationCheck.of(padded).strictDer)
        assertFalse("the server's own reading refuses it too", canonicalDer(padded.signature))
        // The lossless re-encoding gives back exactly the chip's canonical bytes, which verify.
        assertTrue(AttestationCheck.canonical(padded.signature)!!.contentEquals(good.signature))
        assertTrue(AttestationCheck.canonical(byteArrayOf(0x30, 0x03, 0x02, 0x01, 0x00)) == null)
        val otherLeaf = Created(good.credentialId, good.clientDataJson, good.authenticatorData, good.signature, listOf(selfSigned(pair())))
        assertFalse(AttestationCheck.of(otherLeaf).run { verifies || sameKey })
    }

    // ---- the run: the app's real enrolment against the pretend service ----

    private val touch: AskFingerprint = { _, signature, done, onMatch -> done(onMatch(signature)) }

    private fun selfCheckLines() = ShadowLog.getLogsForTag("AppKey").map { it.msg }.filter { it.startsWith("key self-check:") }

    private inner class Run(rp: String, ask: AskFingerprint? = null) {
        val chip = CertChip()
        var now = 0L
        var asked = 0
        val titles = mutableListOf<String>()
        /** The second line each PK36 remake was asked with. */
        val whats = mutableListOf<String>()
        private val counted: AskFingerprint = { title, signature, done, onMatch ->
            asked++
            titles += title
            done(onMatch(signature))
        }
        val scope = KeyScope.of(rp)!!
        val server = Authentik(rp)
        private val appKey = AppKey(app, chip, lockReady = { true }, owner = { null }, scope = { scope })
        val keys = object : KeyAsk {
            override fun confirm(what: String, done: (Boolean, String?) -> Unit) = done(true, null)
            override fun make(request: CreateRequest, userName: String, done: (KeyOutcome<Created>) -> Unit) = appKey.makeCredential(request, ask ?: counted, remake = { what -> whats += what; ask ?: counted }, done = done)
            override fun sign(request: GetRequest, done: (KeyOutcome<Asserted>) -> Unit) = appKey.getAssertion(request, touch, route = AppKey.Route.OWN, done = done)
            override fun confirmed(credentialId: ByteArray) = appKey.confirmed(credentialId)
            override fun discard(credentialId: ByteArray) = appKey.discard(credentialId)
            override fun giveUp(credentialId: ByteArray) = appKey.giveUp(credentialId)
        }
        private val erp = WEB + erpHost
        private val sso = WEB + rp
        private val account = Account(app, SignInConfig(erp, "client-1", erpHost, "/signed-in"), "0.1.0", PhoneLock(app), Tracer())
        val desk = SignupDesk(app, account, Wire(erp, sso, server::answer), scope, erp to sso, erpHost, main = { it() }, worker = { it() }, invitations = true, clock = { now })

        fun invitation() = Signup.invitation("$erp${Signup.INVITE_PATH}#itoken=${UUID.randomUUID()}&flow=${Signup.FLOW}", erpHost)!!
    }

    /** The real transport's JSON (`JSONObject(json).toString()`, read back with `settingsMap`), without a network. */
    private class Wire(erp: String, sso: String, private val server: (String, String?) -> String?) : HttpTransport(erp, "0.1.0", sso) {
        override fun hop(jar: CookieManager, address: String, json: Map<String, Any?>?, enrol: Boolean): Page? {
            val text = server(address, json?.let { JSONObject(it).toString() }) ?: return null
            return Page(200, null, settingsMap(JSONObject(text)))
        }
    }

    /**
     * authentik 2026.8's enrolment flow as the app meets it, with py_webauthn 3.0's `verify_registration_response` order:
     * client data (type, challenge, origin), the attestation object, rpIdHash, flags, then `verify_android_key`'s
     * signature over authData || SHA-256(clientDataJSON) with x5c[0]'s key and the leaf-key match. [results]: per key
     * sent, null when accepted, else py_webauthn's words.
     */
    private inner class Authentik(private val rp: String) {
        val refused = mutableSetOf<String>()
        val results = mutableListOf<String?>()
        val issued = mutableListOf<ByteArray>()
        var refuseNext = -1
        private val challenges = mutableMapOf<String, ByteArray>()
        private val taken = mutableSetOf<String>()

        /** user.id: authentik's `uid`, a SHA-256 hex digest, as UTF-8 (64 bytes). */
        private val userId = WebAuthn.sha256("user".toByteArray()).joinToString("") { "%02x".format(it) }.toByteArray()
        private val prompt = """{"component": "ak-stage-prompt", "fields": [{"field_key": "app_key_attestation_object"}, {"field_key": "app_key_client_data"}]}"""

        fun answer(address: String, body: String?): String? {
            val executor = "$WEB$rp/api/v3/flows/executor/${Signup.FLOW}/?query="
            if (!address.startsWith(executor)) return null // the ERP's sign-in after the enrolment: not part of this check
            val token = URLDecoder.decode(address.removePrefix(executor), "UTF-8").removePrefix("itoken=")
            if (token in refused) return """{"component": "ak-stage-access-denied", "error_message": "Invalid invite/invite not found"}"""
            if (body == null) return if (token in taken) prompt else registration(token)
            val json = JSONObject(body)
            return when (json.getString("component")) {
                "ak-stage-authenticator-webauthn" -> {
                    val response = json.getJSONObject("response").getJSONObject("response")
                    val why = verify(response.getString("clientDataJSON"), response.getString("attestationObject"), challenges.getValue(token))
                    results += why
                    val refuse = refuseNext-- == 1
                    if (why != null || refuse) {
                        JSONObject(JSONObject(registration(token)).toMap() + ("response_errors" to mapOf("response" to listOf(mapOf("string" to (why ?: "refused"), "code" to "invalid"))))).toString()
                    } else {
                        taken += token
                        prompt
                    }
                }
                "ak-stage-prompt" -> """{"component": "xak-flow-redirect", "to": "/if/user/"}"""
                else -> null
            }
        }

        private fun registration(token: String): String {
            val challenge = ByteArray(32).also { SecureRandom().nextBytes(it) }
            challenges[token] = challenge
            issued += challenge
            return JSONObject(
                mapOf(
                    "component" to "ak-stage-authenticator-webauthn",
                    "registration" to mapOf(
                        "rp" to mapOf("id" to rp, "name" to "authentik"),
                        "user" to mapOf("id" to WebAuthn.b64url(userId), "name" to "name@example.com", "displayName" to "Name"),
                        "challenge" to WebAuthn.b64url(challenge),
                        // py_webauthn's default order: EdDSA first.
                        "pubKeyCredParams" to listOf(-8, -7, -36, -37, -38, -39, -257, -258, -259).map { mapOf("type" to "public-key", "alg" to it) },
                        "timeout" to 60000, "excludeCredentials" to emptyList<Any>(),
                        "authenticatorSelection" to mapOf("residentKey" to "required", "requireResidentKey" to true, "userVerification" to "required"),
                        "attestation" to "direct",
                    ),
                ),
            ).toString()
        }

        private fun verify(clientDataText: String, attestationText: String, challenge: ByteArray): String? {
            val clientData = Base64.getUrlDecoder().decode(clientDataText)
            val parsed = JSONObject(String(clientData, Charsets.UTF_8))
            if (parsed.getString("type") != "webauthn.create") return "type"
            if (!Base64.getUrlDecoder().decode(parsed.getString("challenge")).contentEquals(challenge)) return "challenge"
            if (parsed.getString("origin") != WEB + rp) return "origin"
            val attestation = CborIn(Base64.getUrlDecoder().decode(attestationText)).read() as Map<*, *>
            val authData = attestation["authData"] as ByteArray
            if (!authData.copyOfRange(0, 32).contentEquals(WebAuthn.sha256(rp.toByteArray()))) return "rpIdHash"
            val flags = authData[32].toInt()
            if (flags and 0x01 == 0 || flags and 0x04 == 0 || flags and 0x40 == 0) return "flags"
            if (attestation["fmt"] != "android-key") return "fmt"
            val statement = attestation["attStmt"] as Map<*, *>
            if (statement["alg"] != -7L) return "alg"
            val sig = statement["sig"] as ByteArray
            val leaf = CertificateFactory.getInstance("X.509").generateCertificate(((statement["x5c"] as List<*>).first() as ByteArray).inputStream()).publicKey as ECPublicKey
            val signed = authData + WebAuthn.sha256(clientData)
            val verifies = canonicalDer(sig) && Signature.getInstance("SHA256withECDSA").run {
                initVerify(leaf)
                update(signed)
                verify(sig)
            }
            if (!verifies) return SIGNATURE_REFUSED
            val idLength = ((authData[53].toInt() and 0xFF) shl 8) or (authData[54].toInt() and 0xFF)
            val cose = CborIn(authData, 55 + idLength).read() as Map<*, *>
            if (BigInteger(1, cose[-2L] as ByteArray) != leaf.w.affineX || BigInteger(1, cose[-3L] as ByteArray) != leaf.w.affineY) {
                return "Certificate public key did not match credential public key (Android Key)"
            }
            return null
        }
    }

    private fun JSONObject.toMap(): Map<String, Any?> = settingsMap(this)

    companion object {
        const val SIGNATURE_REFUSED = "Could not verify attestation statement signature (Android Key)"

        fun pair(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

        /** OpenSSL's reading of an ECDSA signature: two positive INTEGERs whose canonical re-encoding is the same bytes. */
        fun canonicalDer(sig: ByteArray): Boolean = runCatching {
            require(sig[0] == 0x30.toByte())
            var at = 2
            val values = List(2) {
                require(sig[at] == 0x02.toByte())
                val length = sig[at + 1].toInt()
                BigInteger(sig.copyOfRange(at + 2, at + 2 + length)).also { at += 2 + length }
            }
            val body = values.flatMap { v -> v.toByteArray().let { listOf(0x02.toByte(), it.size.toByte()) + it.toList() } }
            values.all { it.signum() > 0 } && (listOf(0x30.toByte(), body.size.toByte()) + body).toByteArray().contentEquals(sig)
        }.getOrDefault(false)

        /** The same signature with a needless 0x00 before r (r was minimal, so now it is not): non-canonical, same value. */
        fun padR(sig: ByteArray): ByteArray {
            val end = 4 + sig[3]
            val wider = byteArrayOf(0) + sig.copyOfRange(4, end)
            val body = byteArrayOf(0x02, wider.size.toByte()) + wider + sig.copyOfRange(end, sig.size)
            return byteArrayOf(0x30, body.size.toByte()) + body
        }

        private fun der(tag: Int, vararg parts: ByteArray): ByteArray {
            val body = parts.fold(ByteArray(0)) { all, part -> all + part }
            val length = when {
                body.size < 0x80 -> byteArrayOf(body.size.toByte())
                body.size < 0x100 -> byteArrayOf(0x81.toByte(), body.size.toByte())
                else -> byteArrayOf(0x82.toByte(), (body.size shr 8).toByte(), body.size.toByte())
            }
            return byteArrayOf(tag.toByte()) + length + body
        }

        private fun bytes(vararg values: Int) = ByteArray(values.size) { values[it].toByte() }

        /** A self-signed X.509 v3 leaf for [pair] (ecdsa-with-SHA256): the stand-in for the Keystore's attestation leaf. */
        fun selfSigned(pair: KeyPair): ByteArray {
            val algorithm = der(0x30, der(0x06, bytes(0x2A, 0x86, 0x48, 0xCE, 0x3D, 0x04, 0x03, 0x02)))
            val name = der(0x30, der(0x31, der(0x30, der(0x06, bytes(0x55, 0x04, 0x03)), der(0x0C, "Android Keystore Key".toByteArray()))))
            val validity = der(0x30, der(0x17, "260101000000Z".toByteArray()), der(0x17, "360101000000Z".toByteArray()))
            val tbs = der(0x30, der(0xA0, der(0x02, bytes(2))), der(0x02, bytes(1)), algorithm, name, validity, name, pair.public.encoded)
            val sig = Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(tbs) }.sign()
            return der(0x30, tbs, algorithm, der(0x03, bytes(0) + sig))
        }
    }

    /**
     * The Keystore's stand-in: a software key, its self-signed leaf first in the chain. [otherKey]: the next signers sign
     * with another key than the one attested; [looseDer]: the next signatures come with a needless 0x00 before r.
     */
    private class CertChip : KeyChip {
        val keys = mutableMapOf<String, KeyPair>()
        var otherKey = 0
        var looseDer = 0

        override fun make(alias: String, challenge: ByteArray): Pair<ECPublicKey, List<ByteArray>> {
            val made = pair()
            keys[alias] = made
            return made.public as ECPublicKey to listOf(selfSigned(made), selfSigned(pair()))
        }

        override fun signer(alias: String): Signature? {
            val key = keys[alias] ?: return null
            val signing = if (otherKey-- > 0) pair() else key
            val loose = looseDer-- > 0
            return Loose(loose).apply { initSign(signing.private) }
        }

        override fun delete(alias: String) {
            keys.remove(alias)
        }

        override fun aliases(): List<String> = keys.keys.toList()
    }

    /** SHA256withECDSA whose output is made loose DER when [loose] (the chip's bytes, before the app's own check). */
    private class Loose(private val loose: Boolean) : Signature("SHA256withECDSA") {
        private val inner = Signature.getInstance("SHA256withECDSA")

        override fun engineInitSign(privateKey: java.security.PrivateKey) = inner.initSign(privateKey)
        override fun engineInitVerify(publicKey: java.security.PublicKey) = inner.initVerify(publicKey)
        override fun engineUpdate(b: Byte) = inner.update(b)
        override fun engineUpdate(b: ByteArray, off: Int, len: Int) = inner.update(b, off, len)
        override fun engineSign(): ByteArray = inner.sign().let { if (loose) padR(it) else it }
        override fun engineVerify(sigBytes: ByteArray): Boolean = inner.verify(sigBytes)
        @Deprecated("not used") override fun engineSetParameter(param: String?, value: Any?) = Unit
        @Deprecated("not used") override fun engineGetParameter(param: String?): Any? = null
    }

    /** A CBOR reader for the server's side (definite lengths only, as the app writes). */
    private class CborIn(private val bytes: ByteArray, private var at: Int = 0) {
        fun read(): Any {
            val head = bytes[at++].toInt() and 0xFF
            val info = head and 31
            val n = when {
                info < 24 -> info.toLong()
                info in 24..27 -> (0 until (1 shl (info - 24))).fold(0L) { v, _ -> (v shl 8) or (bytes[at++].toLong() and 0xFF) }
                else -> error("not definite")
            }
            return when (head shr 5) {
                0 -> n
                1 -> -1 - n
                2 -> bytes.copyOfRange(at, at + n.toInt()).also { at += n.toInt() }
                3 -> String(bytes, at, n.toInt(), Charsets.UTF_8).also { at += n.toInt() }
                4 -> List(n.toInt()) { read() }
                5 -> (0 until n).associate { read() to read() }
                else -> error("not WebAuthn CBOR")
            }
        }
    }
}
