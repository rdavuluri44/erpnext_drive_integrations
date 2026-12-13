package com.example.erp.app

import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.CrashReport
import com.example.erp.core.Door
import com.example.erp.core.KeyState
import com.example.erp.core.LockNumbers
import com.example.erp.core.Outcome
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.SignIn
import com.example.erp.core.SignInConfig
import com.example.erp.core.SignInFailure
import com.example.erp.core.Tokens
import com.example.erp.core.Tracer
import com.example.erp.core.Welcome
import java.net.InetAddress
import java.net.ServerSocket
import java.net.SocketException
import java.net.URI
import java.net.URLDecoder
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * Sign-in against a pretend server on this computer: every row of the path table in `core` SignIn.kt that needs
 * the app's own parts (the connection, the safe, the plain file, the wipe). Named by the row's number.
 * The fingerprint cannot be asked on a computer: "the key was made" and "the app was opened" are played by opening
 * the session with a data key, exactly what a match does.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AccountTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val settingsBefore = SettingsInUse.now
    private var wall = START_MS
    private var running = 50_000L
    private val ping = "frappe.ping"
    private val callId = "req_0123456789abcdef"

    private class Request(val path: String, val head: String, val body: String) {
        val bearer: String? get() = head.lineSequence().firstOrNull { it.startsWith("Authorization:", ignoreCase = true) }?.substringAfter("Bearer ")?.trim()
        val form: Map<String, String> get() = body.split("&").filter { "=" in it }.associate { URLDecoder.decode(it.substringBefore("="), "UTF-8") to URLDecoder.decode(it.substringAfter("="), "UTF-8") }
    }

    /** A server that answers every request by its script and keeps what it was sent. */
    private inner class Pretend : AutoCloseable {
        private val socket = ServerSocket(0, 20, InetAddress.getByName("127.0.0.1"))
        val requests = CopyOnWriteArrayList<Request>()
        val base: String = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
        val config = SignInConfig(base, "client-1", "erp.example.com", "/signed-in")

        // The script: what this server says. Changed by a test to play a path.
        @Volatile var user = "a@example.com"
        @Volatile var minimum = "0.0.0"
        @Volatile var contract: String? = SignIn.KNOWN_CONTRACTS.first()
        @Volatile var settings: String? = null
        @Volatile var bootstrapStatus = 200

        /** The refusal code of a `bootstrap` that is not 200 (`no_access`, P134); null: none. */
        @Volatile var bootstrapCode: String? = null

        /** DA-1: the code of a refused token's 401 (`account_disabled`, the owner's PR #286); null: none. */
        @Volatile var tokenCode: String? = null

        /** One header line sent with every 401 (Opus M-1: `WWW-Authenticate: Bearer error="invalid_token"`); null: none. */
        @Volatile var refusalHeader: String? = null

        /** Runs after each renewal was handed out (Opus B1: the account switched off just after it). */
        @Volatile var onRenew: () -> Unit = {}

        /** How `report_crash` answers (P150): its status and refusal code. */
        @Volatile var crashStatus = 200
        @Volatile var crashCode: String? = null

        /** Set: the whole `bootstrap` answer (its "message"), shaped as the test needs. */
        @Volatile var boot: String? = null
        @Volatile var codeStatus = 200
        @Volatile var renewStatus = 200
        /** The OAuth `error` of a refused renewal (S13, S35). */
        @Volatile var renewError = "invalid_grant"
        /** P216 (S9): a refused renewal's own `code` (as Frappe's AuthenticationError answers it), instead of [renewError]. */
        @Volatile var renewCode: String? = null

        /** Runs once in place of the next renewal's answer (P216: another request renews meanwhile); null: none. */
        @Volatile var beforeRenewal: (() -> Unit)? = null
        @Volatile var challenge: String? = null

        /** Holds a renewal's answer until opened, to play a renewal that is still on its way. */
        @Volatile var renewGate: java.util.concurrent.CountDownLatch? = null

        /** Holds the answer to a ping until opened, to play a call that is still on its way. */
        @Volatile var pingGate: java.util.concurrent.CountDownLatch? = null

        /** Holds the answer to one function until opened, to play a call that is still on its way. */
        @Volatile var gate: Pair<String, java.util.concurrent.CountDownLatch>? = null

        /** How many calls waited at [gate]: a test proves its call was really held. */
        val gateWaits = java.util.concurrent.atomic.AtomicInteger()

        /** S10: a method's answers in turn (status and body), before its usual one; empty: the usual one. */
        val scripted = java.util.concurrent.ConcurrentHashMap<String, ArrayDeque<Pair<Int, String>>>()

        /** False: the server hands out tokens and then accepts none of them (an account switched off). */
        @Volatile var acceptsWhatItIssues = true

        /** The access tokens the server accepts; a renewal ends the one before. */
        val valid: MutableSet<String> = java.util.Collections.synchronizedSet(mutableSetOf())

        @Volatile var issued = 0

        @Volatile var revoked = 0

        /** Whose each access token is, and the phone rows as the real server keeps them: one per person. */
        val owners = java.util.concurrent.ConcurrentHashMap<String, String>()
        val phones = java.util.concurrent.ConcurrentHashMap<String, String>()

        /** SF1: the pretend server's clock (the test's `wall`); each access token lives an hour, as Frappe's do. */
        @Volatile var clock: () -> Long = { 0L }
        val expires = java.util.concurrent.ConcurrentHashMap<String, Long>()

        /** S34: the server's own time for `bootstrap`'s `server_now_utc` (by default the test's `wall`); null: not sent. */
        @Volatile var serverNow: (() -> Long)? = { wall }

        private fun issue(): String {
            issued++
            owners["access-$issued"] = user
            expires["access-$issued"] = clock() + 3_600_000L
            valid.clear()
            if (acceptsWhatItIssues) valid += "access-$issued"
            return """{"access_token": "access-$issued", "refresh_token": "refresh-$issued", "token_type": "Bearer", "expires_in": 3600, "scope": "all openid"}"""
        }

        private fun answer(request: Request): Pair<Int, String> {
            val method = request.path.removePrefix("/api/method/")
            val refused = """{"error": "invalid_grant"}"""
            if (method == SignIn.TOKEN) {
                val form = request.form
                return when (form["grant_type"]) {
                    // As the server does: the verifier must be the one whose challenge the browser was sent with.
                    "authorization_code" -> when {
                        codeStatus != 200 -> codeStatus to refused
                        form["code"] == "code-1" && SignIn.challenge(form["code_verifier"].orEmpty()) == challenge && form["client_id"] == "client-1" -> 200 to issue()
                        else -> 400 to refused
                    }
                    "refresh_token" -> when {
                        renewGate?.await(5, java.util.concurrent.TimeUnit.SECONDS) == false -> 503 to refused
                        beforeRenewal != null -> {
                            val first = beforeRenewal!!
                            beforeRenewal = null
                            first()
                            401 to """{"exc_type": "AuthenticationError", "code": "refresh_raced"}"""
                        }
                        renewStatus != 200 -> renewStatus to (renewCode?.let { """{"exc_type": "AuthenticationError", "code": "$it"}""" } ?: """{"error": "$renewError"}""")
                        form["refresh_token"] == "refresh-$issued" -> 200 to issue().also { onRenew() }
                        else -> 400 to refused
                    }
                    else -> 400 to """{"error": "unsupported_grant_type"}"""
                }
            }
            if (method == "frappe.ping") pingGate?.await(5, java.util.concurrent.TimeUnit.SECONDS)
            // A held call was accepted when it arrived; it is answered when the gate opens.
            val accepted = request.bearer in valid && (expires[request.bearer] ?: Long.MAX_VALUE) > clock()
            gate?.let { (held, latch) -> if (method == held) { gateWaits.incrementAndGet(); latch.await(5, java.util.concurrent.TimeUnit.SECONDS) } }
            // Everything else needs a token the server still accepts.
            if (!accepted) return 401 to """{"exc_type": "AuthenticationError"${tokenCode?.let { ", \"code\": \"$it\"" }.orEmpty()}}"""
            scripted[method.substringBefore('?')]?.let { queue -> synchronized(queue) { queue.removeFirstOrNull() } }?.let { return it }
            return when (method) {
                SignIn.BOOTSTRAP -> if (boot != null) 200 to """{"message": $boot}""" else if (bootstrapStatus != 200) bootstrapStatus to """{"exc_type": "PermissionError"${bootstrapCode?.let { ", \"code\": \"$it\"" }.orEmpty()}}""" else 200 to """{"message": {"user": "$user", "full_name": "Person of $user", "manager": false,
                    "sites": [{"name": "SITE-1", "label": "Site A"}], "check_in_sites": [], "employee": null, "version": "0.2.0",
                    "contract": ${contract?.let { "\"$it\"" }}, "minimum_app_version": "$minimum"${settings?.let { ", \"settings\": $it" }.orEmpty()}${serverNow?.let { ", \"server_now_utc\": \"${java.time.Instant.ofEpochMilli(it())}\"" }.orEmpty()}}}"""
                SignIn.REVOKE -> {
                    revoked++
                    valid -= request.form["token"].orEmpty() // that token only, as the server does
                    200 to "{}"
                }
                // As mobile_push does: one phone per person; an address signed in by someone else moves to them;
                // a removal touches only the caller's own row.
                SignIn.REGISTER_PHONE, SignIn.FORGET_PHONE -> {
                    val owner = owners[request.bearer].orEmpty()
                    val address = org.json.JSONObject(request.body).getString("token")
                    synchronized(phones) {
                        if (method == SignIn.REGISTER_PHONE) {
                            phones.entries.removeIf { it.value == address }
                            phones[owner] = address
                        } else if (phones[owner] == address) {
                            phones.remove(owner)
                        }
                    }
                    200 to """{"message": {"ok": true}}"""
                }
                // As phone_app.api.report_crash answers (P150): {ok, report_id, repeated, group}, or a refusal with its code.
                CrashReport.METHOD -> if (crashStatus != 200) crashStatus to """{"exc_type": "ValidationError", "code": ${crashCode?.let { "\"$it\"" }}}"""
                    else 200 to """{"message": {"ok": true, "report_id": "${org.json.JSONObject(org.json.JSONObject(request.body).getString("report")).getString("report_id")}", "repeated": false, "group": "0123456789abcdef"}}"""
                else -> 200 to """{"message": "pong"}"""
            }
        }

        private val worker = thread {
            while (!socket.isClosed) {
                val client = try {
                    socket.accept()
                } catch (e: SocketException) {
                    break
                }
                // Each connection on its own thread: a call held at a gate must not hold up the next person's sign-in.
                thread { client.use {
                    val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                    val first = input.readLine().orEmpty()
                    val head = StringBuilder()
                    var length = 0
                    while (true) {
                        val line = input.readLine() ?: break
                        if (line.isEmpty()) break
                        head.appendLine(line)
                        if (line.startsWith("Content-Length:", ignoreCase = true)) length = line.substringAfter(":").trim().toInt()
                    }
                    val chars = CharArray(length)
                    var read = 0
                    while (read < length) {
                        val n = input.read(chars, read, length - read)
                        if (n < 0) break
                        read += n
                    }
                    val request = Request(first.split(" ").getOrElse(1) { "" }, head.toString(), String(chars, 0, read))
                    requests += request
                    val (status, body) = answer(request)
                    val bytes = body.toByteArray()
                    val extra = refusalHeader?.takeIf { status == 401 }?.let { "$it\r\n" }.orEmpty()
                    client.getOutputStream().apply { write("HTTP/1.1 $status Answer\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n$extra\r\n".toByteArray() + bytes); flush() }
                } }
            }
        }

        /** The functions asked so far, in order. */
        val asked: List<String> get() = requests.map { it.path.removePrefix("/api/method/") }

        /** No connection from here on: nothing listens. */
        override fun close() {
            socket.close()
            worker.join(3000)
        }
    }

    private companion object {
        /** The test's clock at its start, a plausible time (2026-12-01): the server's own time is read only within 2020-2200. */
        const val START_MS = 1_796_083_200_000L
        const val MAILBOXES = """["office@example.com", "site-a@example.com"]"""
        const val DOWNLOAD = "https" + "://erp.example.com/app-download"
        const val OFFICE = "\"office@example.com\""
    }

    /** S34: which start of the phone this is; -1: the phone does not say. */
    private var boot = -1

    /** B46: the phone's automatic time (`Settings.Global.AUTO_TIME`). */
    private var autoTime = true

    /** Set: the sign-in's token endpoint is refused as not safe, as a certificate the app does not trust would be. */
    @Volatile private var tokenUnsafe: Reply.Unsafe? = null

    /** True for a call (method, token) refused as not safe, as a certificate the app does not trust would be. */
    @Volatile private var callUnsafe: (String, String?) -> Boolean = { _, _ -> false }

    /** Runs while a picture is on its way (cleanup 2.40). */
    @Volatile private var duringPicture: () -> Unit = {}

    /** [limitMs]: every call's total time limit (b59) instead of the real ones; [renewWaitMs]: a call's wait for a renewal on its way. */
    private fun account(server: Pretend, version: String = "0.1.0", config: SignInConfig = server.config, tracer: Tracer = Tracer(), askAddress: (() -> String?)? = null, limitMs: Long? = null, renewWaitMs: Long = 25_000) =
        Account(app, config, version, PhoneLock(app), tracer, wall = { wall }, running = { running }, askAddress = askAddress, boot = { boot }, autoTime = { autoTime }, renewWaitMs = renewWaitMs, transport = { base, v ->
            object : HttpTransport(base, v, limit = { method, save -> com.example.erp.core.CallLimits.totalMs(method, save)?.let { limitMs ?: it } }) {
                override fun form(method: String, fields: String, trackingId: String, bearer: String?, streamed: Boolean): Reply =
                    tokenUnsafe?.takeIf { method == SignIn.TOKEN } ?: super.form(method, fields, trackingId, bearer, streamed)

                override fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean): Reply =
                    if (callUnsafe(method, bearer)) Reply.Unsafe("SSLHandshakeException") else super.callAs(bearer, method, args, trackingId, read)

                override fun fetch(bearer: String?, method: String, args: Map<String, String?>, part: java.io.File, size: Long, trackingId: String, progress: (Long) -> Unit, seen: ((String?, Long) -> Unit)?): Fetched =
                    if (callUnsafe(method, bearer)) Fetched.Unsafe(false) else super.fetch(bearer, method, args, part, size, trackingId, progress, seen)

                // Cleanup 2.40: a picture answered by the test itself; [duringPicture] runs while it is on its way.
                override fun picture(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, refused: (com.example.erp.core.Reply.Answer) -> Unit): ByteArray? =
                    duringPicture().let { "JPEG".toByteArray() }
            }
        })

    private fun param(address: String, name: String) = address.substringAfter("?").split("&").first { it.startsWith("$name=") }.substringAfter("=")

    /** The person taps "Sign in", signs in in the browser, and the browser hands them back with a good code. */
    private fun signIn(account: Account, server: Pretend) {
        val address = account.begin()!!
        server.challenge = param(address, "code_challenge")
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))
    }

    /** A fingerprint match: the key is there and the app is open. */
    private fun open(account: Account): Boolean {
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
        Session.open(ByteArray(32) { 7 })
        return account.opened()
    }

    private fun signedInAndOpen(server: Pretend, tracer: Tracer = Tracer()): Account = account(server, tracer = tracer).also { signIn(it, server); open(it) }

    /** The server ends the sign-in: it accepts no token and renews none. The next call finds out. */
    private fun serverEndsIt(server: Pretend, account: Account) {
        server.valid.clear()
        server.renewStatus = 400
        account.transport.call(ping, emptyMap(), callId)
        server.renewStatus = 200
    }

    private fun stored(name: String): String? = Safe(app).get(name)
    private fun storedRaw(): Map<String, *> = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).all
    private fun plain(file: String): Map<String, *> = app.getSharedPreferences(file, Context.MODE_PRIVATE).all
    private fun person(door: Door) = (door as Door.In).person.user
    private fun screen(key: KeyState, open: Boolean, account: Account) = SignIn.screen(key, null, open, account.door, account.waiting, standIn = false)
    private val nothing = emptyMap<String, Any?>()

    @After
    fun restore() {
        DECISIONS.forget()
        Session.lock()
        SettingsInUse.now = settingsBefore
        forgetHrDraft()
        forgetTaskDraft()
    }

    /**
     * S10 (SD2, SD5, SD6): an approval whose answer was lost goes signed, is kept with its header, and the outbox sends
     * the same request with the same signature and body again; carried out once, it is told "Approval sent.".
     */
    @Test
    fun sd6_aDecisionWithALostAnswerIsSentAgainBySelfWithTheSameSignature() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        DECISIONS.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), "Approve PE-1")
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val args = mapOf("name" to "PE-1", "action" to "Approve", "request_id" to callId)
        server.scripted[method] = ArrayDeque(listOf(503 to "{}"))
        val first = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, args)
        assertTrue(first.kept)
        assertEquals(com.example.erp.core.SignedDecision.KEPT, first.sentence)
        fun header(r: Request) = r.head.lineSequence().firstOrNull { it.startsWith("X-Signed-Decision:") }?.substringAfter(":")?.trim()
        val sent = server.requests.last { it.path.endsWith(method) }
        val signed = header(sent)!!
        val document = org.json.JSONObject(String(java.util.Base64.getUrlDecoder().decode(signed.substringBeforeLast('.'))))
        assertEquals("a@example.com", document.getString("user"))
        assertEquals(method, document.getString("method"))
        assertEquals(callId, document.getString("request_id"))
        assertEquals(com.example.erp.core.SignedDecision.digest(sent.body), document.getString("body_sha256"))
        assertTrue("signed by the key the fingerprint unlocked", java.security.Signature.getInstance("SHA256withECDSA").apply {
            initVerify(pair.public)
            update(com.example.erp.core.SignedDecision.PREFIX.toByteArray() + java.util.Base64.getUrlDecoder().decode(signed.substringBeforeLast('.')))
        }.verify(java.util.Base64.getUrlDecoder().decode(signed.substringAfterLast('.'))))
        DECISIONS.forget() // a restart in between: only the outbox's copy is left
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""))
        val box = OutboxStore.of(app)
        assertEquals("kept with its header", signed, box.decisionHeader(callId))
        box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        val again = server.requests.filter { it.path.endsWith(method) }
        assertEquals("sent again once by itself; asked: ${server.requests.map { it.path.substringAfterLast('.') }}; told: ${box.told}; waiting: ${box.waiting}", 2, again.size)
        assertEquals("the same signature: never signed again", signed, header(again[1]))
        assertEquals("the same body", sent.body, again[1].body)
        assertEquals("the same request ID", callId, org.json.JSONObject(again[1].body).getString("request_id"))
        assertEquals(com.example.erp.core.SignedDecision.SENT, box.told.single().sentence)
        box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        assertEquals("carried out once", 2, server.requests.count { it.path.endsWith(method) })
        box.forget()
        Unit
    }

    private fun armedNow() {
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        DECISIONS.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), "Approve PE-1")
    }

    private fun signedHeader(r: Request) = r.head.lineSequence().firstOrNull { it.startsWith("X-Signed-Decision:") }?.substringAfter(":")?.trim()

    /** S10, SD9: `signature_used`, `request_status` says done: the same call once more, with the same header, gives the first answer. */
    @Test
    fun sd9_signatureUsedOfACarriedOutRequestGivesItsFirstAnswer() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(417 to """{"code": "signature_used"}""", 200 to """{"message": {"code": "done", "state": "Approved"}}"""))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": true, "state": "done", "keep_days": 90}}"""))
        val result = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertEquals(com.example.erp.core.Outcome.SAVED, result.outcome)
        assertFalse(result.kept)
        val calls = server.requests.filter { it.path.endsWith(method) }
        assertEquals("the same call once more", 2, calls.size)
        assertEquals("with the same header", signedHeader(calls[0]), signedHeader(calls[1]))
        assertEquals(1, server.requests.count { it.path.contains(com.example.erp.core.Requests.STATUS) })
        assertTrue(OutboxStore.of(app).waiting.isEmpty())
    }

    /**
     * SD12 (b99, cleanup 3.62 b; Opus review 1): `signature_used` with `not_received` right after the first send may be a
     * slow first call still running (the server answers the same then): kept like `in_progress`, never closed.
     */
    @Test
    fun sd12_aRecentFirstSendWithASpentSignatureIsKeptNotClosed() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(417 to """{"code": "signature_used"}"""))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""))
        val codes = com.example.erp.core.RefusalCodes(account.transport)
        val result = Saver(Tracer(), codes).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertTrue("kept: it sends by itself", result.kept)
        assertEquals(com.example.erp.core.SignedDecision.KEPT, result.sentence)
        assertEquals(com.example.erp.core.SignedDecision.USED, codes.take(callId))
        val box = OutboxStore.of(app)
        assertTrue("first sent now", System.currentTimeMillis() - box.keptDecision(callId)!!.madeAt < 60_000)
        // Asked again by the outbox, still within the server's abandoned-call time: still kept, nothing told.
        val notReceived = 200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(List(20) { notReceived })
        server.scripted[method] = ArrayDeque(List(10) { 417 to """{"code": "signature_used"}""" })
        box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        assertTrue("sent again by itself", server.requests.count { it.path.endsWith(method) } >= 2)
        assertTrue("nothing told", box.told.isEmpty())
        assertEquals(callId, box.waiting.single().id)
        box.forget()
        Unit
    }

    /** SD12 through the outbox: past the abandoned-call time and still `not_received`: told once and gone. */
    @Test
    fun sd12_anOldFirstSendWithASpentSignatureIsToldOnceAndGoes() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val box = OutboxStore.of(app)
        // A known boot count (Robolectric has none, and an unknown one never closes it early: cleanup 3.64 b).
        box.phoneClock = { com.example.erp.core.ClockMark(System.currentTimeMillis(), android.os.SystemClock.elapsedRealtime(), 3) }
        assertTrue(box.keepDecision(method, mapOf("name" to "PE-1", "request_id" to callId), callId, "eyJ1Ijoi.MEUCIQ",
            mark = box.phoneClock().let { it.copy(wallMs = it.wallMs - com.example.erp.core.SignedDecision.USED_LOST_AFTER_MS, sinceBootMs = it.sinceBootMs - com.example.erp.core.SignedDecision.USED_LOST_AFTER_MS) }))
        val notReceived = 200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(notReceived, notReceived, notReceived, notReceived))
        server.scripted[method] = ArrayDeque(listOf(417 to """{"code": "signature_used"}""", 417 to """{"code": "signature_used"}"""))
        box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        assertEquals("sent once", 1, server.requests.count { it.path.endsWith(method) })
        assertEquals(com.example.erp.core.SignedDecision.USED_LOST, box.told.single().sentence)
        assertTrue(box.waiting.isEmpty())
        box.forget()
        Unit
    }

    /** S10, SD9 and SD6: not carried out yet, kept like `in_progress`; the second call's lost answer is kept too. */
    @Test
    fun sd9_signatureUsedOfARequestNotDoneYetIsKeptAndSoIsALostSecondAnswer() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val box = OutboxStore.of(app)
        armedNow()
        server.scripted[method] = ArrayDeque(listOf(417 to """{"code": "signature_used"}"""))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": true, "state": "in_progress", "keep_days": 90}}"""))
        val first = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertTrue("kept, sends by itself", first.kept)
        assertEquals(com.example.erp.core.SignedDecision.KEPT, first.sentence)
        assertEquals(signedHeader(server.requests.last { it.path.endsWith(method) }), box.decisionHeader(callId))
        box.forget()
        val other = "req_" + "1".repeat(16)
        armedNow()
        server.scripted[method] = ArrayDeque(listOf(417 to """{"code": "signature_used"}""", 503 to "{}"))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": true, "state": "done", "keep_days": 90}}"""))
        val second = Saver(Tracer(), account.transport).save(other, "Decide approval", method, mapOf("name" to "PE-2", "request_id" to other))
        assertTrue("the second call's lost answer goes through the keep rule", second.kept)
        assertEquals(signedHeader(server.requests.last { it.path.endsWith(method) }), box.decisionHeader(other))
        box.forget()
        Unit
    }

    /** S10: a decision with no fingerprint given goes unsigned and is never kept (the server says why). */
    @Test
    fun sd6_aDecisionWithoutASignatureIsNotKept() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(503 to "{}"))
        val result = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertFalse(result.kept)
        assertFalse(server.requests.last { it.path.endsWith(method) }.head.contains("X-Signed-Decision"))
        assertTrue(OutboxStore.of(app).waiting.isEmpty())
    }

    @Test
    fun s1FirstSignInKeepsTheTokensInMemoryUntilTheKeyIsMadeThenOnlyInTheSafe() = Pretend().use { server ->
        val account = account(server)
        assertEquals(Welcome.NeedsSignIn(), screen(KeyState.NONE, false, account))
        val address = account.begin()!!
        assertTrue(address, address.startsWith(server.base + "/api/method/frappe.integrations.oauth2.authorize?client_id=client-1&"))
        assertEquals("S256", param(address, "code_challenge_method"))
        assertEquals(Door.Out(started = true), account.door)
        assertEquals("nothing is asked of the server before the person comes back", emptyList<String>(), server.asked)
        server.challenge = param(address, "code_challenge")
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))

        assertEquals(listOf(SignIn.TOKEN, SignIn.BOOTSTRAP), server.asked)
        val exchange = server.requests[0]
        assertTrue(exchange.head, exchange.head.contains("Content-Type: application/x-www-form-urlencoded"))
        assertEquals(setOf("grant_type", "code", "redirect_uri", "client_id", "code_verifier"), exchange.form.keys)
        assertEquals(server.config.returnAddress, exchange.form["redirect_uri"])
        assertNull("the exchange carries no token: there is none yet", exchange.bearer)
        assertEquals("the start call carries the new token", "access-1", server.requests[1].bearer)
        assertFalse("a token is never part of an address", server.requests.any { "access" in it.path || "refresh" in it.path })

        assertEquals("a@example.com", person(account.door))
        assertEquals("a@example.com", account.user)
        assertTrue(account.waiting)
        assertEquals("nothing secret is on the phone before the key exists", nothing, storedRaw())
        assertEquals(Welcome.MakeKey, screen(KeyState.NONE, false, account))

        // The key is made: the tokens and the start answer go into the safe, sealed, and nowhere else.
        assertTrue(open(account))
        assertFalse(account.waiting)
        assertEquals(Tokens("access-1", "refresh-1", wall + 3_600_000), Tokens.parse(stored(Account.TOKENS)))
        assertTrue(stored(Account.START).orEmpty().contains("a@example.com"))
        assertEquals(setOf(Account.TOKENS, Account.START), storedRaw().keys)
        assertFalse("sealed, not readable", storedRaw().values.any { "access-1" in it.toString() || "example.com" in it.toString() })
        // S34: the server's `key_unused_days` and the last opening, plain beside the lock numbers (no secrets); S35: B70's
        // last word, yes or no.
        assertEquals(setOf("user", "name", "lock-away-minutes", "lock-misses", "lock-offline-hours", "key-unused-days", "last-used", "last-used-phone-clock", "last-used-since-boot", "last-used-boot",
            "last-answer-server", "last-answer-since-boot", "last-answer-boot", "signout-on-unauthorized-client"), plain(Account.FILE).keys)
        assertNull("the app itself is shown", screen(KeyState.PRESENT, true, account))
        // A locked app has no token: nothing is sent.
        Session.lock()
        val before = server.requests.size
        assertEquals(Reply.Answer(401), account.transport.call(ping, emptyMap(), callId))
        assertEquals(before, server.requests.size)
    }

    @Test
    fun s2SigningInAgainWhileTheAppIsOpenPutsTheTokensStraightIntoTheSafe() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        serverEndsIt(server, account)
        assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
        assertEquals(Welcome.NeedsSignIn(SignInFailure.ENDED.sentence), screen(KeyState.PRESENT, true, account))
        signIn(account, server)
        assertEquals("a@example.com", person(account.door))
        assertFalse(account.waiting)
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
    }

    @Test
    fun s3AWrongStateIsRefusedAndNothingIsSent() = Pretend().use { server ->
        val account = account(server)
        val address = account.begin()!!
        account.returned(server.config.returnAddress + "?code=code-1&state=someone-elses")
        // Owner's review, 30 Nov: a link that is not this attempt's own leaves it in progress, so another app cannot
        // cancel a sign-in with an explicit intent; nothing was sent.
        assertEquals(Door.Out(started = true), account.door)
        assertEquals(emptyList<String>(), server.asked)
        account.returned(server.config.returnAddress + "?state=x")
        assertEquals(Door.Out(started = true), account.door)
        // The right return still signs in.
        server.challenge = param(address, "code_challenge")
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))
        assertEquals("a@example.com", person(account.door))
    }

    @Test
    fun s4TheSameReturnASecondTimeChangesNothingForASignedInPerson() = Pretend().use { server ->
        val account = account(server)
        val address = account.begin()!!
        server.challenge = param(address, "code_challenge")
        val link = server.config.returnAddress + "?code=code-1&state=" + param(address, "state")
        account.returned(link)
        open(account)
        val door = account.door
        val asked = server.asked.size
        account.returned(link)
        account.returned(server.config.returnAddress + "?error=access_denied&state=x")
        assertEquals(door, account.door)
        assertEquals(asked, server.asked.size)
        assertEquals("access-1", Tokens.parse(stored(Account.TOKENS))?.access)
    }

    @Test
    fun s6ACodeTheServerRefusesLeavesNothingBehind() = Pretend().use { server ->
        val account = account(server)
        server.codeStatus = 400 // a code for another client, a used one, an old one
        signIn(account, server)
        assertEquals(Door.Out(SignInFailure.REFUSED.sentence), account.door)
        assertEquals(listOf(SignIn.TOKEN), server.asked)
        assertFalse(account.waiting)
        assertNull(account.user)
        assertFalse(open(account))
        assertEquals(nothing, storedRaw())
        // The server's own check, played as it is: a verifier that does not fit the challenge is refused too.
        server.codeStatus = 200
        val address = account.begin()!!
        server.challenge = SignIn.challenge("another-verifier")
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))
        assertEquals(Door.Out(SignInFailure.REFUSED.sentence), account.door)
    }

    @Test
    fun s7TheBrowserClosedHalfWayLeavesSignInAndANewAttemptEndsTheOld() = Pretend().use { server ->
        val account = account(server)
        val first = account.begin()!!
        // The person comes back without a return: still "Sign in", with a line that one was started.
        assertEquals(Welcome.NeedsSignIn(started = true), screen(KeyState.NONE, false, account))
        val second = account.begin()!!
        assertNotEquals(param(first, "state"), param(second, "state"))
        assertNotEquals(param(first, "code_challenge"), param(second, "code_challenge"))
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(first, "state"))
        // The old attempt's link is not the new attempt's own: refused, and the new one stays in progress (S3).
        assertEquals(Door.Out(started = true), account.door)
        assertEquals(emptyList<String>(), server.asked)
        // No browser on the phone: said, and no attempt stays behind.
        val third = account.begin()!!
        account.notStarted()
        assertEquals(Door.Out(SignInFailure.NO_BROWSER.sentence), account.door)
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(third, "state"))
        assertEquals(emptyList<String>(), server.asked)
    }

    @Test
    fun s8AReturnAfterTheAppWasKilledFindsNothingInProgress() = Pretend().use { server ->
        val state = param(account(server).begin()!!, "state")
        // A new process: the attempt lived in memory only.
        val account = account(server)
        account.returned(server.config.returnAddress + "?code=code-1&state=$state")
        assertEquals(Door.Out(SignInFailure.NOT_EXPECTED.sentence), account.door)
        assertEquals(emptyList<String>(), server.asked)
    }

    @Test
    fun s9AReturnAfterTenMinutesIsNotTried() = Pretend().use { server ->
        val account = account(server)
        val address = account.begin()!!
        running += SignIn.RETURN_WITHIN_MS + 1
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))
        assertEquals(Door.Out(SignInFailure.TOO_LATE.sentence), account.door)
        assertEquals(emptyList<String>(), server.asked)
    }

    @Test
    fun s11AnExpiredTokenIsRenewedBeforeTheCallAndThePairReplacedInOneWrite() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        wall += 3_600_000
        assertEquals(mapOf("value" to "pong"), (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).fields)
        assertEquals(listOf(SignIn.TOKEN, ping), server.asked)
        assertEquals(mapOf("grant_type" to "refresh_token", "refresh_token" to "refresh-1", "client_id" to "client-1"), server.requests[0].form)
        assertNull(server.requests[0].bearer)
        assertEquals("access-2", server.requests[1].bearer)
        assertEquals(Tokens("access-2", "refresh-2", wall + 3_600_000), Tokens.parse(stored(Account.TOKENS)))
        // Still good: the next call renews nothing.
        account.transport.call(ping, emptyMap(), callId)
        assertEquals(listOf(SignIn.TOKEN, ping, ping), server.asked)
    }

    @Test
    fun s12ARefusedTokenIsRenewedOnceAndTheCallMadeAgain() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        server.valid.clear() // the server no longer accepts it, though the clock says it is good
        val reply = account.transport.call(ping, mapOf("a" to "b"), callId) as Reply.Answer
        assertEquals(200, reply.status)
        // Opus M1: the write's bare 401 is checked once with a read of the start under the same token.
        assertEquals(listOf(ping, SignIn.BOOTSTRAP, SignIn.TOKEN, ping), server.asked)
        assertEquals(listOf("access-1", "access-1", null, "access-2"), server.requests.map { it.bearer })
        assertEquals("the same call again", server.requests[0].body, server.requests[3].body)
        assertTrue("with the same tracking number", server.requests[3].head.contains("X-Request-ID: $callId"))
        assertEquals("a@example.com", person(account.door))
    }

    @Test
    fun s13ARefusedRenewalSignsOutAndKeepsThePersonsOtherData() = Pretend().use { server ->
        val tracer = Tracer()
        val account = signedInAndOpen(server, tracer)
        val leave = StandInDraft.requestId
        server.requests.clear()
        server.valid.clear()
        server.renewStatus = 400 // signed out in the browser, a second phone took over, or the account was switched off
        val result = Saver(tracer, account.transport).save(callId, "Check-in", ping, emptyMap())
        assertEquals(Outcome.NOT_SIGNED_IN, result.outcome)
        assertEquals(listOf(ping, SignIn.BOOTSTRAP, SignIn.TOKEN), server.asked) // Opus M1: the read of the start
        assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
        assertEquals("the tokens and the start answer are gone", nothing, storedRaw())
        assertFalse(account.waiting)
        // What is the person's stays for when they sign in again: who they are, the key, the open app, the unsent form.
        assertEquals("a@example.com", account.user)
        assertTrue(PhoneLock.hasKey(app))
        assertTrue(Session.isOpen)
        assertEquals(leave, StandInDraft.requestId)
        // Nothing more is sent for nobody.
        assertEquals(Reply.Answer(401), account.transport.call(ping, emptyMap(), callId))
        assertEquals(3, server.asked.size)
    }

    /** S35: `unauthorized_client` ends the sign-in only with the admin's switch (B70); by default the tokens are kept. */
    @Test
    fun s35UnauthorizedClientSignsOutOnlyWithTheAdminsSwitch() = Pretend().use { server ->
        try {
            val account = signedInAndOpen(server)
            server.valid.clear()
            server.renewStatus = 400
            server.renewError = "unauthorized_client"
            // The default (no): kept, as no answer.
            assertTrue(account.transport.call(ping, emptyMap(), callId) is Reply.NoConnection)
            assertEquals("a@example.com", person(account.door))
            assertEquals("access-1", Tokens.parse(stored(Account.TOKENS))?.access)
            // The admin's switch on: the same answer ends the sign-in, as S13.
            SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.SIGNOUT_ON_UNAUTHORIZED_CLIENT, true)!!
            account.transport.call(ping, emptyMap(), callId)
            assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
            assertEquals("the tokens are gone", nothing, storedRaw())
        } finally {
            SettingsInUse.now = settingsBefore
        }
    }

    /**
     * S35 (MD, 9 Dec, A): the server's last word on B70 is kept on the phone, so a renewal after a restart, before any
     * start answer, follows it; sign-out takes it away and the next sign-in starts from the default.
     */
    @Test
    fun s35TheKeptSwitchHoldsAfterARestartAndGoesWithTheSignOut() = Pretend().use { server ->
        server.settings = """{"signout_on_unauthorized_client": "yes"}"""
        val first = signedInAndOpen(server)
        until("the start answer is used") { first.door is Door.In }
        val prefs = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        assertTrue(prefs.getBoolean(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT, false))
        // A restart: the settings in memory are the door's again, the kept word stays.
        SettingsInUse.now = settingsBefore
        Session.lock()
        server.valid.clear()
        server.renewStatus = 400
        server.renewError = "unauthorized_client"
        val again = account(server)
        open(again)
        again.transport.call(ping, emptyMap(), callId)
        assertEquals(Door.Out(SignInFailure.ENDED.sentence), again.door)
        assertEquals("the tokens are gone", null, stored(Account.TOKENS))
        assertTrue("an ending keeps it for the same person", prefs.getBoolean(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT, false))
        // The next sign-in starts from the default: gone at the exchange, even one that fails.
        server.codeStatus = 400
        signIn(again, server)
        assertFalse("gone at the next sign-in", prefs.contains(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT))
        // Sign-out wipes it too: the next person starts from the default no.
        prefs.edit().putBoolean(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT, true).commit()
        again.signOut()
        assertFalse(prefs.contains(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT))
    }

    /** S35: a kept yes is replaced by the server's next word, no. */
    @Test
    fun s35ALaterStartAnswerOfNoReplacesAKeptYes() = Pretend().use { server ->
        server.settings = """{"signout_on_unauthorized_client": "yes"}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val prefs = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        assertTrue(prefs.getBoolean(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT, false))
        server.settings = """{"signout_on_unauthorized_client": "no"}"""
        account.start()
        until("the new start answer is used") { !SettingsInUse.now.signoutOnUnauthorizedClient }
        assertTrue(prefs.contains(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT))
        assertFalse(prefs.getBoolean(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT, true))
    }

    @Test
    fun s14ARenewalWithoutAnAnswerKeepsTheSignIn() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.valid.clear()
        // P216 (S9): a server failure at the renewal (500, 502, 503), even with the server's own ending code in it.
        for ((status, code) in listOf(500 to null, 502 to null, 503 to null, 500 to "refresh_reused")) {
            server.renewStatus = status
            server.renewCode = code
            // Still signed in, so the call is "no connection", never "signed out" (review, 30 Nov).
            assertTrue("$status", account.transport.call(ping, emptyMap(), callId) is Reply.NoConnection)
            assertEquals("a@example.com", person(account.door))
            assertEquals("access-1", Tokens.parse(stored(Account.TOKENS))?.access)
        }
        server.renewCode = null
        // The server is well again: the same tokens renew.
        server.renewStatus = 200
        assertEquals(200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
        // No connection at all, with a token the clock calls expired: kept as well.
        wall += 3_600_000
        server.close()
        assertTrue(account.transport.call(ping, emptyMap(), callId) is Reply.NoConnection)
        assertEquals("a@example.com", person(account.door))
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
    }

    @Test
    fun aRenewalRefusedAsNotSafeSaysSoKeepsTheSignInAndWipesNothing() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.valid.clear()
        for (refusal in listOf(Reply.Unsafe("SSLHandshakeException"), Reply.Unsafe("SSLHandshakeException", clock = true))) {
            tokenUnsafe = refusal
            server.requests.clear()
            // The call: not "no connection", not "signed out"; the person reads the not-safe (or wrong-clock) sentence.
            val reply = account.transport.call(ping, emptyMap(), callId)
            assertEquals(refusal, reply)
            assertEquals(refusal.sentence, Saver(Tracer(), account.transport).save(callId, "Check-in", ping, emptyMap()).sentence)
            val part = java.io.File(app.cacheDir, "unsafe.part").apply { delete() }
            assertEquals(Fetched.Unsafe(refusal.clock), account.fetch(ping, emptyMap(), part, 1, {}))
            // Kept: the person, the tokens; one try each, never a loop.
            assertEquals("a@example.com", person(account.door))
            assertEquals("access-1", Tokens.parse(stored(Account.TOKENS))?.access)
            assertTrue(PhoneLock.hasKey(app))
            assertEquals(3, server.requests.count { it.path.contains(ping) })
        }
        tokenUnsafe = null
        // Safe again: the same tokens renew.
        assertEquals(200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
    }

    @Test
    fun s15ARefusalRightAfterAGoodRenewalSignsOutAndNeverLoops() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        // The account was switched off: whatever the server still hands out, it accepts none of it.
        server.valid.clear()
        server.acceptsWhatItIssues = false
        assertEquals(401, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
        // Opus M1: a write's 401 without a code is checked once with a read of the start, each time.
        assertEquals("one renewal, the call once more, and no further", listOf(ping, SignIn.BOOTSTRAP, SignIn.TOKEN, ping, SignIn.BOOTSTRAP), server.asked)
        assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
        assertEquals(nothing, storedRaw())
    }

    /** Review, 30 Nov: a renewal that answers after sign-out puts nothing back, and the server is told to end that pair. */
    @Test
    fun aRenewalThatAnswersAfterSignOutPutsNothingBack() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        wall += 3_600_000 // the token is due: the next call renews it first
        val gate = java.util.concurrent.CountDownLatch(1)
        server.renewGate = gate
        val call = thread { account.transport.call(ping, emptyMap(), callId) }
        val until = System.currentTimeMillis() + 5_000
        while (SignIn.TOKEN !in server.asked && System.currentTimeMillis() < until) Thread.sleep(10)
        assertEquals("the renewal is on its way", listOf(SignIn.TOKEN), server.asked)
        account.signOut(null) // the wipe; the server is not told in this test
        gate.countDown()
        call.join(5_000)
        assertFalse("the old pair waits nowhere", account.waiting)
        assertEquals("nothing went back into the safe", nothing, storedRaw())
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
        val told = System.currentTimeMillis() + 5_000
        while (server.revoked == 0 && System.currentTimeMillis() < told) Thread.sleep(10)
        assertEquals("the renewed pair was ended on the server", 1, server.revoked)
        assertFalse("and never used", ping in server.asked)
    }

    /** Cleanup 2.40: a picture comes with the sign-in; one whose person changed while it came is never handed on. */
    @Test
    fun aPictureOfASignInThatEndedMeanwhileIsDropped() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        assertEquals("JPEG", account.picture("custom_hr.api.entry_photo", mapOf("name" to "FAE-1"))?.let { String(it) })
        duringPicture = { account.signOut(null) }
        assertNull(account.picture("custom_hr.api.entry_photo", mapOf("name" to "FAE-1")))
        assertNull("signed out: nothing is asked", account.picture("custom_hr.api.entry_photo", mapOf("name" to "FAE-1")))
    }

    /** b59: waits until [check] holds (another thread's call has reached the server), at most 5 s. */
    private fun until(check: () -> Boolean) {
        val end = System.currentTimeMillis() + 5_000
        while (!check() && System.currentTimeMillis() < end) Thread.sleep(10)
    }

    /** b59, two threads: two calls that both need a renewal spend the renewal token once; both go on with the new pair. */
    @Test
    fun twoCallsThatNeedARenewalAtOnceRenewOnce() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        wall += 3_600_000 // both calls find the token due
        val gate = java.util.concurrent.CountDownLatch(1)
        server.renewGate = gate
        val replies = CopyOnWriteArrayList<Reply>()
        val first = thread { replies += account.transport.call(ping, emptyMap(), callId) }
        until { SignIn.TOKEN in server.asked }
        val second = thread { replies += account.transport.call(ping, emptyMap(), callId) }
        Thread.sleep(200) // the second call is waiting for the first one's renewal, not making its own
        gate.countDown()
        first.join(5_000)
        second.join(5_000)
        assertEquals("one renewal", 1, server.asked.count { it == SignIn.TOKEN })
        assertEquals(listOf(200, 200), replies.map { (it as Reply.Answer).status })
        assertEquals("both with the new pair", listOf("access-2", "access-2"), server.requests.filter { it.path.endsWith(ping) }.map { it.bearer })
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
    }

    /**
     * b59, lost answer: a renewal past its time limit is "no answer". The sign-in stays with its pair, nothing is wiped,
     * and a call that waited for it is never told "signed out"; the next call renews again.
     */
    @Test
    fun aRenewalPastItsLimitKeepsTheSignInAndTheNextCallRenews() = Pretend().use { server ->
        val account = account(server, limitMs = 400).also { signIn(it, server); open(it) }
        server.requests.clear()
        server.valid.clear() // the server refuses the token: the call renews
        // The renewal is held (never opened: after 5 s the server answers it with a failure, renewing nothing).
        server.renewGate = java.util.concurrent.CountDownLatch(1)
        val reply = account.reader.call(ping, emptyMap(), callId)
        assertEquals(Reply.NoConnection("the renewal got no answer"), reply)
        assertEquals("a@example.com", person(account.door))
        assertEquals("access-1", Tokens.parse(stored(Account.TOKENS))?.access)
        server.renewGate = null
        assertEquals(200, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
    }

    /**
     * P216 (S9): the server ended the sign-in at the renewal (`refresh_reused`, `sign_in_ended`, `sign_in_expired`): signed
     * out with its own plain sentence, the tokens gone, the unsent check-in kept sealed on the phone. b93 (MD, 11 Dec
     * 2026): a sign-out for safety, so the downloaded workers' faces go too.
     */
    @Test
    fun p216ARenewalTheServerEndedSignsOutWithItsReasonAndKeepsTheUnsentWork() {
        for ((code, why) in SignIn.ENDING_CODES) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
            val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
            OutboxStore.of(app).keep(waitingCheckIn()) // false after the first round: the same item waits already
            assertNotNull(code, Safe(app).sealed(OutboxStore.NAME))
            server.requests.clear()
            server.valid.clear()
            server.renewStatus = 401
            server.renewCode = code
            account.reader.call(ping, emptyMap(), callId)
            assertEquals(code, Door.Out(why.sentence), account.door)
            assertEquals(code, listOf(ping, SignIn.TOKEN), server.asked)
            assertNull(code, stored(Account.TOKENS))
            assertNotNull("$code: the unsent work stays", Safe(app).sealed(OutboxStore.NAME))
            assertFalse("$code: the downloaded faces go", faces.exists())
            assertTrue(code, PhoneLock.hasKey(app))
            held.deleteRecursively()
        }
    }

    /**
     * BG-1 K9, B4 (Opus reviews of dec9cbf7, 3a36a0bd): the server ending the sign-in (each ending code: a sign-out for
     * safety) takes the whole second safe, the token and every copy; the unsent work stays in the sealed outbox.
     */
    @Test
    fun bg1K9TheServersEndingTakesTheWholeSecondSafe() {
        for ((code, _) in SignIn.ENDING_CODES) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val chip = PlayedChip()
            SendSafe.chip = chip
            try {
                val account = signedInAndOpen(server)
                until("the start answer is used") { account.door is Door.In }
                seedSecondSafe()
                SendJob.plan(app)
                OutboxStore.of(app).keep(waitingCheckIn())
                server.requests.clear()
                server.valid.clear()
                server.renewStatus = 401
                server.renewCode = code
                account.reader.call(ping, emptyMap(), callId)
                assertTrue(code, account.door is Door.Out)
                assertNull("$code: the token goes", SendBox.token(app))
                assertFalse("$code: B4: every copy goes too (the outbox keeps the unsent work)", SendSafe.has(app, SendSafe.ITEMS))
                assertNotNull("$code: the unsent work stays in the sealed outbox", Safe(app).sealed(OutboxStore.NAME))
                assertFalse("$code: the send key goes", chip.made)
                assertTrue("$code: the job goes", app.getSystemService(android.app.job.JobScheduler::class.java).allPendingJobs.isEmpty())
            } finally {
                SendSafe.wipe(app)
            }
        }
    }

    /** BG-1: `account_disabled` takes the whole second safe, the token and the copies. */
    @Test
    fun bg1AccountDisabledTakesTheSecondSafe() = Pretend().use { server ->
        SendSafe.chip = PlayedChip()
        try {
            switchedOff(server) { account ->
                seedSecondSafe()
                server.valid.clear()
                server.tokenCode = "account_disabled"
                account.reader.call(ping, emptyMap(), callId)
                assertFalse("the second safe is empty", SendSafe.has(app, SendSafe.TOKEN) || SendSafe.has(app, SendSafe.ITEMS))
            }
        } finally {
            SendSafe.wipe(app)
        }
    }

    private fun seedSecondSafe() {
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, com.example.erp.core.SendToken("S".repeat(43), "a@example.com", System.currentTimeMillis())))
        val id = "req-bg1-0000000001"
        assertTrue(SendBox.keep(app, com.example.erp.core.Pending(id, com.example.erp.core.Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"$id\",\"offline\":true}"), "", "own|SITE-A|2026-12-11", "in", "a@example.com", System.currentTimeMillis())))
    }

    /** b93: `refresh_reused` on the call after a good renewal also takes the faces and keeps the unsent work. */
    @Test
    fun b93AReusedPairAfterARenewalTakesTheFacesAndKeepsTheOutbox() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        com.example.erp.face.TeamMarks.wipe(app)
        try {
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            assertTrue(keepTeamMark())
            server.valid.clear()
            server.acceptsWhatItIssues = false
            server.tokenCode = "refresh_reused"
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertEquals(Door.Out(SignInFailure.REUSED.sentence), account.door)
            assertFalse("the downloaded faces go", faces.exists())
            assertNotNull("the unsent work stays", Safe(app).sealed(OutboxStore.NAME))
            // The withdrawal, never the sign-out's FaceKit.forget: the team's unsent marks survive a safety sign-out.
            assertTrue("the team's unsent marks stay", com.example.erp.face.TeamMarks.anyWaiting(app))
        } finally {
            held.deleteRecursively()
            com.example.erp.face.TeamMarks.wipe(app)
        }
    }

    /** b93: a bare 401 after a good renewal still keeps the faces (only the ending codes take them). */
    @Test
    fun b93ABare401AfterARenewalKeepsTheFaces() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        try {
            server.valid.clear()
            server.acceptsWhatItIssues = false
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
            assertTrue("the faces stay", faces.exists())
        } finally {
            held.deleteRecursively()
        }
    }

    /**
     * P216 (S9): `refresh_raced` (another renewal of the same token won, none stored here) and `client_revoked` (a setting
     * left out on the server, nothing ended): never a sign-out; the pair is kept and the next call renews by itself.
     * `client_revoked` says its own sentence, never "no connection" (b87 review).
     */
    @Test
    fun p216ARacedOrClientRevokedRenewalKeepsTheSignIn() {
        val paused = Reply.Answer(503, SignIn.PAUSED, mapOf("code" to SignIn.CLIENT_REVOKED))
        for ((code, said) in listOf("refresh_raced" to Reply.NoConnection("the renewal got no answer"), SignIn.CLIENT_REVOKED to paused)) Pretend().use { server ->
            val account = signedInAndOpen(server)
            server.valid.clear()
            server.renewStatus = 401
            server.renewCode = code
            assertEquals(code, said, account.reader.call(ping, emptyMap(), callId))
            if (code == SignIn.CLIENT_REVOKED) {
                val result = Saver(Tracer(), account.transport).save(callId, "Check-in", ping, emptyMap())
                assertEquals(Outcome.SERVER_FAILED, result.outcome) // the outbox keeps it and sends it by itself
                assertEquals(SignIn.PAUSED, result.sentence)
            }
            assertEquals(code, "a@example.com", person(account.door))
            assertEquals(code, "access-1", Tokens.parse(stored(Account.TOKENS))?.access)
            server.renewStatus = 200
            server.renewCode = null
            assertEquals(code, 200, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertEquals(code, "access-2", Tokens.parse(stored(Account.TOKENS))?.access)
        }
    }

    /**
     * P216 (S9) `refresh_raced`: while this renewal was on its way another request of the same sign-in renewed and stored
     * the new pair (here a second Account on the same safe); the call goes on with that pair, never signed out.
     */
    @Test
    fun p216ARacedRenewalUsesTheNewerStoredPair() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val other = account(server)
        server.valid.clear()
        server.requests.clear()
        server.beforeRenewal = { assertEquals(200, (other.reader.call(ping, emptyMap(), callId) as Reply.Answer).status) }
        assertEquals(200, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertEquals("a@example.com", person(account.door))
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
        assertEquals("two renewals: the raced one and the other one's", 2, server.asked.count { it == SignIn.TOKEN })
        assertEquals("the raced call went on with the stored pair", "access-2", server.requests.last().bearer)
    }

    /** P216 (S9), b87 review: a 401 with an ending code on the call after a good renewal ends with its own reason. */
    @Test
    fun p216AnEndingCodeAfterAGoodRenewalSaysItsReason() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.valid.clear()
        server.acceptsWhatItIssues = false
        server.tokenCode = "refresh_reused"
        assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertEquals(Door.Out(SignInFailure.REUSED.sentence), account.door)
    }

    /** P216 (S9), b87 review: the same for a file fetched after a good renewal. */
    @Test
    fun p216AnEndingCodeOnAFileAfterAGoodRenewalSaysItsReason() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.valid.clear()
        server.acceptsWhatItIssues = false
        server.tokenCode = "sign_in_expired"
        val part = java.io.File(app.cacheDir, "ending.part").apply { delete() }
        assertEquals(Fetched.Refused(401, "sign_in_expired"), account.fetch(ping, emptyMap(), part, 1, {}))
        assertEquals(Door.Out(SignInFailure.TOO_OLD.sentence), account.door)
    }

    /** b59, Opus S1: a rate limit (429) at the token endpoint is no "no": the sign-in, its pair and its kept copies stay. */
    @Test
    fun aRenewalAnsweredWithARateLimitKeepsTheSignIn() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.valid.clear()
        server.renewStatus = 429 // with `invalid_grant` in its body, as the pretend server sends: still not a clear no
        assertEquals(Reply.NoConnection("the renewal got no answer"), account.reader.call(ping, emptyMap(), callId))
        assertEquals("a@example.com", person(account.door))
        assertEquals("access-1", Tokens.parse(stored(Account.TOKENS))?.access)
        server.renewStatus = 400 // a clear no ends it, as before (S13)
        account.reader.call(ping, emptyMap(), callId)
        assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
    }

    /**
     * b59: a call waiting for a renewal on its way waits only its own time: "no answer", the sign-in kept, and no second
     * renewal beside the first (which goes on and is kept when it answers).
     */
    @Test
    fun aCallWaitingForARenewalOnItsWayWaitsOnlyItsOwnTime() = Pretend().use { server ->
        val account = account(server, renewWaitMs = 200).also { signIn(it, server); open(it) }
        server.requests.clear()
        wall += 3_600_000
        val gate = java.util.concurrent.CountDownLatch(1)
        server.renewGate = gate
        val first = thread { account.transport.call(ping, emptyMap(), callId) }
        until { SignIn.TOKEN in server.asked }
        val started = System.nanoTime()
        val reply = account.reader.call(ping, emptyMap(), callId)
        val took = (System.nanoTime() - started) / 1_000_000
        assertEquals("then sent with the pair it has, which the server still takes", 200, (reply as Reply.Answer).status)
        assertTrue("waited its own time, not the renewal's: $took ms", took < 2_000)
        assertEquals("a@example.com", person(account.door))
        assertEquals("never a second renewal beside it", 1, server.asked.count { it == SignIn.TOKEN })
        gate.countDown()
        first.join(5_000)
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
    }

    /** b59 review SF3: two calls due at once; the first renews (held at the server), the second waits for it. */
    private fun renewalWithAWaiter(account: Account, server: Pretend, replies: MutableList<Reply>): Triple<java.util.concurrent.CountDownLatch, Thread, Thread> {
        server.requests.clear()
        wall += 3_600_000
        val gate = java.util.concurrent.CountDownLatch(1)
        server.renewGate = gate
        val first = thread { account.transport.call(ping, emptyMap(), callId) }
        until { SignIn.TOKEN in server.asked }
        val waiter = thread { replies += account.reader.call(ping, emptyMap(), callId) }
        Thread.sleep(200) // the waiter is waiting for the first call's renewal
        return Triple(gate, first, waiter)
    }

    /**
     * b59 review SF3 (b): the renewal answers after the app locked while a call waits for it: the waiter gets nothing
     * and sends nothing; the new pair waits in memory under the current key and is sealed at the next opening.
     */
    @Test
    fun aRenewalAnsweringWhileLockedGivesTheWaitingCallNothing() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val replies = CopyOnWriteArrayList<Reply>()
        val (gate, first, waiter) = renewalWithAWaiter(account, server, replies)
        Session.lock()
        gate.countDown()
        first.join(5_000)
        waiter.join(5_000)
        server.renewGate = null
        assertEquals("the waiter: nothing for nobody", listOf<Reply>(Reply.Answer(401)), replies)
        assertFalse("never sent with the old or the new pair", server.requests.any { it.path.endsWith(ping) && it.bearer == "access-1" })
        assertEquals(1, server.asked.count { it == SignIn.TOKEN })
        assertTrue("the new pair waits in memory", account.waiting)
        open(account) // the same key
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
        assertFalse(account.waiting)
    }

    /** b59 review SF3 (c): sign-out during a renewal with a call waiting: nothing is sent, kept or handed out. */
    @Test
    fun aSignOutDuringARenewalWithACallWaitingKeepsNothing() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val replies = CopyOnWriteArrayList<Reply>()
        val (gate, first, waiter) = renewalWithAWaiter(account, server, replies)
        account.signOut(null)
        gate.countDown()
        first.join(5_000)
        waiter.join(5_000)
        server.renewGate = null
        assertEquals(listOf<Reply>(Reply.Answer(401)), replies)
        assertFalse("no call went out", ping in server.asked)
        until { server.revoked > 0 }
        assertEquals("the renewed pair was ended on the server", 1, server.revoked)
        assertEquals(nothing, storedRaw())
        assertFalse(account.waiting)
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
    }

    /** b59: the account is switched off while a renewal is on its way: its pair is ended, never kept, and nothing comes back. */
    @Test
    fun anAccountSwitchedOffDuringARenewalKeepsNothingOfIt() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        server.valid.clear() // refused: the write renews
        val gate = java.util.concurrent.CountDownLatch(1)
        server.renewGate = gate
        val call = thread { account.transport.call(ping, emptyMap(), callId) }
        until { SignIn.TOKEN in server.asked }
        server.tokenCode = "account_disabled"
        assertEquals(401, (account.reader.call("custom_hr.api.other", emptyMap(), callId) as Reply.Answer).status)
        assertEquals(Door.Out(SignInFailure.NOT_ALLOWED.sentence), account.door)
        gate.countDown()
        call.join(5_000)
        until { server.revoked > 0 }
        assertEquals("the renewed pair was ended on the server", 1, server.revoked)
        assertEquals(nothing, storedRaw())
        assertFalse(account.waiting)
        assertFalse("the call was never sent again with the renewed pair", server.requests.any { it.path.endsWith(ping) && it.bearer == "access-2" })
    }

    /** Review, 30 Nov: a link for another address leaves the sign-in in progress alone. */
    @Test
    fun aStrayLinkLeavesTheSignInInProgressAlone() = Pretend().use { server ->
        val account = account(server)
        val address = account.begin()!!
        server.challenge = param(address, "code_challenge")
        account.returned(server.config.returnAddress.replace("erp.example.com", "elsewhere.example.com") + "?code=x&state=y")
        account.returned(server.config.returnAddress.removeSuffix("/signed-in") + "/other?code=x&state=y")
        assertEquals(Door.Out(started = true), account.door)
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))
        open(account)
        assertEquals("a@example.com", person(account.door))
    }

    /** Owner's review, 30 Nov, point 1: a call started for one person is never sent again under the next one's sign-in. */
    @Test
    fun aCallOfOnePersonIsNeverResentUnderTheNextPersonsSignIn() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        val gate = java.util.concurrent.CountDownLatch(1)
        server.pingGate = gate
        var reply: Reply? = null
        val call = thread { reply = account.transport.call(ping, mapOf("photo" to "A's selfie"), callId) }
        val until = System.currentTimeMillis() + 5_000
        while (ping !in server.asked && System.currentTimeMillis() < until) Thread.sleep(10)
        // While A's call is on its way, A signs out and B signs in: the server now accepts only B's token.
        account.signOut(null)
        server.user = "b@example.com"
        signIn(account, server)
        assertEquals("b@example.com", person(account.door))
        server.pingGate = null
        gate.countDown() // A's call is answered 401
        call.join(5_000)
        assertFalse("A's call was not resent with B's token", server.requests.any { it.path.endsWith(ping) && it.bearer == "access-2" })
        assertEquals(1, server.requests.count { it.path.endsWith(ping) })
        assertEquals("A's call answers as A's: refused, not \"no connection\" to try again", Reply.Answer(401), (reply as Reply.Answer).let { Reply.Answer(it.status) })
    }

    /** Owner's review, 30 Nov, point 2: the next person's pair is never sealed beside the previous person's data. */
    @Test
    fun theNextPersonsWaitingPairIsNeverSealedBesideThePreviousPersonsData() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        serverEndsIt(server, account) // A's sign-in ended; A's user ID and key stay
        server.user = "b@example.com"
        server.bootstrapStatus = 500 // B signs in, and nobody says who B is yet (S26)
        signIn(account, server)
        assertEquals("a@example.com", account.user)
        Session.lock()
        open(account) // the app locks and opens again
        assertNull("B's pair is not in A's safe", stored(Account.TOKENS))
        // Once the server names B, A's data goes first, as for any different person (S24).
        server.bootstrapStatus = 200
        account.retry()
        assertEquals("b@example.com", person(account.door))
        assertEquals("b@example.com", account.user)
        assertFalse("A's key is gone", PhoneLock.hasKey(app))
    }

    /** Owner's review, 30 Nov, point 4: a renewal that answers after the app locked hands no token out while locked. */
    @Test
    fun aRenewalThatAnswersAfterTheAppLockedHandsNoTokenOut() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear() // the sign-in's own exchange is not the renewal
        wall += 3_600_000 // the token is due: the next call renews it first
        val gate = java.util.concurrent.CountDownLatch(1)
        server.renewGate = gate
        val call = thread { account.transport.call(ping, emptyMap(), callId) }
        val until = System.currentTimeMillis() + 5_000
        while (SignIn.TOKEN !in server.asked && System.currentTimeMillis() < until) Thread.sleep(10)
        Session.lock()
        gate.countDown()
        call.join(5_000)
        server.renewGate = null
        val before = server.requests.size
        assertEquals("locked: nothing is sent", Reply.Answer(401), account.transport.call(ping, emptyMap(), callId))
        assertEquals(before, server.requests.size)
        // Opened again: the renewed pair, kept in memory, goes into the safe.
        open(account)
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
        assertFalse(account.waiting)
    }

    /** Second review, 1 Dec: a pair renewed while locked is never sealed under a key made after that key was lost. */
    @Test
    fun aPairRenewedUnderALostKeyIsNeverSealedUnderTheNextKey() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        wall += 3_600_000
        val gate = java.util.concurrent.CountDownLatch(1)
        server.renewGate = gate
        val call = thread { account.transport.call(ping, emptyMap(), callId) }
        val until = System.currentTimeMillis() + 5_000
        while (SignIn.TOKEN !in server.asked && System.currentTimeMillis() < until) Thread.sleep(10)
        Session.lock()
        gate.countDown()
        call.join(5_000)
        server.renewGate = null
        assertTrue("the renewed pair waits in memory", account.waiting)
        // Someone adds a fingerprint: the key is erased, and a new one is made with another finger.
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit() // as the phone's key store does
        Safe.wipe(app)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "another-locked-data-key").commit()
        Session.open(ByteArray(32) { 9 })
        account.opened()
        assertNull("the old pair is not in the new safe", stored(Account.TOKENS))
        assertFalse(account.waiting)
        assertEquals(Reply.Answer(401), account.transport.call(ping, emptyMap(), callId))
    }

    @Test
    fun s16SignOutWipesEverythingAndTellsTheServer() = Pretend().use { server ->
        val tracer = Tracer()
        val account = signedInAndOpen(server, tracer)
        Safe(app).put("test-note", "a note")
        app.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().putStringSet("deciding", setOf("mark-1")).commit()
        app.getSharedPreferences("display", Context.MODE_PRIVATE).edit().putBoolean("outdoor-forced", true).commit()
        SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.REMIND_HOURS, 9)!!
        val leave = StandInDraft.requestId
        val task = StandInTaskDraft.requestId
        val own = ServerOwnDraft.id("check-in")
        val team = ServerTeamDraft.id("EMP-W1")
        // An Inbox decision whose answer was lost: its request ID waits for the retry.
        val decision = InboxIds.of("FAE-1 approve")
        // A new task and a task action of the real Tasks whose answers were lost.
        val serverTask = ServerTaskDraft.requestId
        val taskAction = TaskIds.of("TASK-1|3|start")
        assertTrue(tracer.all().isNotEmpty())
        server.requests.clear()

        val tellServer = account.signOut("delivery-address-1")
        // Wiped before the server is even asked.
        assertEquals(emptyList<String>(), server.asked)
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
        assertEquals("the safe: tokens, start answer, test note", nothing, storedRaw())
        assertFalse("the key", PhoneLock.hasKey(app))
        assertEquals("the locked data key and the count of misses", nothing, plain("lock"))
        assertFalse("the open app", Session.isOpen)
        assertEquals("who was signed in and the kept lock numbers", nothing, plain(Account.FILE))
        assertNull(account.user)
        assertNull(account.keptLock)
        assertEquals("what the alerts remembered", nothing, plain("alerts"))
        assertEquals("the Data trace list", emptyList<Any>(), tracer.all())
        assertNotEquals("the unsent leave form", leave, StandInDraft.requestId)
        assertNotEquals("the unsent new task", task, StandInTaskDraft.requestId)
        assertNotEquals("the unsent own attendance", own, ServerOwnDraft.id("check-in"))
        assertNotEquals("the unsent team attendance", team, ServerTeamDraft.id("EMP-W1"))
        assertNotEquals("the next Inbox decision is a new request", decision, InboxIds.of("FAE-1 approve"))
        assertNotEquals("the unsent new task of the real Tasks", serverTask, ServerTaskDraft.requestId)
        assertNotEquals("the next task action is a new request", taskAction, TaskIds.of("TASK-1|3|start"))
        assertEquals("the settings in use", AppSettings.DEFAULTS.remindHours, SettingsInUse.now.remindHours)
        assertFalse(account.waiting)
        assertEquals("the phone's own Outdoor switch stays", mapOf("outdoor-forced" to true), plain("display"))
        assertEquals(Welcome.NeedsSignIn(Account.SIGNED_OUT), screen(KeyState.NONE, false, account))

        tellServer()
        assertEquals(listOf(SignIn.FORGET_PHONE, SignIn.REVOKE), server.asked)
        assertEquals("access-1", server.requests[0].bearer)
        assertEquals("""{"token":"delivery-address-1","request_id":"${requestId(server.requests[0])}"}""", server.requests[0].body)
        assertEquals("the gateway lets the revoke through only with the token as a header", "access-1", server.requests[1].bearer)
        assertEquals(mapOf("token" to "access-1", "client_id" to "client-1"), server.requests[1].form)
        assertEquals(1, server.revoked)
        assertEquals("told: the sentence stays", Door.Out(Account.SIGNED_OUT), account.door)
        // Nothing can be called any more.
        assertEquals(Reply.Answer(401), account.transport.call(ping, emptyMap(), callId))
        assertEquals(2, server.asked.size)
    }

    /** The header that carries a call's request ID. */
    private fun requestId(request: Request) = request.head.lineSequence().firstOrNull { it.startsWith("X-Request-ID:", ignoreCase = true) }?.substringAfter(":")?.trim()

    @Test
    fun alertsThisPhoneIsRegisteredForThePersonOnceAndRemovedAtSignOut() = Pretend().use { server ->
        val tracer = Tracer()
        val account = account(server, tracer = tracer)
        // Google gives the address before anyone is signed in: nothing is sent for nobody.
        account.alertsAt("delivery-address-1")
        assertEquals(emptyList<String>(), server.asked)
        signIn(account, server)
        assertEquals("told right after the start answer", listOf(SignIn.TOKEN, SignIn.BOOTSTRAP, SignIn.REGISTER_PHONE), server.asked)
        val register = server.requests[2]
        assertEquals("through the signed connection", "access-1", register.bearer)
        assertEquals(
            "P157: its request ID as the argument, the same as the header",
            mapOf("token" to "delivery-address-1", "platform" to "android", "request_id" to requestId(register)),
            org.json.JSONObject(register.body).let { json -> json.keys().asSequence().associateWith { json.getString(it) } },
        )
        assertTrue("with its own request ID", requestId(register).orEmpty().length >= 16)
        assertFalse("the address is never part of an address", server.requests.any { "delivery" in it.path })
        val saved = tracer.all().single { it.action == "Alerts on this phone" }
        assertTrue("through the Saver, accepted", saved.marks.all { it.ok })
        assertFalse("the trace names the fields, never the address", saved.report(withValues = true).contains("delivery-address"))

        // Every opening asks for the start again; the phone is told once per sign-in and address.
        assertTrue(open(account))
        account.start()
        assertEquals(1, server.asked.count { it == SignIn.REGISTER_PHONE })
        // Google replaces the address (onNewToken): the server is told at once.
        account.alertsAt("delivery-address-2")
        assertEquals(2, server.asked.count { it == SignIn.REGISTER_PHONE })
        assertEquals("delivery-address-2", org.json.JSONObject(server.requests.last().body).getString("token"))
        // Replaced while the app is locked: nothing leaves now; the next start answer tells it.
        Session.lock()
        account.alertsAt("delivery-address-3")
        assertEquals(2, server.asked.count { it == SignIn.REGISTER_PHONE })
        assertTrue(open(account))
        account.start()
        assertEquals(3, server.asked.count { it == SignIn.REGISTER_PHONE })
        assertNotEquals("each its own request ID", requestId(server.requests[2]), requestId(server.requests.last()))

        // Sign-out: wiped first, then the address is removed while the token still works, then the token ends.
        server.requests.clear()
        val tellServer = account.signOut()
        assertEquals(emptyList<String>(), server.asked)
        tellServer()
        assertEquals(listOf(SignIn.FORGET_PHONE, SignIn.REVOKE), server.asked)
        assertEquals("""{"token":"delivery-address-3","request_id":"${requestId(server.requests[0])}"}""", server.requests[0].body)
        assertEquals("access-1", server.requests[0].bearer)
        assertTrue(requestId(server.requests[0]).orEmpty().length >= 16)
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
    }

    @Test
    fun alertsARefusedRegistrationIsTriedAgainAtTheNextStart() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.valid.clear() // the server takes no token for a moment, and renews none
        server.renewStatus = 503
        account.alertsAt("delivery-address-1")
        assertEquals("asked, refused, not taken", 1, server.asked.count { it == SignIn.REGISTER_PHONE })
        server.renewStatus = 200
        server.valid += "access-1"
        account.start()
        assertEquals(2, server.asked.count { it == SignIn.REGISTER_PHONE })
        account.start()
        assertEquals("accepted once: not again", 2, server.asked.count { it == SignIn.REGISTER_PHONE })
    }

    /**
     * b57 call budget (CallBudgetTest has the screens'): an unlock of a signed-in app asks the start answer once and
     * nothing else; a new process (a cold open) tells the alert address once more, since only the process remembers it
     * was told. A change that adds a call here fails with the calls it made.
     */
    @Test
    fun cb0_anUnlockAsksTheStartOnceAndAColdOpenTellsTheAlertsOnce() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        account.alertsAt("delivery-address-1")
        until("the start answer is used") { account.door is Door.In }
        server.requests.clear()
        // The next unlock in the same process, as MainActivity does it: opened(), then start().
        Session.lock()
        assertTrue(open(account))
        account.start()
        assertEquals("Call budget for an unlock changed", listOf(SignIn.BOOTSTRAP), server.asked)
        // A new process (the app was closed): the same, and the alert address once (Google hands it again).
        server.requests.clear()
        Session.lock()
        val cold = account(server)
        assertTrue(open(cold))
        cold.alertsAt("delivery-address-1")
        cold.start()
        assertEquals("Call budget for a cold open changed", mapOf(SignIn.BOOTSTRAP to 1, SignIn.REGISTER_PHONE to 1), server.asked.groupingBy { it }.eachCount())
    }

    private fun registrations(server: Pretend) = server.asked.count { it == SignIn.REGISTER_PHONE }

    /** Second review of b87ff11: "This phone gets your alerts." only for the address this run has. */
    @Test
    fun alertsRegisteredIsForThisRunsAddressOnly() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        assertFalse("Google gave no address yet", account.alertsRegistered)
        account.alertsAt("delivery-address-1")
        assertTrue(account.alertsRegistered)
        // Google replaced the address and the server could not be told: not registered for this one.
        server.valid.clear()
        server.renewStatus = 503
        account.alertsAt("delivery-address-2")
        assertFalse(account.alertsRegistered)
        server.renewStatus = 200
        server.valid += "access-1"
        account.alertsAt("delivery-address-2")
        assertTrue(account.alertsRegistered)
    }

    @Test
    fun alertsRegisteredInALaterRunOnlyWhenTheAddressIsTheOneRegistered() = Pretend().use { server ->
        signedInAndOpen(server).alertsAt("delivery-address-1")
        // The app was closed and opened again, and the server cannot be reached now.
        val later = account(server)
        assertTrue(open(later))
        server.valid.clear()
        server.renewStatus = 503
        assertFalse("this run has no address yet", later.alertsRegistered)
        later.alertsAt("delivery-address-1")
        assertTrue("the same address was registered in the earlier run", later.alertsRegistered)
        val other = account(server)
        assertTrue(open(other))
        other.alertsAt("delivery-address-9")
        assertFalse("a different address was never registered", other.alertsRegistered)
        // What is kept is a fingerprint, never the address.
        assertFalse(plain(Account.FILE).values.any { it.toString().contains("delivery-address") })
    }

    @Test
    fun alertsRegisteredIsFalseOnceSignedOut() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        account.alertsAt("delivery-address-1")
        assertTrue(account.alertsRegistered)
        account.signOut()()
        assertFalse(account.alertsRegistered)
        assertFalse(plain(Account.FILE).containsKey("alerts-registered-for"))
    }

    /** `bootstrap` as api.py answers it at 39177a27 (P159: `hr` and `hr_head` yes/no fields, no `roles`), with the given [sites]. */
    private fun serverBoot(user: String, hr: Boolean, sites: String, checkIn: String = "[]") = """{"user": "$user", "full_name": "Person A", "manager": false, "hr": $hr, "hr_head": $hr,
        "sites": $sites, "check_in_sites": $checkIn, "server_now": "2026-12-01 09:00:00", "server_now_utc": "2026-12-01T03:30:00+00:00", "employee": "EMP-1", "version": "0.2.0+39177a27aaaa",
        "contract": "f146733e58b8", "minimum_app_version": "0.0.0"}"""

    private val supervisorSite = """[{"name": "SITE-1", "label": "Site A", "supervisor": true, "approver": false, "verifier": false, "face_on": true, "shifts": [], "supervisors": [], "assets": [],
        "hr_exec": false, "may_register": false, "may_request_team": false, "may_approve_team": false, "departments": ["Civil"]}]"""
    /** P159: the HR Head's sites: every enabled site, with no team role and `may_register`. */
    private val hrHeadSite = """[{"name": "SITE-1", "label": "Site A", "supervisor": false, "approver": false, "verifier": false, "managed": false, "face_on": true, "shifts": [], "supervisors": [], "assets": [],
        "hr_exec": false, "may_register": true, "may_request_team": true, "may_approve_team": true, "departments": []}]"""
    private val pmSite = """[{"name": "SITE-1", "label": "Site A", "supervisor": false, "approver": true, "verifier": false, "face_on": true, "shifts": [], "supervisors": [], "assets": []}]"""
    private val ownSite = """[{"name": "SITE-1", "label": "Site A", "latitude": 17.0, "longitude": 78.0, "radius_m": 100, "maximum_accuracy_m": 50, "shift_now": null,
        "self_photo_required": true, "own_face_required": false, "shifts": []}]"""

    /** Signs in against [boot] with a worker's face file on the phone; true when the face folder is still there. */
    private fun faceFolderAfter(boot: String, readable: Boolean = true): Pair<Account, Boolean> = Pretend().use { server ->
        server.boot = boot
        val folder = com.example.erp.face.Store.folder(app)
        folder.mkdirs()
        java.io.File(folder, "people.json").writeText("x")
        val account = signedInAndOpen(server)
        until("the start answer is asked") { SignIn.BOOTSTRAP in server.asked }
        // An answer that says who: until it is used. One that does not was used at once (sign-in and opening run the
        // start answer on this thread): the door waits (Busy) for a start answer that names the person.
        if (readable) until("the start answer is used") { account.door is Door.In } else assertTrue("nobody known: the door waits", account.door is Door.Busy)
        account to folder.exists()
    }

    /** Contract round 6 (Access G1 to G5): `granted` from the server's own answers, in memory; read again on an alert. */
    @Test
    fun g5_whatTheAdminGaveIsKeptInMemoryFromTheServersAnswersOnly() = Pretend().use { server ->
        fun boot(granted: String?) = serverBoot("sup@example.com", hr = false, sites = supervisorSite).dropLast(1) + (granted?.let { ", \"granted\": $it}" } ?: "}")
        val receiver = """[{"module": "number_receiver", "state": "testing"}]"""
        server.boot = boot(receiver)
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In && account.granted.isNotEmpty() }
        assertEquals(listOf(com.example.erp.core.Grant.NumberReceiver("testing")), account.granted)
        // An alert: read again. Gone from the list, gone from the app; a damaged list grants nothing.
        server.boot = boot(null)
        account.regrant()
        assertEquals(emptyList<com.example.erp.core.Grant>(), account.granted)
        server.boot = boot(receiver)
        account.regrant()
        assertEquals(1, account.granted.size)
        server.boot = boot(""""oops"""")
        account.regrant()
        assertEquals(emptyList<com.example.erp.core.Grant>(), account.granted)
        // Locked: nothing is asked and nothing changes.
        server.boot = boot(receiver)
        Session.lock()
        val asked = server.asked.count { it == SignIn.BOOTSTRAP }
        account.regrant()
        assertEquals(asked, server.asked.count { it == SignIn.BOOTSTRAP })
        assertEquals(emptyList<com.example.erp.core.Grant>(), account.granted)
        // The answer kept on the phone grants nothing: only the server's next answer does.
        val later = account(server)
        assertTrue(open(later))
        assertEquals(emptyList<com.example.erp.core.Grant>(), later.granted)
        account.regrant()
        assertEquals(1, account.granted.size)
        // Sign-out: none.
        account.signOut()()
        assertEquals(emptyList<com.example.erp.core.Grant>(), account.granted)
    }

    /** Review of 29b6238e: one reading on an alert at a time; alerts while it runs ask for none, and none of chat or removals. */
    @Test
    fun g5_oneReadingOnAnAlertAtATime() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val held = java.util.concurrent.CountDownLatch(1)
        server.gate = SignIn.BOOTSTRAP to held
        val before = server.asked.count { it == SignIn.BOOTSTRAP }
        account.regrantSoon()
        until("the first reading is at the server") { server.asked.count { it == SignIn.BOOTSTRAP } == before + 1 }
        account.regrant()
        account.regrantSoon()
        held.countDown()
        Thread.sleep(300)
        assertEquals(before + 1, server.asked.count { it == SignIn.BOOTSTRAP })
        server.gate = null
        assertEquals(setOf("approval", "verify", "approve_on_phone", "returned", "given", "overdue"), AlertCenter.REGRANT_KINDS)
    }

    @Test
    fun r5_r15_theRealStartPath_hrAndMyAttendance_asTheServerSendsThem() {
        val (account, kept) = faceFolderAfter(serverBoot("hr@example.com", hr = true, sites = hrHeadSite, checkIn = ownSite))
        val facts = (account.door as Door.In).facts!!
        assertTrue(facts.hr)
        assertTrue("P159: the HR Head", facts.hrHead)
        assertTrue("P159: registers where the server says so", facts.registers)
        val screens = com.example.erp.core.Access.screens(facts, faceFiles = true, modules = AppSettings.DEFAULTS.modules.toSet())
        assertTrue(com.example.erp.core.Screen.FACES in screens)
        assertTrue(com.example.erp.core.Screen.MY_ATTENDANCE in screens)
        assertTrue("HR keeps the workers' faces", kept)
    }

    @Test
    fun r15_theRealStartPath_aPmAnywhere_hasTheFacesWiped() {
        val (account, kept) = faceFolderAfter(serverBoot("pm@example.com", hr = false, sites = pmSite))
        assertEquals(Door.In::class, account.door::class)
        assertFalse("a PM keeps no workers' faces", kept)
    }

    @Test
    fun r15_theRealStartPath_aSupervisor_keepsTheFaces() {
        assertTrue("a supervisor keeps them", faceFolderAfter(serverBoot("sup@example.com", hr = false, sites = supervisorSite)).second)
    }

    @Test
    fun r15_theRealStartPath_anUnreadableAnswer_keepsTheFaces() {
        // Nobody known: nothing is wiped on a guess.
        val (account, kept) = faceFolderAfter("""{"full_name": "Nobody", "sites": []}""", readable = false)
        assertFalse(account.door is Door.In)
        assertTrue("an unreadable answer wipes nothing", kept)
    }

    /** `bootstrap` as api.py and app_start.py answer it at #218 1dd261c8 (contract 64089e43b406): P141-P143 and M3. */
    private fun bootAt1dd261c8(mailbox: Boolean) = """{"user": "sup@example.com", "full_name": "User A", "manager": false, "hr": false, "hr_head": false,
        "sites": $supervisorSite, "check_in_sites": $ownSite, "server_now": "2026-12-01 09:00:00", "server_now_utc": "2026-12-01T03:30:00+00:00",
        "time_zone": "Asia/Kolkata", "data_epoch": 0, "employee": "EMP-1", "version": "0.2.0+1dd261c8aaaa", "contract": "64089e43b406", "minimum_app_version": "0.0.0",
        "settings": {"modules": ["cockpit", "tasks", "inbox", "chat", "mail", "hr"], "lock_away_minutes": 3, "lock_misses": 5, "offline_lock_hours": 12,
            "remind_hours": 4, "language": "en", "attendance_unapproved_shown_as": "waiting", "own_request_fingerprint": "no", "leave_apply": "no",
            "payslips": "yes", "tasks_small_step_fingerprint": "no", "tasks_count": ["overdue", "today", "to_confirm"], "chat_one_to_one": "yes",
            "chat_announcement_posters": ["HR User"], "chat_pin_announcements": "yes", "chat_pinned_rooms": [], "chat_own_site_first": "yes",
            "chat_archive_hours": 72, "chat_keep_days": 7, "chat_make_task": "managers", "mail_save_attachments": "no", "auto_check_out_hours": 12,
            "location_max_age_minutes": 5, "photo_max_side_px": 1280, "key_unused_days": 7, "trace_visible_to": "admin", "date_format": "d MMM yyyy",
            "time_format": "24h", "match_line": 0.45, "picks_before_block": 5, "days_without_sync_stop": 2, "failed_checks_mark_by_hand": 5,
            "hand_marks_before_reregistration": 3, "hand_mark_review_percent": 10},
        "settings_version": 3, "employee_name": "Worker A", "roles": ["Employee", "Field Supervisor"], "role_word": "Supervisor", "role_words": ["Supervisor"],
        "app_download_url": "$DOWNLOAD", "has_mailbox": $mailbox,
        "mailboxes": ${if (mailbox) MAILBOXES else "[]"}, "office_mailbox": ${if (mailbox) OFFICE else "null"},
        "latest_app_version": "0.2.0"}"""

    /** S31, S32: the real start path (the connection, the safe's kept copy, the rules) with a server-shaped answer. */
    @Test
    fun s31TheStartAnswerAt1dd261c8IsReadThroughTheRealStartPath() = Pretend().use { server ->
        server.boot = bootAt1dd261c8(mailbox = true)
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val door = account.door as Door.In
        val person = door.person
        assertEquals("Worker A (Supervisor)", person.label)
        assertEquals(listOf("Supervisor"), person.roleWords)
        assertEquals(listOf("office@example.com", "site-a@example.com"), person.mailboxes)
        assertEquals("office@example.com", person.officeMailbox)
        assertEquals(3, person.settingsVersion)
        assertFalse("a known contract", door.newerServer)
        // The settings as the server sends them: yes/no as words, numbers, lists; its own keys are no problem.
        assertEquals(emptyList<String>(), door.problems)
        assertFalse(SettingsInUse.now.leaveApply)
        assertTrue(SettingsInUse.now.chatOneToOne)
        assertEquals(4, SettingsInUse.now.remindHours)
        assertTrue("Mail with a mailbox (R9)", com.example.erp.core.Screen.MAIL in com.example.erp.core.Access.screens(door.facts, faceFiles = false, modules = SettingsInUse.now.modules.toSet()))
        assertEquals(
            "A newer version of the app is ready (0.2.0). Download it in the phone's browser from $DOWNLOAD",
            SignIn.updateNotice("0.1.0", person, "https" + "://erp.example.com"),
        )
        // `bootstrap` is read with GET (API.md), and every call names the app's version (P158).
        val boot = server.requests.first { it.path.endsWith(SignIn.BOOTSTRAP) }
        assertEquals("a GET has no body", "", boot.body)
        assertTrue(boot.head, boot.head.contains("X-App-Version: 0.1.0"))
        assertTrue(server.requests.all { it.head.contains("X-App-Version: 0.1.0") })
        // The copy kept in the safe reads back the same (the lists were text on the way: the LISTS lesson).
        Session.lock()
        val again = account(server)
        assertTrue(open(again))
        assertEquals(person, (again.door as Door.In).person)
    }

    @Test
    fun s31WithoutAMailboxThereIsNoMail() = Pretend().use { server ->
        server.boot = bootAt1dd261c8(mailbox = false)
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val door = account.door as Door.In
        assertEquals(emptyList<String>(), door.person.mailboxes)
        assertNull(door.person.officeMailbox)
        assertFalse(com.example.erp.core.Screen.MAIL in com.example.erp.core.Access.screens(door.facts, faceFiles = false, modules = SettingsInUse.now.modules.toSet()))
    }

    private fun crashes(server: Pretend) = server.requests.filter { it.path.endsWith(CrashReport.METHOD) }

    /** P150, C1-C4, C6, C10: a report kept from an earlier run goes once, after the start answer, with nothing personal. */
    @Test
    fun crashAReportFromAnEarlierRunGoesOnceForTheSignedInPersonOnly() = Pretend().use { server ->
        Crashes.keep(app, IllegalStateException("Worker A at Site A, +91 98765 43210").apply { stackTrace = arrayOf(StackTraceElement("com.example.erp.app.TeamScreen", "saveMark", "TeamScreen.kt", 212)) })
        val account = account(server)
        account.alertsAt("delivery-address-1")
        assertEquals("nobody signed in: nothing is sent", emptyList<String>(), server.asked)
        signIn(account, server)
        until("the report is sent") { crashes(server).isNotEmpty() }
        val sent = crashes(server).single()
        assertEquals("through the signed connection", "access-1", sent.bearer)
        val report = org.json.JSONObject(org.json.JSONObject(sent.body).getString("report"))
        assertTrue(report.keys().asSequence().toSet().containsAll(setOf("report_id", "kind", "app_version", "app_build", "android_sdk", "occurred_at", "stack")))
        assertTrue("only the server's fields", setOf("report_id", "kind", "app_version", "app_build", "android_sdk", "device", "occurred_at", "screen", "stack").containsAll(report.keys().asSequence().toSet()))
        assertEquals("its report ID is the request's", report.getString("report_id"), requestId(sent))
        assertEquals("crash", report.getString("kind"))
        assertEquals(BuildConfig.VERSION_NAME, report.getString("app_version"))
        assertEquals(BuildConfig.VERSION_CODE, report.getInt("app_build"))
        assertEquals(android.os.Build.VERSION.SDK_INT, report.getInt("android_sdk"))
        assertEquals("java.lang.IllegalStateException\n\tat com.example.erp.app.TeamScreen.saveMark(TeamScreen.kt:212)", report.getString("stack"))
        for (personal in listOf("Worker A", "Site A", "98765", "a@example.com")) assertFalse(personal, sent.body.contains(personal))
        assertNull("sent: gone from the phone", Crashes.kept(app))
        assertTrue(open(account))
        account.start()
        assertEquals("once", 1, crashes(server).size)
    }

    /** Second review of 04187cb: writing the report can never stop the phone's own handler, which ends the app. */
    @Test
    fun crashThePhonesOwnHandlerRunsEvenWhenWritingTheReportFails() {
        Crashes.armAgain()
        var handedOn = 0
        Crashes.handler({ _, _ -> handedOn++ }) { error("no space left") }.uncaughtException(Thread.currentThread(), RuntimeException("x"))
        assertEquals(1, handedOn)
        // A second crash while the app ends writes nothing more, and still reaches the phone's handler.
        var written = 0
        Crashes.handler({ _, _ -> handedOn++ }) { written++ }.uncaughtException(Thread.currentThread(), RuntimeException("y"))
        assertEquals(0, written)
        assertEquals(2, handedOn)
        Crashes.armAgain()
    }

    /** The report lives in the no-backup folder, and goes with everything else at sign-out. */
    @Test
    fun crashTheReportIsInTheNoBackupFolderAndGoesAtSignOut() = Pretend().use { server ->
        Crashes.keep(app, RuntimeException("x"))
        assertTrue(java.io.File(app.noBackupFilesDir, "crash-report.txt").isFile)
        server.crashStatus = 503
        val account = signedInAndOpen(server)
        until("the report is tried") { crashes(server).isNotEmpty() }
        assertTrue("no answer: kept", Crashes.kept(app) != null)
        account.signOut()
        assertNull("sign-out: gone", Crashes.kept(app))
        assertFalse(java.io.File(app.noBackupFilesDir, "crash-report.txt").exists())
    }

    /** C7, C8, C9: kept while it may still go, the same report under the same ID; gone once refused for good. */
    @Test
    fun crashAReportThatCouldNotGoIsKeptAndOneRefusedForGoodGoes() = Pretend().use { server ->
        Crashes.keep(app, RuntimeException("first"))
        Crashes.keep(app, IllegalStateException("second"))
        val kept = Crashes.kept(app)!!
        assertTrue("one report kept, the newest", kept.second.contains("java.lang.IllegalStateException"))
        server.crashStatus = 503
        val account = signedInAndOpen(server)
        until("the report is tried") { crashes(server).isNotEmpty() }
        assertEquals("no answer: kept", kept, Crashes.kept(app))
        server.crashStatus = 417
        server.crashCode = "crash_rate_limited"
        account.start()
        assertEquals("rate limited: kept", kept, Crashes.kept(app))
        server.crashCode = "crash_invalid"
        account.start()
        assertNull("refused for good: gone", Crashes.kept(app))
        assertEquals(3, crashes(server).size)
        assertEquals("every try the same request", listOf(kept.first), crashes(server).map { requestId(it) }.distinct())
        account.start()
        assertEquals("nothing more", 3, crashes(server).size)
    }

    private fun until(what: String, check: () -> Boolean) {
        val end = System.currentTimeMillis() + 5_000
        while (!check()) {
            assertTrue("waited for: $what", System.currentTimeMillis() < end)
            Thread.sleep(10)
        }
    }

    @Test
    fun alertsAfterSignOutTheNextSignInRegistersAgainForTheSameAndForAnotherPerson() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        account.alertsAt("delivery-address-1")
        assertEquals(1, registrations(server))
        account.signOut()()
        assertEquals(emptyMap<String, String>(), server.phones)
        signIn(account, server) // the same person again: the same address, which Google keeps, goes again
        assertEquals(2, registrations(server))
        assertEquals(mapOf("a@example.com" to "delivery-address-1"), server.phones)
        account.signOut()()
        server.user = "b@example.com"
        signIn(account, server) // someone else on this phone
        assertEquals(3, registrations(server))
        assertEquals(mapOf("b@example.com" to "delivery-address-1"), server.phones)
        assertEquals("b@example.com", account.user)
        assertEquals("under the new person's token", "access-3", server.requests.last { it.path.endsWith(SignIn.REGISTER_PHONE) }.bearer)
    }

    @Test
    fun alertsARegistrationOnItsWayDuringSignOutReachesTheServerBeforeTheRemovalNeverAfter() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val held = java.util.concurrent.CountDownLatch(1)
        server.gate = SignIn.REGISTER_PHONE to held
        val first = thread { account.alertsAt("delivery-address-1") }
        until("the registration reached the server") { SignIn.REGISTER_PHONE in server.asked }
        // A second one (Google's new address) waits behind it.
        val second = thread { account.alertsAt("delivery-address-2") }
        Thread.sleep(200)
        val tellServer = account.signOut()
        val out = thread { tellServer() }
        Thread.sleep(200)
        assertFalse("the removal waits for the registration on its way", SignIn.FORGET_PHONE in server.asked)
        held.countDown()
        for (t in listOf(first, second, out)) t.join(5_000)
        assertEquals("one registration, then its removal; none after", listOf(SignIn.REGISTER_PHONE, SignIn.FORGET_PHONE), server.asked.filter { it == SignIn.REGISTER_PHONE || it == SignIn.FORGET_PHONE })
        assertEquals("the address the server got is the one removed", "delivery-address-1", org.json.JSONObject(server.requests.first { it.path.endsWith(SignIn.FORGET_PHONE) }.body).getString("token"))
        // Nothing more is sent for the sign-in that ended.
        account.alertsAt("delivery-address-3")
        assertEquals(1, registrations(server))
    }

    @Test
    fun alertsSignOutInALaterRunAsksGoogleForTheAddressAndRemovesIt() = Pretend().use { server ->
        signedInAndOpen(server).alertsAt("delivery-address-1")
        // The app was closed and opened again: this run has not learnt the address yet.
        val later = account(server, askAddress = { "delivery-address-1" })
        assertTrue(open(later))
        server.requests.clear()
        later.signOut()()
        assertEquals(listOf(SignIn.FORGET_PHONE, SignIn.REVOKE), server.asked)
        assertEquals("""{"token":"delivery-address-1","request_id":"${requestId(server.requests[0])}"}""", server.requests[0].body)
        assertEquals(Door.Out(Account.SIGNED_OUT), later.door)
    }

    @Test
    fun alertsSignOutWithTheAddressUnknownStillEndsTheSignInAndSaysOnlyThatItWorked() = Pretend().use { server ->
        signedInAndOpen(server).alertsAt("delivery-address-1")
        val later = account(server, askAddress = { null }) // Google gave nothing in time
        assertTrue(open(later))
        server.requests.clear()
        later.signOut()()
        assertEquals("the sign-in still ends", listOf(SignIn.REVOKE), server.asked)
        // Nothing about the server is shown (MD, 1 Dec).
        assertEquals(Door.Out(Account.SIGNED_OUT), later.door)
    }

    @Test
    fun signOutWipesFirstThenRemovesTheAlertAddressThenEndsTheToken() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        account.alertsAt("delivery-address-1")
        server.requests.clear()
        val tellServer = account.signOut()
        assertEquals("wiped before anything is sent", emptyList<String>(), server.asked)
        assertFalse(PhoneLock.hasKey(app))
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
        tellServer()
        assertEquals(listOf(SignIn.FORGET_PHONE, SignIn.REVOKE), server.asked)
        assertEquals(emptyMap<String, String>(), server.phones)
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
    }

    @Test
    fun aNewSignInWhileTheRemovalIsOnItsWayRegistersTheCurrentAddressAndNothingIsLost() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        account.alertsAt("delivery-address-1")
        assertEquals(mapOf("a@example.com" to "delivery-address-1"), server.phones)
        val held = java.util.concurrent.CountDownLatch(1)
        server.gate = SignIn.FORGET_PHONE to held
        val tellServer = account.signOut()
        val out = thread { tellServer() }
        until("the removal reached the server") { SignIn.FORGET_PHONE in server.asked }
        // Meanwhile someone else signs in on this phone, and Google gives a new address.
        server.user = "b@example.com"
        val signing = thread {
            signIn(account, server)
            account.alertsAt("delivery-address-2")
        }
        Thread.sleep(300)
        assertEquals("nothing registers while the removal is on its way", 1, registrations(server))
        held.countDown()
        out.join(5_000)
        signing.join(5_000)
        assertEquals("b@example.com", account.user)
        val after = server.asked.dropWhile { it != SignIn.FORGET_PHONE }
        assertEquals("the new sign-in registers after the removal", 2, after.count { it == SignIn.REGISTER_PHONE })
        assertTrue(server.requests.filter { it.path.endsWith(SignIn.REGISTER_PHONE) }.drop(1).all { it.bearer == "access-2" })
        assertEquals("the current address, for the person signed in now: nothing lost", mapOf("b@example.com" to "delivery-address-2"), server.phones)
        assertEquals(Door.In::class, account.door::class)
    }

    @Test
    fun s17SignOutWithoutAConnectionWipesTheSameAndSaysTheSameSentence() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.close()
        val tellServer = account.signOut(null)
        assertEquals(nothing, storedRaw())
        assertFalse(PhoneLock.hasKey(app))
        assertFalse(Session.isOpen)
        assertNull(account.user)
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
        tellServer()
        assertEquals("nothing about the server is shown", Door.Out(Account.SIGNED_OUT), account.door)
        // A phone that was never signed in has nothing to tell and nothing more to say.
        val nobody = account(server)
        nobody.signOut(null)()
        assertEquals(Door.Out(Account.SIGNED_OUT), nobody.door)
    }

    /** One own check-in waiting in the outbox for the person signed in (core `Outbox`). */
    private fun waitingCheckIn(user: String = "a@example.com") = com.example.erp.core.Pending(
        "req-0000000000000001", com.example.erp.core.Attendance.CHECK_IN, mapOf("payload" to "{}"), "Check in at Site A, without signal",
        "own|SITE-1|2026-12-06", "in|SITE-1|2026-12-06", user, System.currentTimeMillis(), com.example.erp.core.Outbox.ONE_DAY_MS,
    )

    @Test
    fun s19bNoAccessErasesTheUnsentWorkAndSaysHowMuch() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        server.settings = """{"signout_on_unauthorized_client": "yes"}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val box = OutboxStore.of(app)
        assertTrue(box.keep(waitingCheckIn()))
        val chat = chatHeld()
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start()
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(1), retry = false), account.door)
        assertNull("erased", Safe(app).sealed(OutboxStore.NAME))
        chatGone(chat) // review of b60, L1: chat goes with a deactivation
        // S35 (Opus N2): `no_access` keeps the tokens, so B70's kept word stays for a restart.
        assertTrue(app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).getBoolean(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT, false))
    }

    /** DA-1 (the owner, #225; PR #286): a 403 without `no_access` (a gateway, a rate limit) takes nothing and shows nothing more. */
    @Test
    fun s19cAnyOtherRefusalOfTheStartKeepsEverything() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        server.boot = serverBoot("sup@example.com", hr = false, sites = "[]").dropLast(1) + """, "granted": [{"module": "number_receiver", "state": "testing"}]}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In && account.granted.isNotEmpty() }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        try {
            val box = OutboxStore.of(app)
            assertTrue(box.keep(waitingCheckIn("sup@example.com")))
            val chat = chatHeld()
            server.boot = null
            server.bootstrapStatus = 403 // a gateway or a rate limit: no `no_access`
            account.start()
            assertTrue("still in, from the last start", account.door is Door.In)
            assertTrue("the grants stay", account.granted.isNotEmpty())
            assertTrue("the downloaded faces stay", faces.exists())
            assertNotNull("the unsent work stays", Safe(app).sealed(OutboxStore.NAME))
            assertTrue("chat stays", chat.exists())
            assertEquals("a chat session", stored(ChatStore.SESSION))
        } finally {
            ChatStore.forget(app)
            held.deleteRecursively()
        }
    }

    /** b61: mail kept on the phone (its own sealed file); the paths below must each empty it. */
    private fun mailKept() = assertTrue(app.getSharedPreferences(Safe.MAIL, Context.MODE_PRIVATE).edit().putString(MailLink.TOKENS, "sealed").commit())
    private fun mailGone() = assertEquals("mail is emptied", nothing, plain(Safe.MAIL))

    @Test
    fun mailGoesAtSignOut() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        mailKept()
        account.signOut()()
        mailGone()
    }

    @Test
    fun mailGoesWhenTheErpSignInEnds() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        mailKept()
        server.valid.clear()
        server.renewStatus = 400
        assertEquals(Outcome.NOT_SIGNED_IN, Saver(Tracer(), account.transport).save(callId, "Check-in", ping, emptyMap()).outcome)
        mailGone()
    }

    @Test
    fun mailGoesWhenTheAccountIsSwitchedOff() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        mailKept()
        server.valid.clear()
        server.tokenCode = "account_disabled"
        assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        mailGone()
    }

    @Test
    fun mailGoesWhenTheAccountMayNotUseTheApp() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        mailKept()
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start()
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        mailGone()
    }

    @Test
    fun mailGoesWhenTheKeyIsErasedAfterMisses() = Pretend().use { server ->
        signedInAndOpen(server)
        mailKept()
        val lock = PhoneLock(app)
        var erased = false
        repeat(20) { if (!erased) erased = lock.countMiss() }
        assertTrue(erased)
        mailGone()
    }

    /** DA-1 (the owner's PR #286): a 401 with `account_disabled`: no renewal; copies, grants, faces and unsent work go. */
    @Test
    fun da1_anAccountSwitchedOffTakesEverythingAndAsksNoRenewal() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        try {
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            val chat = chatHeld()
            server.valid.clear()
            server.tokenCode = "account_disabled"
            server.requests.clear()
            // A read (GET), as the start answer is: a POST's 401 comes without its body through the platform's connection.
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertEquals(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(1)), account.door)
            assertTrue("no renewal was asked", server.requests.none { it.path.endsWith(SignIn.TOKEN) })
            assertFalse("the downloaded faces go", faces.exists())
            assertNull("the unsent work goes", Safe(app).sealed(OutboxStore.NAME))
            assertEquals(emptyList<com.example.erp.core.Grant>(), account.granted)
            assertNull("the tokens go", stored(Account.TOKENS))
            chatGone(chat)
            assertFalse("B70's kept word goes (S35)", app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).contains(Account.SIGNOUT_ON_UNAUTHORIZED_CLIENT))
        } finally {
            held.deleteRecursively()
        }
    }

    /**
     * A signed-in person with a waiting check-in and held faces; [call] gets the account, then the test checks that the
     * account was switched off: copies, grants, faces, unsent work and tokens all went, and the person was told how much.
     */
    private fun switchedOff(server: Pretend, call: (Account) -> Unit) {
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        try {
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            val chat = chatHeld()
            call(account)
            chatGone(chat) // every switching off ends chat too (review of b60, L1)
            assertEquals(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(1)), account.door)
            assertFalse("the downloaded faces go", faces.exists())
            assertNull("the unsent work goes", Safe(app).sealed(OutboxStore.NAME))
            assertEquals(emptyList<com.example.erp.core.Grant>(), account.granted)
            assertNull("the tokens go", stored(Account.TOKENS))
        } finally {
            held.deleteRecursively()
        }
    }

    /** Opus B1: the first 401 is bare, the renewal works, the call's second 401 says `account_disabled`: switched off. */
    @Test
    fun b1_theSecond401AfterARenewalIsReadForTheCodeToo() = Pretend().use { server ->
        switchedOff(server) { account ->
            server.valid.clear()
            server.onRenew = { server.valid.clear(); server.tokenCode = "account_disabled" }
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertEquals("one renewal", 1, server.requests.count { it.path.endsWith(SignIn.TOKEN) && it.form["grant_type"] == "refresh_token" })
        }
    }

    /** Opus B1, a face file download: the same, through [Account.fetch]. */
    @Test
    fun b1_aFaceFilesSecond401AfterARenewalIsReadForTheCodeToo() = Pretend().use { server ->
        switchedOff(server) { account ->
            server.valid.clear()
            server.onRenew = { server.valid.clear(); server.tokenCode = "account_disabled" }
            val part = java.io.File(app.cacheDir, "b1.part").apply { delete() }
            assertEquals(Fetched.Refused(401, "account_disabled"), account.fetch(ping, emptyMap(), part, 10, {}))
        }
    }

    /** DA-1: a face file download refused with `account_disabled` at once: no renewal, switched off. */
    @Test
    fun da1_aFaceFileRefusedWithAccountDisabledSwitchesTheAccountOff() = Pretend().use { server ->
        switchedOff(server) { account ->
            server.valid.clear()
            server.tokenCode = "account_disabled"
            server.requests.clear()
            val part = java.io.File(app.cacheDir, "da1.part").apply { delete() }
            assertEquals(Fetched.Refused(401, "account_disabled"), account.fetch(ping, emptyMap(), part, 10, {}))
            assertTrue("no renewal was asked", server.requests.none { it.path.endsWith(SignIn.TOKEN) })
        }
    }

    /** Opus M1: a write's 401 without a code is followed by one GET of the start with the same token; its code decides. */
    @Test
    fun m1_aWritesBare401IsCheckedOnceWithARead() = Pretend().use { server ->
        switchedOff(server) { account ->
            server.valid.clear()
            server.tokenCode = "account_disabled"
            server.requests.clear()
            account.transport.call(ping, emptyMap(), callId)
            assertEquals("one GET of the start", 1, server.requests.count { it.path.endsWith(SignIn.BOOTSTRAP) })
            assertTrue("no renewal was asked", server.requests.none { it.path.endsWith(SignIn.TOKEN) })
        }
    }

    /** S2 / DA-2: a 401 whose body has no code but whose `X-Unformat-Code` says `account_disabled`: switched off at once. */
    @Test
    fun da2_aRefusalWithOnlyTheServersCodeHeaderSwitchesTheAccountOff() = Pretend().use { server ->
        switchedOff(server) { account ->
            server.valid.clear()
            server.refusalHeader = "X-Unformat-Code: account_disabled"
            server.requests.clear()
            account.transport.call(ping, emptyMap(), callId)
            assertTrue("no renewal was asked", server.requests.none { it.path.endsWith(SignIn.TOKEN) })
            assertTrue("no second read was needed", server.requests.none { it.path.endsWith(SignIn.BOOTSTRAP) })
        }
    }

    /** Opus M-1: a write's 401 with another code in a header (`invalid_token`) is read once as well: switched off. */
    @Test
    fun m1_aWrites401WithAnotherHeaderCodeIsCheckedOnceWithARead() = Pretend().use { server ->
        switchedOff(server) { account ->
            server.valid.clear()
            server.refusalHeader = """WWW-Authenticate: Bearer error="invalid_token""""
            server.tokenCode = "account_disabled"
            server.requests.clear()
            account.transport.call(ping, emptyMap(), callId)
            assertEquals("one GET of the start", 1, server.requests.count { it.path.endsWith(SignIn.BOOTSTRAP) })
            assertTrue("no renewal was asked", server.requests.none { it.path.endsWith(SignIn.TOKEN) })
        }
    }

    /**
     * Main 6dbe62c9: a refusal as not safe (a certificate) on the M1 read, on the call after the renewal and on a face
     * file after the renewal never switches the account off, never signs out and wipes nothing.
     */
    @Test
    fun unsafe_answersInTheNewPathsNeverSwitchOffOrSignOut() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        val unsafe = Reply.Unsafe("SSLHandshakeException")
        try {
            // The M1 read is refused as not safe: the renewal follows as before, the call is made again.
            callUnsafe = { method, _ -> method == SignIn.BOOTSTRAP }
            server.valid.clear()
            server.tokenCode = "account_disabled"
            assertEquals(200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertTrue("still in", account.door is Door.In)
            // The call after the renewal is refused as not safe: said so, nothing ends.
            callUnsafe = { method, bearer -> method == SignIn.BOOTSTRAP || (method == ping && bearer == "access-3") }
            server.tokenCode = null
            server.valid.clear()
            assertEquals(unsafe, account.reader.call(ping, emptyMap(), callId))
            // A face file after the renewal is refused as not safe: the same.
            callUnsafe = { method, bearer -> method == ping && bearer == "access-4" }
            server.valid.clear()
            val part = java.io.File(app.cacheDir, "unsafe-new.part").apply { delete() }
            assertEquals(Fetched.Unsafe(false), account.fetch(ping, emptyMap(), part, 1, {}))
            assertEquals("a@example.com", person(account.door))
            assertTrue("the faces stay", faces.exists())
            assertNotNull("the tokens stay", stored(Account.TOKENS))
        } finally {
            callUnsafe = { _, _ -> false }
            held.deleteRecursively()
        }
    }

    /** Opus S-2: switched off while locked: the unsent work is erased at the next opening, counted and told; sign-out clears the mark. */
    @Test
    fun sb_switchedOffWhileLockedErasesTheUnsentWorkAtTheNextOpening() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
        val prefs = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        // The answer comes back after the app locked: the outbox cannot be counted now.
        server.valid.clear()
        server.tokenCode = "account_disabled"
        server.gate = ping to java.util.concurrent.CountDownLatch(1)
        val call = thread { account.reader.call(ping, emptyMap(), callId) }
        until("the call is held") { server.gateWaits.get() == 1 }
        Session.lock()
        server.gate!!.second.countDown()
        call.join(5_000)
        assertTrue("the erase is due", prefs.getBoolean("outbox-erase-due", false))
        assertNotNull("nothing erased uncounted", Safe(app).sealed(OutboxStore.NAME))
        // The next opening erases it, clears the mark and says how much went.
        Session.open(ByteArray(32) { 7 })
        account.opened()
        assertNull(Safe(app).sealed(OutboxStore.NAME))
        assertFalse(prefs.getBoolean("outbox-erase-due", false))
        assertEquals(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(1)), account.door)
        // Sign-out clears a mark still due.
        prefs.edit().putBoolean("outbox-erase-due", true).commit()
        account.signOut(null)()
        assertFalse(prefs.getBoolean("outbox-erase-due", false))
    }

    /** Opus M1: a write's bare 401 whose read says no code: the usual renewal, one read only, never a loop. */
    @Test
    fun m1_aWritesBare401WithoutTheCodeIsRenewedAsBefore() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        server.valid.clear()
        server.requests.clear()
        assertEquals(200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertEquals("one GET of the start", 1, server.requests.count { it.path.endsWith(SignIn.BOOTSTRAP) })
        assertTrue("still in", account.door is Door.In)
    }

    /** One team mark kept without signal (b38), as My team keeps it. */
    private fun keepTeamMark(): Boolean = com.example.erp.face.TeamMarks.keep(
        app,
        com.example.erp.core.TeamMark(
            "capture-0000000000000001", "request-0000000000000001", "a@example.com", "E1", "Worker E1", "SITE-1", "SHIFT-DAY",
            java.time.LocalDate.of(2026, 12, 6), System.currentTimeMillis(), false, "[]", "[]",
        ),
        com.example.erp.face.PhoneFaces.wipeToken(), 3,
    )

    @Test
    fun b2_aRefusalOfTheStartWithoutACode_keepsTheTeamsUnsentMarks() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        com.example.erp.face.TeamMarks.wipe(app)
        val account = signedInAndOpen(server)
        assertTrue(keepTeamMark())
        // No code: a gateway, a rate limit. The faces go today (b42's DA-1 keeps them too once it merges); the unsent
        // marks stay either way.
        server.bootstrapStatus = 403
        account.start()
        assertTrue(com.example.erp.face.TeamMarks.anyWaiting(app))
        assertEquals(1, OutboxStore.of(app).waiting.size)
        // Past the next run too: sent without a registration, a 403 without a code keeps it for later.
        val refusing = com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.Answer(403, "x", emptyMap()) }
        OutboxStore.of(app).flush(refusing, refusing, Tracer(), pause = {})
        assertTrue(com.example.erp.face.TeamMarks.anyWaiting(app))
        assertEquals(1, OutboxStore.of(app).waiting.size)
        com.example.erp.face.TeamMarks.wipe(app)
    }

    @Test
    fun anAccount_wiresTheTeamsSenderAndItsLastSync() = Pretend().use { server ->
        com.example.erp.face.PhoneFaces.beforeRoleWipe.clear()
        account(server)
        assertTrue(OutboxStore.of(app).senders[com.example.erp.core.TeamOffline.SYNC] is com.example.erp.face.TeamMarks.Sender)
        assertEquals(listOf(Account.teamLastSync), com.example.erp.face.PhoneFaces.beforeRoleWipe.toList())
        account(server)
        assertEquals("never twice", 1, com.example.erp.face.PhoneFaces.beforeRoleWipe.size)
    }

    @Test
    fun ob_signOutWipesTheOutboxAndTheStartAnswerKeepsTheClock() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        server.boot = serverBoot("a@example.com", hr = false, sites = "[]")
        server.user = "a@example.com"
        val account = signedInAndOpen(server)
        account.start() // as the app does at unlock: the safe can be written now
        until("the start answer is used") { account.door is Door.In }
        val box = OutboxStore.of(app)
        val expected = java.time.Duration.between(java.time.LocalDateTime.now(), java.time.LocalDateTime.of(2026, 12, 1, 9, 0)).seconds
        assertTrue("the offset from `server_now`: ${box.clockOffsetS}", kotlin.math.abs(box.clockOffsetS!! - expected) <= 5)
        assertTrue(box.keep(waitingCheckIn()))
        assertEquals(1, box.waiting.size)
        account.signOut(null)()
        assertNull(Safe(app).sealed(OutboxStore.NAME))
        assertTrue(box.waiting.isEmpty())
    }

    /** DA-1: a 403 without `no_access` at the first sign-in: nothing is written, and "try again later" (as S26). */
    @Test
    fun da1_aPlainRefusalAtTheFirstSignInSaysTryLaterAndKeepsNothing() = Pretend().use { server ->
        val account = account(server)
        server.bootstrapStatus = 403
        signIn(account, server)
        assertEquals(Door.Stuck(SignInFailure.TRY_LATER.sentence, retry = true), account.door)
        assertNull(account.user)
        assertEquals(nothing, storedRaw())
        // Opus: no loop: the start was asked once, and each "Try again" asks once more.
        assertEquals(1, server.requests.count { it.path.endsWith(SignIn.BOOTSTRAP) })
        account.retry()
        assertEquals(2, server.requests.count { it.path.endsWith(SignIn.BOOTSTRAP) })
        assertEquals(Door.Stuck(SignInFailure.TRY_LATER.sentence, retry = true), account.door)
    }

    /** S-c (Opus): a 429 (a rate limit) at the start: the same "try again later", nothing kept. */
    @Test
    fun da1_aRateLimitAtTheStartSaysTryLater() = Pretend().use { server ->
        val account = account(server)
        server.bootstrapStatus = 429
        signIn(account, server)
        assertEquals(Door.Stuck(SignInFailure.TRY_LATER.sentence, retry = true), account.door)
        assertNull(account.user)
        assertEquals(nothing, storedRaw())
    }

    @Test
    fun s19ASignedInPersonTheServerDoesNotAllowIsToldSoAndNothingIsKept() = Pretend().use { server ->
        val account = account(server)
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        signIn(account, server)
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        assertEquals(Welcome.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), screen(KeyState.NONE, false, account))
        assertNull(account.user)
        assertEquals(nothing, storedRaw())
        // "Sign out" from there ends it on the server too.
        account.signOut(null)()
        assertEquals(1, server.revoked)
        assertFalse(account.waiting)
    }

    private fun copiesRaw(): Map<String, *> = app.getSharedPreferences(Safe.COPIES, Context.MODE_PRIVATE).all

    /** b34 (OC7, second review of ff253f9a): a screen's read answered after the server refused the account writes no copy. */
    @Test
    fun oc7_aReadAnsweredAfterTheServerRefusedTheAccountKeepsNothing() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val copies = KeptCopies(app, { account.user }, { account.signInNumber }, { account.signedIn }, { false }, { wall })
        // The refusal comes while the screen's read is on its way; the read's own answer comes after it.
        val late = com.example.erp.core.Transport { _, _, _ ->
            server.bootstrapStatus = 403
            server.bootstrapCode = "no_access"
            account.start()
            Reply.Answer(200, fields = mapOf("ok" to "true"))
        }
        kotlinx.coroutines.runBlocking { OfflineReads.read({ _: Reply -> true }) { copies.around(late).call(com.example.erp.core.Tasks.MINE, emptyMap(), callId) } }
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        assertEquals(emptyMap<String, Any>(), copiesRaw())
    }

    /**
     * b34 (OC7, re-check of 4e26dd2c): one screen's read spans the refusal: a call before it and one after it (the
     * sign-in's number moved between them). Neither is kept, and the next unlock does not show the kept start.
     */
    @Test
    fun oc7_aReadSpanningTheRefusalKeepsNothingAndTheNextUnlockAsksTheServer() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val copies = KeptCopies(app, { account.user }, { account.signInNumber }, { account.signedIn }, { false }, { wall })
        val answer = com.example.erp.core.Transport { _, _, _ -> Reply.Answer(200, fields = mapOf("ok" to "true")) }
        kotlinx.coroutines.runBlocking {
            OfflineReads.read({ _: Reply -> true }) {
                val reader = copies.around(answer)
                reader.call(com.example.erp.core.Tasks.MINE, emptyMap(), callId)
                server.bootstrapStatus = 403
                server.bootstrapCode = "no_access"
                account.start()
                reader.call(com.example.erp.core.Tasks.BOARD, emptyMap(), callId)
            }
        }
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        assertEquals(emptyMap<String, Any>(), copiesRaw())
        Session.lock()
        open(account)
        assertFalse("the kept start is not shown after the refusal", account.door is Door.In)
    }

    /** A's start answer that comes after A signed out and B signed in: held at the server until B is in. */
    private fun lateStartOfA(server: Pretend, account: Account, then: () -> Unit) {
        val gate = java.util.concurrent.CountDownLatch(1)
        val before = server.gateWaits.get()
        server.gate = SignIn.BOOTSTRAP to gate
        val late = thread { account.start() }
        val until = System.currentTimeMillis() + 5_000
        while (server.gateWaits.get() == before && System.currentTimeMillis() < until) Thread.sleep(10)
        assertEquals("A's start waits at the server", before + 1, server.gateWaits.get())
        account.signOut(null)
        server.gate = null
        server.user = "b@example.com"
        signIn(account, server)
        assertEquals("b@example.com", person(account.door))
        then()
        gate.countDown()
        late.join(5_000)
        assertFalse("A's start has ended", late.isAlive)
        assertEquals("only A's start was held", before + 1, server.gateWaits.get())
    }

    /** Re-check of 5faf1f44: a refusal that answers A's start late never changes B's door. */
    @Test
    fun aLateRefusalOfAnEarlierSignInChangesNothing() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        lateStartOfA(server, account) { server.bootstrapStatus = 403 }
        assertEquals("b@example.com", person(account.door))
        assertEquals("b@example.com", account.user)
    }

    /** Re-review 2 of ee9a48be: a late `no_access` of A's earlier sign-in never erases B's unsent work. */
    @Test
    fun aLateNoAccessOfAnEarlierSignInKeepsTheNextPersonsOutbox() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        lateStartOfA(server, account) {
            open(account)
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn("b@example.com")))
            server.bootstrapStatus = 403
            server.bootstrapCode = "no_access"
        }
        assertEquals("b@example.com", person(account.door))
        assertNotNull("B's outbox stays", Safe(app).sealed(OutboxStore.NAME))
        assertEquals(1, OutboxStore.of(app).waiting.size)
    }

    /** Re-check of 5faf1f44: A's start answer that comes late is never used for B (no wipe of B, no door of A). */
    @Test
    fun aLateStartAnswerOfAnEarlierSignInIsNotUsed() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val faces = com.example.erp.face.FaceFiles.dir(app)
        lateStartOfA(server, account) {
            server.user = "a@example.com"
            // Put after B's own start: only something done for A's late answer could take it.
            faces.mkdirs()
            java.io.File(faces, "kept").writeText("x")
        }
        assertEquals("b@example.com", person(account.door))
        assertEquals("b@example.com", account.user)
        assertTrue("B's sign-in stays", account.signedIn)
        // Nothing follows from the dropped answer (alerts, crash reports, the face files' decision).
        assertTrue("the face files were not decided again", java.io.File(faces, "kept").exists())
    }

    /** Re-check of 5faf1f44 (rule 7): an account refusal takes what was granted and the workers' faces at once. */
    @Test
    fun aRefusedAccountKeepsNoGrantsAndNoFaces() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        server.boot = serverBoot("sup@example.com", hr = false, sites = "[]").dropLast(1) + """, "granted": [{"module": "number_receiver", "state": "testing"}]}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In && account.granted.isNotEmpty() }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        java.io.File(held, "faces.sealed").writeText("x")
        server.boot = null
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start()
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        assertEquals(emptyList<com.example.erp.core.Grant>(), account.granted)
        assertFalse("the downloaded faces are gone", held.exists())
    }

    /** b34 (OC7, second review of ff253f9a): the server ends the sign-in while a copy is being written: none is left. */
    @Test
    fun oc7_aCopyBeingWrittenWhenTheSignInEndsIsNotLeft() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        var asked = 0
        var ending: Thread? = null
        // The second question (the write's own check of the sign-in) is where the ending comes, on another thread.
        val copies = KeptCopies(app, { account.user }, {
            account.signInNumber.also { if (++asked == 2) ending = thread { serverEndsIt(server, account) }.also { it.join(2_000) } }
        }, { account.signedIn }, { false }, { wall })
        val answer = com.example.erp.core.Transport { _, _, _ -> Reply.Answer(200, fields = mapOf("ok" to "true")) }
        kotlinx.coroutines.runBlocking { OfflineReads.read({ _: Reply -> true }) { copies.around(answer).call(com.example.erp.core.Tasks.MINE, emptyMap(), callId) } }
        ending!!.join()
        assertTrue(account.door is Door.Out)
        assertEquals(emptyMap<String, Any>(), copiesRaw())
    }

    @Test
    fun s20AnAppTheServerNoLongerAcceptsShowsOnlyUpdate() = Pretend().use { server ->
        val account = account(server)
        server.minimum = "0.2.0"
        signIn(account, server)
        assertEquals(Door.Update("0.1.0", "0.2.0"), account.door)
        assertEquals(Welcome.UpdateApp("0.1.0", "0.2.0"), screen(KeyState.NONE, false, account))
        open(account)
        assertEquals(Welcome.UpdateApp("0.1.0", "0.2.0"), screen(KeyState.PRESENT, true, account))
        // After a restart the kept answer still says so, before the server is asked again.
        val again = account(server)
        assertTrue(again.opened())
        assertEquals(Door.Update("0.1.0", "0.2.0"), again.door)
        // The updated app gets in with the sign-in the phone has, and so does this one once the minimum is lowered.
        val updated = account(server, version = "0.2.0")
        assertTrue(updated.opened())
        assertEquals("a@example.com", person(updated.door))
        server.minimum = "0.1.0"
        again.start()
        assertEquals("a@example.com", person(again.door))
    }

    @Test
    fun s21AnUnknownContractLetsThePersonInWithALine() = Pretend().use { server ->
        val account = account(server)
        server.contract = "0123456789ab"
        signIn(account, server)
        assertTrue((account.door as Door.In).newerServer)
        server.contract = SignIn.KNOWN_CONTRACTS.first()
        account.start()
        assertFalse((account.door as Door.In).newerServer)
    }

    @Test
    fun s22ABootstrapWithoutSettingsUsesTheDefaults() = Pretend().use { server ->
        SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.REMIND_HOURS, 9)!!
        val account = account(server)
        signIn(account, server)
        assertEquals(emptyList<String>(), (account.door as Door.In).problems)
        assertEquals(AppSettings.DEFAULTS.remindHours, SettingsInUse.now.remindHours)
        assertEquals(LockNumbers.of(AppSettings.DEFAULTS), account.keptLock)
        assertEquals(listOf("Site A"), (account.door as Door.In).person.sites)
    }

    @Test
    fun s23SettingsAreReadAndTheLockNumbersOnlyEverGetStricter() = Pretend().use { server ->
        val account = account(server)
        server.settings = """{"lock_away_minutes": 2, "lock_misses": 4, "offline_lock_hours": 3, "remind_hours": 6, "modules": ["inbox", "chat"], "chat_keep_days": 99, "leave_apply": null}"""
        signIn(account, server)
        assertEquals(6, SettingsInUse.now.remindHours)
        assertEquals(listOf("inbox", "chat"), SettingsInUse.now.modules)
        assertEquals("an empty field is the default (off until Release 2)", false, SettingsInUse.now.leaveApply)
        assertEquals(1, (account.door as Door.In).problems.size)
        assertEquals(LockNumbers(2, 4, 3), account.keptLock)
        assertEquals(LockNumbers(2, 4, 3), LockNumbers.of(SettingsInUse.now))
        // The server now sends looser numbers for two and a stricter one for the third.
        server.settings = """{"lock_away_minutes": 10, "lock_misses": 3, "offline_lock_hours": 12}"""
        account.start()
        assertEquals(LockNumbers(2, 3, 3), account.keptLock)
        assertEquals(LockNumbers(2, 3, 3), LockNumbers.of(SettingsInUse.now))
        // A new process, before any fingerprint: the door already has them, and nothing else of the server's.
        val door = account(server).doorSettings()
        assertEquals(LockNumbers(2, 3, 3), LockNumbers.of(door))
        assertEquals(AppSettings.DEFAULTS.remindHours, door.remindHours)
        // A phone that kept nothing has the defaults at the door.
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        assertEquals(LockNumbers.of(AppSettings.DEFAULTS), LockNumbers.of(account(server).doorSettings()))
    }

    @Test
    fun s24ADifferentPersonSigningInWipesTheEarlierPersonsDataFirst() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        Safe(app).put("test-note", "the earlier person's")
        app.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().putStringSet("deciding", setOf("mark-1")).commit()
        val leave = StandInDraft.requestId
        // The server ended the first person's sign-in; their data is still on the phone.
        serverEndsIt(server, account)
        assertEquals("a@example.com", account.user)
        assertTrue(PhoneLock.hasKey(app))
        assertEquals(setOf("test-note"), storedRaw().keys)

        server.user = "b@example.com"
        signIn(account, server)
        assertEquals("b@example.com", person(account.door))
        assertEquals("b@example.com", account.user)
        assertEquals("the safe was emptied; the new person's tokens are not in it yet", nothing, storedRaw())
        assertFalse("the earlier person's key is gone", PhoneLock.hasKey(app))
        assertFalse(Session.isOpen)
        assertEquals(nothing, plain("alerts"))
        assertNotEquals(leave, StandInDraft.requestId)
        // The new person makes their own key; only then is anything of theirs written.
        assertTrue(account.waiting)
        assertEquals(Welcome.MakeKey, screen(KeyState.NONE, false, account))
        open(account)
        assertEquals("access-2", Tokens.parse(stored(Account.TOKENS))?.access)
        assertTrue(stored(Account.START).orEmpty().contains("b@example.com"))
        assertFalse(stored(Account.START).orEmpty().contains("a@example.com"))
    }

    @Test
    fun s25TheSamePersonSigningInAgainKeepsTheirData() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        Safe(app).put("test-note", "mine")
        val leave = StandInDraft.requestId
        serverEndsIt(server, account)
        signIn(account, server)
        assertEquals("a@example.com", person(account.door))
        assertTrue(PhoneLock.hasKey(app))
        assertTrue(Session.isOpen)
        assertEquals(leave, StandInDraft.requestId)
        assertEquals("mine", stored("test-note"))
        assertFalse(account.waiting)
    }

    @Test
    fun s26SignedInButNobodySaysWhoWritesNothingAndCanBeTriedAgain() = Pretend().use { server ->
        val account = account(server)
        server.bootstrapStatus = 500
        signIn(account, server)
        assertEquals(Door.Stuck(SignInFailure.WHO_UNKNOWN.sentence, retry = true), account.door)
        assertNull(account.user)
        assertEquals(nothing, plain(Account.FILE))
        assertFalse("S34: no use for a sign-in nobody confirmed", plain(Account.FILE).containsKey(Account.LAST_USED_WALL))
        assertEquals(Welcome.Stuck(SignInFailure.WHO_UNKNOWN.sentence, retry = true), screen(KeyState.NONE, false, account))
        // Even an open safe takes nothing while nobody is named.
        Session.open(ByteArray(32) { 7 })
        account.opened()
        assertEquals(nothing, storedRaw())
        account.start()
        assertFalse("still no use after another start without an answer", plain(Account.FILE).containsKey(Account.LAST_USED_WALL))
        Session.lock()
        server.bootstrapStatus = 200
        account.retry()
        assertEquals("a@example.com", person(account.door))
        assertTrue(account.waiting)
    }

    @Test
    fun s27WithoutAConnectionTheAppOpensFromWhatTheLastStartSaid() = Pretend().use { server ->
        server.settings = """{"remind_hours": 6}"""
        signedInAndOpen(server)
        Session.lock()
        server.close()
        SettingsInUse.now = AppSettings.DEFAULTS
        // A new process, no connection.
        val account = account(server)
        assertEquals(Door.Out(), account.door)
        Session.open(ByteArray(32) { 7 })
        assertTrue(account.opened())
        assertEquals("a@example.com", person(account.door))
        assertEquals(6, SettingsInUse.now.remindHours)
        account.start()
        assertEquals("no answer: what was kept stays", "a@example.com", person(account.door))
        // A safe that cannot be opened with this key reads as empty: nobody is signed in, and nothing crashes.
        Session.lock()
        Session.open(ByteArray(32) { 8 })
        val other = account(server)
        assertFalse(other.opened())
        assertEquals(Door.Out(), other.door)
    }

    @Test
    fun s29ABuildWithoutAClientSignsInNowhereAndCallsNothing() = Pretend().use { server ->
        val account = account(server, config = server.config.copy(clientId = ""))
        assertNull(account.begin())
        assertEquals(Door.Out(SignInFailure.NOT_SET_UP.sentence), account.door)
        account.returned(server.config.returnAddress + "?code=code-1&state=x")
        assertTrue(account.transport.call(ping, emptyMap(), callId) is Reply.NoConnection)
        assertFalse(open(account))
        assertEquals(emptyList<String>(), server.asked)
    }

    @Test
    fun theKeptStartAnswerIsReadBackAsTheRulesNeedIt() {
        val fields = mapOf("user" to "a@example.com", "manager" to "true", "employee" to null, "roles" to """["HR User"]""", "sites" to """[{"label":"Site A"}]""", "settings" to """{"modules":["chat"],"leave_apply":null}""")
        val map = Account.startMap(Account.startText(fields))
        assertEquals("a@example.com", map["user"])
        assertEquals(true, map["manager"])
        assertEquals(null, map["employee"])
        assertEquals(listOf("HR User"), map["roles"])
        assertEquals(listOf(mapOf("label" to "Site A")), map["sites"])
        assertEquals(mapOf("modules" to listOf("chat"), "leave_apply" to null), map["settings"])
        // `bootstrap`'s own shape (API.md at c27242c1): `hr` and `has_mailbox` are yes/no, `check_in_sites` a list.
        val server = Account.startMap(Account.startText(mapOf("user" to "hr@example.com", "hr" to "true", "has_mailbox" to "false", "check_in_sites" to """[{"name":"S1"}]""")))
        assertEquals(true, server["hr"])
        assertEquals(false, server["has_mailbox"])
        assertEquals(listOf(mapOf("name" to "S1")), server["check_in_sites"])
        assertEquals(true, com.example.erp.core.Access.facts(server)?.hr)
        // What cannot be read is handed on as it is (the rules then say so); a text that is no answer is nothing.
        assertEquals("oops", Account.startMap(Account.startText(mapOf("settings" to "oops")))["settings"])
        assertEquals(nothing, Account.startMap("not json"))
    }

    /** Sign-out forgets every face save that got no answer (registrations, re-registration requests). */
    @Test
    fun signOutForgetsTheUnansweredFaceSaves() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        ServerFaceUnanswered["face_reregistration_request|EMP-1"] = com.example.erp.core.Unanswered("face_reregistration_request", "EMP-1", mapOf("reason" to "Failed again and again"))
        account.signOut()()
        assertTrue(ServerFaceUnanswered.isEmpty())
    }

    /** P135: a person whose role does no face work keeps no face files on the phone (they are hundreds of MB). */
    @Test
    fun p135_aPersonWithoutFaceWorkKeepsNoFaceFiles() = Pretend().use { server ->
        val files = java.io.File(com.example.erp.face.FaceFiles.dir(app), "files").apply { mkdirs() }
        java.io.File(files, "strangers.bin").writeText("x")
        val account = signedInAndOpen(server)
        account.start()
        assertTrue(account.door is Door.In)
        assertFalse(files.exists())
    }

    /**
     * DA-1 (the owner, PR #286; P172): a bare 401 and a refused renewal (a gateway, a token refusal) end the sign-in but keep
     * the workers' faces: only `account_disabled` takes them (da1_anAccountSwitchedOff...).
     */
    @Test
    fun da1_theEndOfASignInWithoutTheCodeKeepsTheFaces() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        try {
            serverEndsIt(server, account)
            assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
            assertTrue("the downloaded faces stay", faces.exists())
        } finally {
            held.deleteRecursively()
        }
    }

    /** Chat C19: a chat store, its key and the chat session on the phone, as a chat sign-in leaves them. */
    private fun chatHeld(): java.io.File {
        assertTrue(Safe(app).put(ChatStore.SESSION, "a chat session"))
        assertTrue(Safe(app).put(ChatStore.STORE_KEY, "a store key"))
        return java.io.File(ChatStore.dir(app).apply { mkdirs() }, "store.sqlite3").apply { writeText("x") }
    }

    private fun chatGone(store: java.io.File) {
        assertFalse(store.exists())
        assertFalse(ChatStore.dir(app).exists())
        val kept = storedRaw().keys
        assertFalse(ChatStore.SESSION in kept || ChatStore.STORE_KEY in kept)
    }

    @Test
    fun chatSignOutWipesTheChatStore() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val store = chatHeld()
        account.signOut()
        chatGone(store)
    }

    /** S24: chat held by an earlier person (left after an ending that kept it) goes before the next person is in. */
    @Test
    fun chatAnotherPersonWipesTheChatStoreFirst() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        serverEndsIt(server, account)
        val store = chatHeld()
        server.user = "b@example.com"
        signIn(account, server)
        assertEquals("b@example.com", account.user)
        chatGone(store)
    }

    @Test
    fun chatTheServerEndingTheSignInWipesChat() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val store = chatHeld()
        serverEndsIt(server, account)
        assertTrue(account.door is Door.Out)
        chatGone(store)
    }

    /** Rule 7: an ending the phone's clock decided (too long unused) deletes nothing of chat; the next sign-in decides. */
    @Test
    fun chatTheUnusedEndingKeepsChat() = Pretend().use { server ->
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val store = chatHeld()
        Session.lock()
        wall += 3 * 86_400_000L + 1
        assertTrue(open(account))
        account.start()
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
        assertTrue(store.exists())
        assertEquals("a chat session", stored(ChatStore.SESSION))
        ChatStore.forget(app)
    }

    /** P135 (MD, 2 Dec): the downloaded face files go at sign-out; the next person downloads them if given face work. */
    @Test
    fun p135_signOutDeletesTheFaceFiles() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val files = java.io.File(com.example.erp.face.FaceFiles.dir(app), "files").apply { mkdirs() }
        java.io.File(files, "strangers.bin").writeText("x")
        account.signOut()
        assertFalse(files.exists())
    }

    /** P135 (S-b): the face part's calls are bound to their sign-in: after it ended nothing is sent under the next person's token. */
    @Test
    fun p135_aBoundCallOfAnEndedSignInSendsNothing() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val made = account.signInNumber
        account.signOut()
        // B signs in on the same phone: there are tokens again, B's.
        server.user = "b@example.com"
        signIn(account, server)
        open(account)
        assertEquals("b@example.com", person(account.door))
        assertEquals("B's own call goes out", 200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
        val before = server.requests.size
        assertEquals(401, (account.transportFor(made).call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertEquals(401, (account.readerFor(made).call(ping, emptyMap(), callId) as Reply.Answer).status)
        val part = java.io.File(app.cacheDir, "bound.part")
        assertEquals(Fetched.Refused(401, null), account.fetch(ping, emptyMap(), part, 1, {}, expect = made))
        assertEquals("nothing of A's sign-in reached the server, under B's token or any", before, server.requests.size)
        assertEquals("a call bound to B's sign-in goes out", 200, (account.transportFor(account.signInNumber).call(ping, emptyMap(), callId) as Reply.Answer).status)
    }

    /** MD hand test, 1 Dec: the lock screen names the person by their name; the sign-in address only without one. */
    @Test
    fun theLockScreenNamesThePersonNotTheirAddress() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        assertEquals("Person of a@example.com", account.shownAs)
        // Without a name in the start answer: the sign-in address.
        server.boot = """{"user": "a@example.com", "full_name": " ", "manager": false, "sites": [], "check_in_sites": [], "employee": null, "version": "0.2.0", "contract": null, "minimum_app_version": "0.0.1"}"""
        signIn(account, server)
        assertEquals("a@example.com", account.shownAs)
        // A different person signs in: the earlier name goes with the rest (S24); the new one is theirs.
        server.boot = null
        server.user = "b@example.com"
        signIn(account, server)
        assertEquals("b@example.com", account.user)
        assertEquals("Person of b@example.com", account.shownAs)
        account.signOut(null)
        assertNull("wiped at sign-out", account.shownAs)
    }

    /** S34 (`key_unused_days`): the boot count unknown and no server time: the phone's clock decides, at the start answer. */
    @Test
    fun s34TheAppUnusedForTooLongSignsInAgain() = Pretend().use { server ->
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val prefs = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        assertEquals(3, prefs.getInt(Account.UNUSED_DAYS, 0))
        assertEquals("the use is remembered", wall, prefs.getLong(Account.LAST_USED_WALL, -1))
        Session.lock()
        wall += 3 * 86_400_000L
        assertTrue(open(account))
        account.start()
        assertTrue("within the days: in", account.door is Door.In)
        Session.lock()
        wall += 3 * 86_400_000L + 1
        assertTrue(open(account))
        account.start()
        assertEquals("unused for longer: signed out", Door.Out(SignInFailure.UNUSED.sentence), account.door)
        assertNull("the tokens go", stored(Account.TOKENS))
    }

    /**
     * B1 (review of the merge): the ending for too long unused can be decided by the phone's own clock, so it deletes
     * nothing of the face part: the local face store, the downloaded faces and the work not yet sent all stay.
     */
    @Test
    fun s34TheUnusedEndingKeepsTheFacesAndUnsentWork() = Pretend().use { server ->
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val people = java.io.File(com.example.erp.face.Store.folder(app), "people.json").apply { parentFile!!.mkdirs(); writeText("the team's local store") }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        var outbox = false
        val hook: (Context) -> Unit = { outbox = true }
        com.example.erp.face.PhoneFaces.onWipe += hook
        try {
            Session.lock()
            wall += 3 * 86_400_000L + 1 // the phone's clock alone (set ahead, or truly unused): no server said so
            assertTrue(open(account))
            account.start()
            assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
            assertEquals("the local face store stays", "the team's local store", people.readText())
            assertTrue("the downloaded faces stay (their own limit and lock decide)", faces.exists())
            assertFalse("the work not yet sent stays", outbox)
        } finally {
            com.example.erp.face.PhoneFaces.onWipe -= hook
            held.deleteRecursively()
            people.delete()
        }
    }

    /** A sign-in without a renewal token, with a local face store, held faces and a wipe hook; [check] gets "the hook ran". */
    private fun withFacesAndNoRenewalToken(server: Pretend, check: (Account, java.io.File, java.io.File, () -> Boolean) -> Unit) {
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(Safe(app).put(Account.TOKENS, Tokens("access-1", null, wall + 3_600_000).sealed()))
        val people = java.io.File(com.example.erp.face.Store.folder(app), "people.json").apply { parentFile!!.mkdirs(); writeText("the team's local store") }
        val held = java.io.File(app.noBackupFilesDir, "face-phone").apply { mkdirs() }
        val faces = java.io.File(held, "faces.sealed").apply { writeText("x") }
        var outbox = false
        val hook: (Context) -> Unit = { outbox = true }
        com.example.erp.face.PhoneFaces.onWipe += hook
        try {
            check(account, people, faces) { outbox }
        } finally {
            com.example.erp.face.PhoneFaces.onWipe -= hook
            held.deleteRecursively()
            people.delete()
        }
    }

    /**
     * Rule 7: with nothing to renew the token with, the phone's clock decides nothing ([SignIn.renewDue] is false then):
     * a clock set ahead ends no sign-in and deletes nothing of the face part; the call goes out and the server decides.
     */
    @Test
    fun aClockSetAheadWithoutARenewalTokenEndsNothingAndKeepsTheFaces() = Pretend().use { server ->
        withFacesAndNoRenewalToken(server) { account, people, faces, outbox ->
            wall += 2 * 3_600_000L // past the token's life by the phone's clock; the server said nothing
            server.requests.clear()
            assertEquals("the call goes out: the server decides", 200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertTrue("still signed in", account.door is Door.In)
            assertTrue("no renewal was asked", server.requests.none { it.path.endsWith(SignIn.TOKEN) })
            assertEquals("the local face store stays", "the team's local store", people.readText())
            assertTrue("the downloaded faces stay", faces.exists())
            assertFalse("the work not yet sent stays", outbox())
        }
    }

    /** DA-1 (P172): a bare 401 with nothing to renew the token with ends the sign-in; the faces and their work stay. */
    @Test
    fun aBare401WithoutARenewalTokenEndsTheSignInAndKeepsTheFaces() = Pretend().use { server ->
        withFacesAndNoRenewalToken(server) { account, people, faces, outbox ->
            server.valid.clear()
            account.transport.call(ping, emptyMap(), callId)
            assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
            assertEquals("the local face store stays", "the team's local store", people.readText())
            assertTrue("the downloaded faces stay", faces.exists())
            assertFalse("no face wipe ran", outbox())
        }
    }

    /** B1: after the sign-out for too long unused, signing in again lets the person in for good. */
    @Test
    fun s34AfterTheUnusedSignOutSigningInAgainKeepsThePersonIn() = Pretend().use { server ->
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        Session.lock()
        wall += 4 * 86_400_000L
        open(account)
        account.start()
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
        until("the token is revoked") { server.revoked >= 1 }
        signIn(account, server)
        until("in again") { account.door is Door.In }
        Session.lock()
        assertTrue(open(account))
        account.start()
        assertTrue("in, and not signed out again", account.door is Door.In)
    }

    /** S4: any ending of a sign-in (here S13) clears the last use: a sign-in days later is not too long unused. */
    @Test
    fun s34AnyEndingClearsTheLastUse() = Pretend().use { server ->
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        serverEndsIt(server, account)
        assertFalse(app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).contains(Account.LAST_USED_WALL))
        wall += 10 * 86_400_000L
        signIn(account, server)
        until("in again") { account.door is Door.In }
    }

    /** S1: within one start of the phone the time since boot decides, whatever the clock did. */
    @Test
    fun s34AClockCorrectedOrSetBackIsJudgedByTheTimeSinceBoot() = Pretend().use { server ->
        boot = 7
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        Session.lock()
        wall += 10 * 86_400_000L
        running += 60_000L
        assertTrue("corrected forward: in", open(account))
        Session.lock()
        wall -= 10 * 86_400_000L
        running += 4 * 86_400_000L
        assertFalse("set back, but 4 days unused: out", open(account))
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
    }

    /** SF2, SF3: after a restart of the phone the start answer decides with the server's own time; no stored offset. */
    @Test
    fun s34AfterARestartTheServersOwnTimeDecides() = Pretend().use { server ->
        boot = 1
        var serverMs = 1_800_000_000_000L
        server.serverNow = { serverMs }
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val prefs = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        assertEquals("the server's own time is kept", serverMs, prefs.getLong(Account.LAST_USED, -1))
        // An honest restart: the phone's clock corrected 5 days forward, one hour on the server's clock: in (SF3).
        Session.lock()
        boot = 2
        running = 1_000L
        wall += 5 * 86_400_000L
        serverMs += 3_600_000L
        assertTrue(open(account))
        account.start()
        assertTrue("an honest restart: in", account.door is Door.In)
        // A restart with the phone's clock set back 10 days, 4 days later on the server's clock: out (SF2: no ratchet).
        Session.lock()
        boot = 3
        running = 1_000L
        wall -= 10 * 86_400_000L
        serverMs += 4 * 86_400_000L
        assertTrue(open(account))
        account.start()
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
    }

    /** S34 with B46: after a restart without a connection past the offline hours nothing is shown; the server then decides. */
    @Test
    fun s34AfterARestartOfflineNothingIsShownUntilTheServerDecides() = Pretend().use { server ->
        boot = 1
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        server.bootstrapStatus = 503
        server.boot = null
        Session.lock()
        boot = 2
        running = 1_000L
        wall += 2 * 86_400_000L
        assertTrue(open(account))
        account.start()
        assertEquals("2 days offline: nothing shown", Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true), account.door)
        server.bootstrapStatus = 200
        account.retry()
        assertTrue("2 days on the server's clock: in", account.door is Door.In)
        Session.lock()
        boot = 3
        wall += 4 * 86_400_000L
        assertTrue(open(account))
        account.start()
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
    }

    /** SF1: the unused sign-out tells the server with a renewed pair when the old one has run out: the alert address goes, the pair is revoked. */
    @Test
    fun s34TheUnusedSignOutRenewsAnExpiredTokenToTellTheServer() = Pretend().use { server ->
        server.clock = { wall }
        boot = 7
        server.settings = """{"key_unused_days": 3}"""
        val account = account(server)
        account.alertsAt("delivery-address-1")
        signIn(account, server)
        assertTrue(open(account))
        until("registered") { server.phones.isNotEmpty() }
        Session.lock()
        wall += 4 * 86_400_000L
        running += 4 * 86_400_000L
        assertFalse(open(account))
        until("revoked") { server.revoked >= 1 }
        val forget = server.requests.last { it.path.endsWith(SignIn.FORGET_PHONE) }
        assertEquals("the renewed access token", "access-2", forget.bearer)
        assertTrue("the alert address is removed", server.phones.isEmpty())
        val revoke = server.requests.last { it.path.endsWith(SignIn.REVOKE) }
        assertEquals("access-2", revoke.form["token"])
    }

    /** SF1: a normal Sign out after the app sat open past the token's life takes the same path. */
    @Test
    fun signOutAfterTheTokensLifeRenewsOnceToTellTheServer() = Pretend().use { server ->
        server.clock = { wall }
        val account = account(server)
        account.alertsAt("delivery-address-1")
        signIn(account, server)
        assertTrue(open(account))
        until("registered") { server.phones.isNotEmpty() }
        wall += 2 * 3_600_000L
        server.requests.clear()
        account.signOut()()
        assertEquals(listOf(SignIn.TOKEN, SignIn.FORGET_PHONE, SignIn.REVOKE), server.asked)
        assertEquals("access-2", server.requests[1].bearer)
        assertTrue(server.phones.isEmpty())
        assertEquals("access-2", server.requests[2].form["token"])
        assertEquals(1, server.revoked)
    }


    /** Second review of bf3fcd47: after a restart the phone's clock says too long: nothing kept is shown until the start answer decides. */
    @Test
    fun s34AfterARestartNothingKeptIsShownUntilTheStartAnswerDecides() = Pretend().use { server ->
        boot = 1
        var serverMs = 1_800_000_000_000L
        server.serverNow = { serverMs }
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertNotNull("a start answer is kept", stored(Account.START))
        Session.lock()
        // A new process after a restart; the phone's clock (corrected) says 5 days, the server one hour.
        val again = account(server)
        boot = 2
        running = 1_000L
        wall += 5 * 86_400_000L
        serverMs += 3_600_000L
        assertTrue(open(again))
        assertEquals("nothing kept is shown yet", Door.Busy, again.door)
        again.start()
        assertTrue("the server's time decides: in", again.door is Door.In)
    }

    /** SF1, 401: the server ended the access token before the phone's expiry: one renewal, then the address and the revoke with it. */
    @Test
    fun signOutRenewsOnceWhenTheServerRefusesTheTokenEarly() = Pretend().use { server ->
        server.clock = { wall }
        val account = account(server)
        account.alertsAt("delivery-address-1")
        signIn(account, server)
        assertTrue(open(account))
        until("registered") { server.phones.isNotEmpty() }
        server.expires["access-1"] = wall - 1 // the server ended it; the phone still thinks it is good
        server.requests.clear()
        account.signOut()()
        assertEquals(listOf(SignIn.FORGET_PHONE, SignIn.TOKEN, SignIn.FORGET_PHONE, SignIn.REVOKE), server.asked)
        assertEquals("access-2", server.requests[2].bearer)
        assertTrue(server.phones.isEmpty())
        assertEquals("access-2", server.requests[3].form["token"])
        assertEquals(1, server.revoked)
    }

    /** B46 (second review of 77597a1b, S1): a person signed in, then the phone offline; [offline_lock_hours] is 3. */
    private fun offlineAfterAnAnswer(server: Pretend): Account {
        boot = 1
        server.settings = """{"offline_lock_hours": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        Session.lock()
        server.bootstrapStatus = 503
        return account
    }

    private val offlineStuck = Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true)

    @Test
    fun b46TheSameStartPastTheOfflineHoursShowsNothingKept() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        running += 2 * 3_600_000L
        assertTrue(open(account))
        assertTrue("within the hours: in", account.door is Door.In)
        Session.lock()
        running += 3_600_000L + 1
        assertTrue(open(account))
        assertEquals("nothing kept is shown", Door.Busy, account.door)
        account.start()
        assertEquals(offlineStuck, account.door)
        assertNotNull("the sign-in stays for the next answer", stored(Account.TOKENS))
    }

    /** b74 (review 6): the time until nothing kept is shown agrees with [Account.copiesHidden], in one start and after a restart. */
    @Test
    fun b46TheTimeUntilTheOfflineHoursEndAgreesWithTheRule() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        running += 2 * 3_600_000L
        val left = account.copiesHiddenInMs()
        assertTrue("about an hour left: $left", left in 3_600_000L - 60_000L..3_600_000L)
        running += left - 1
        assertFalse(account.copiesHidden())
        running += 2
        assertTrue(account.copiesHidden())
        // Hidden already: nothing to wait for, so a screen looks again only every minute, never every 250 ms (battery).
        assertEquals(Long.MAX_VALUE, account.copiesHiddenInMs())
        // After a restart the server's time at the answer counts, as in the rule.
        boot = 2
        running = 1_000L
        assertTrue(account.copiesHiddenInMs() <= 3 * 3_600_000L)
    }

    @Test
    fun b46ARestartWithTheClockSetBackShowsNothingKept() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        boot = 2
        running = 1_000L
        wall -= 3_600_000L
        assertTrue(open(account))
        assertEquals(Door.Busy, account.door)
        account.start()
        assertEquals(offlineStuck, account.door)
    }

    @Test
    fun b46ARestartWithoutAutomaticTimeShowsNothingKept() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        boot = 2
        running = 1_000L
        wall += 60_000L
        autoTime = false
        assertTrue(open(account))
        assertEquals(Door.Busy, account.door)
        account.start()
        assertEquals(offlineStuck, account.door)
    }

    @Test
    fun b46AnHonestRestartWithinTheHoursOpens() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        boot = 2
        running = 1_000L
        wall += 2 * 3_600_000L
        assertTrue(open(account))
        assertTrue("within the hours: in", account.door is Door.In)
        account.start()
        assertTrue("no answer: what was kept stays", account.door is Door.In)
        // Past the hours on the phone's clock after another restart: nothing kept.
        Session.lock()
        boot = 3
        wall += 3_600_000L + 1
        assertTrue(open(account))
        assertEquals(Door.Busy, account.door)
    }

    @Test
    fun b46OnlineTheServersTimeStillWins() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        running += 5 * 3_600_000L
        assertTrue(open(account))
        assertEquals(Door.Busy, account.door)
        server.bootstrapStatus = 200
        account.start()
        assertTrue("a new start answer: in", account.door is Door.In)
        // The hours count again from that answer.
        Session.lock()
        server.bootstrapStatus = 503
        running += 2 * 3_600_000L
        assertTrue(open(account))
        assertTrue(account.door is Door.In)
    }
}
