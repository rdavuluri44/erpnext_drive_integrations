package com.example.erp.app

import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.CrashReport
import com.example.erp.core.Door
import com.example.erp.core.KeyLoss
import com.example.erp.core.KeyState
import com.example.erp.core.LockNumbers
import com.example.erp.core.Outcome
import com.example.erp.core.OwnFace
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.SignIn
import com.example.erp.core.SignInConfig
import com.example.erp.core.SignInFailure
import com.example.erp.core.Tokens
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Welcome
import com.example.erp.face.FaceLine
import com.example.erp.face.OwnFaceKeep
import java.io.File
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
    private val eraserBefore = Account.eraser
    private val freeBefore = Account.freeBytes
    private val ownFaceClock = OwnFaceKeep.clock
    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneBefore = oneAccount.get(null)
    private var wall = START_MS
    private var running = 50_000L
    private val ping = "frappe.ping"
    private val callId = "req_0123456789abcdef"

    init {
        Account.reportsContact = "" // no reports' notice but where a test asks for it, whatever this build's private values
    }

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

        /** P396: the person's number as the server has it now, answered to a call that asks; null: a server without it. */
        @Volatile var access: String? = null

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

        /** How long [renewGate] holds at most, in seconds; then the renewal gets a 503 and no pair. */
        @Volatile var renewGateS = 5L

        /** Holds the answer to a ping until opened, to play a call that is still on its way. */
        @Volatile var pingGate: java.util.concurrent.CountDownLatch? = null

        /** Holds the answer to one function until opened, to play a call that is still on its way. */
        @Volatile var gate: Pair<String, java.util.concurrent.CountDownLatch>? = null

        /** How long [gate] holds at most, in seconds. */
        @Volatile var gateS = 5L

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

        /** P321: `bootstrap`'s `time_zone`. */
        @Volatile var zone = "Asia/Kolkata"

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
                        renewGate?.await(renewGateS, java.util.concurrent.TimeUnit.SECONDS) == false -> 503 to refused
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
            // A hold that ran out is a 503, never a usual answer: else a slow machine plays another story than the test's.
            if (method == "frappe.ping" && pingGate?.await(60, java.util.concurrent.TimeUnit.SECONDS) == false) return 503 to refused
            // A held call was accepted when it arrived; it is answered when the gate opens.
            val accepted = request.bearer in valid && (expires[request.bearer] ?: Long.MAX_VALUE) > clock()
            gate?.let { (held, latch) -> if (method.substringBefore('?') == held) { gateWaits.incrementAndGet(); latch.await(gateS, java.util.concurrent.TimeUnit.SECONDS) } }
            // Everything else needs a token the server still accepts.
            if (!accepted) return 401 to """{"exc_type": "AuthenticationError"${tokenCode?.let { ", \"code\": \"$it\"" }.orEmpty()}}"""
            scripted[method.substringBefore('?')]?.let { queue -> synchronized(queue) { queue.removeFirstOrNull() } }?.let { return it }
            return when (method) {
                SignIn.BOOTSTRAP -> if (boot != null) 200 to """{"message": $boot}""" else if (bootstrapStatus != 200) bootstrapStatus to """{"exc_type": "PermissionError"${bootstrapCode?.let { ", \"code\": \"$it\"" }.orEmpty()}}""" else 200 to """{"message": {"user": "$user", "full_name": "Person of $user", "manager": false,
                    "sites": [{"name": "SITE-1", "label": "Site A"}], "check_in_sites": [], "employee": null, "version": "0.2.0",
                    "contract": ${contract?.let { "\"$it\"" }}, "minimum_app_version": "$minimum", "decision_windows": ${TestWindows.JSON}${settings?.let { ", \"settings\": $it" }.orEmpty()}${serverNow?.let { ", \"server_now_utc\": \"${java.time.Instant.ofEpochMilli(it())}\"" }.orEmpty()}, "time_zone": "$zone"}}"""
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
                    if (status < 0) return@use // the whole request was read, and its answer is lost
                    val bytes = body.toByteArray()
                    val extra = refusalHeader?.takeIf { status == 401 }?.let { "$it\r\n" }.orEmpty() +
                        access?.takeIf { status == 200 && "X-Unformat-Access: 1" in request.head }?.let { "X-Unformat-Access: $it\r\n" }.orEmpty()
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
        const val CONTACT = "A Person, 00000 00000"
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

    /** Runs after a call left, before its answer is handed on, by its method; what it gives is the answer instead, null: the server's own. */
    @Volatile private var onTheWay: (String) -> Reply? = { null }

    /** Runs while a picture is on its way (cleanup 2.40). */
    @Volatile private var duringPicture: () -> Unit = {}

    /** P333: each test's own threads for calls, as many as the app's; idle ones end by themselves. */
    private fun pool(size: Int) = java.util.concurrent.ThreadPoolExecutor(size, size, 1, java.util.concurrent.TimeUnit.SECONDS, java.util.concurrent.LinkedBlockingQueue()) { r -> Thread(r).apply { isDaemon = true } }.apply { allowCoreThreadTimeOut(true) }
    private val calls = pool(4)
    private val first = pool(2)

    /** [limitMs]: every call's total time limit (b59) instead of the real ones; [renewWaitMs]: a call's wait for a renewal on its way. */
    private fun account(server: Pretend, version: String = "0.1.0", config: SignInConfig = server.config, tracer: Tracer = Tracer(), askAddress: (() -> String?)? = null, limitMs: Long? = null, renewWaitMs: Long = 25_000, mail: () -> MailLink = { MailLink.of(app) }) =
        Account(app, config, version, PhoneLock(app), tracer, wall = { wall }, running = { running }, askAddress = askAddress, boot = { boot }, autoTime = { autoTime }, renewWaitMs = renewWaitMs, busyPause = { busyPauses += it; onBusyPause(it) }, transport = { base, v ->
            object : HttpTransport(base, v, limit = { method, save -> com.example.erp.core.CallLimits.totalMs(method, save)?.let { limitMs ?: it } }, calls = calls, first = first) {
                override fun form(method: String, fields: String, trackingId: String, bearer: String?, streamed: Boolean): Reply =
                    tokenUnsafe?.takeIf { method == SignIn.TOKEN } ?: super.form(method, fields, trackingId, bearer, streamed)

                override fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean, start: Boolean, go: () -> Boolean): Reply =
                    if (callUnsafe(method, bearer)) Reply.Unsafe("SSLHandshakeException") else super.callAs(bearer, method, args, trackingId, read, start, go).let { onTheWay(method) ?: it }

                override fun fetch(bearer: String?, method: String, args: Map<String, String?>, part: java.io.File, size: Long, trackingId: String, progress: (Long) -> Unit, go: () -> Boolean, seen: (((String) -> String?, Long) -> Unit)?): Fetched =
                    if (callUnsafe(method, bearer)) Fetched.Unsafe(false) else super.fetch(bearer, method, args, part, size, trackingId, progress, go, seen)

                // Cleanup 2.40: a picture answered by the test itself; [duringPicture] runs while it is on its way.
                override fun picture(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, go: () -> Boolean, refused: (com.example.erp.core.Reply.Answer) -> Unit): ByteArray? =
                    duringPicture().let { "JPEG".toByteArray() }
            }
        }, mail = mail)

    private fun param(address: String, name: String) = address.substringAfter("?").split("&").first { it.startsWith("$name=") }.substringAfter("=")

    /** The person taps "Sign in", signs in in the browser, and the browser hands them back with a good code. */
    private fun signIn(account: Account, server: Pretend) {
        val address = account.begin()!!
        server.challenge = param(address, "code_challenge")
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))
        reportThreadDone()
    }

    /** A fingerprint match: the key is there and the app is open. */
    private fun open(account: Account): Boolean {
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
        Session.open(ByteArray(32) { 7 })
        return account.opened()
    }

    private fun signedInAndOpen(server: Pretend, tracer: Tracer = Tracer()): Account = account(server, tracer = tracer).also { signIn(it, server); open(it) }

    /**
     * P331: the sign-in's own report thread has ended. It asks for the app's one account, which these tests keep apart from
     * theirs: a late one made a second account, and with a sign-out's mark there that one wiped the phone in the middle of the test.
     */
    private fun reportThreadDone() = Thread.getAllStackTraces().keys.filter { it.name == "phone-report-start" }.forEach {
        it.join(10_000)
        assertFalse("the sign-in's report thread has ended", it.isAlive)
    }

    /**
     * The two background jobs that a start answer begins for a person with face work have ended, so each of their requests was
     * asked and answered: the phone's face check (PhoneFaces.contact), then the face files it begins (FaceFiles.start). Waited
     * for by the end of the jobs, not by their requests: how many they ask depends on whether the app opened before they ran.
     */
    private fun faceReadsDone(server: Pretend) {
        fun ended(job: String, of: Class<*>) {
            val line = of.getDeclaredField("worker").apply { isAccessible = true }.get(null) as java.util.concurrent.ExecutorService
            try {
                line.submit(Runnable {}).get(10, java.util.concurrent.TimeUnit.SECONDS) // one thread: its turn comes when what was begun before has ended
            } catch (e: java.util.concurrent.TimeoutException) {
                throw AssertionError("the sign-in's $job had not ended after 10 s; asked so far: ${server.asked}", e)
            }
        }
        // Twice: a check asked for while an earlier one runs is put in line by that one, perhaps behind the first turn.
        repeat(2) { ended("face check", com.example.erp.face.PhoneFaces::class.java) }
        ended("face files", com.example.erp.face.FaceFiles::class.java)
    }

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

    /** A busy computer never turns an exact number into "not counted"; [neverHeldUp] waits as the app does. */
    private val countWaitBefore = Account.countWaitMs.also { Account.countWaitMs = 60_000 }

    @After
    fun restore() {
        Account.countWaitMs = countWaitBefore
        DECISIONS.forget()
        Session.lock()
        SettingsInUse.now = settingsBefore
        forgetHrDraft()
        forgetTaskDraft()
        Account.afterWipeStep = {}
        Account.wipeStepFault = {}
        Safe.wipeFault = {}
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().clear().commit()
        Account.noteWritten = { _, run -> run() }
        Account.noteStuck = false
        Account.noteSaved = false
        Account.eraseReady = false
        Account.eraser = eraserBefore
        Account.freeBytes = freeBefore
        oneAccount.set(null, oneBefore)
        Account.reportsContact = BuildConfig.REPORTS_CONTACT
        OwnFaceKeep.set(app, null, null, null)
        OwnFaceKeep.removing = false
        OwnFaceKeep.notRemoved.value = null
        OwnFaceKeep.clock = ownFaceClock
        OwnFaceKeep.upAtAnswer = null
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

    /**
     * SD24 (P364) over the wire: a computer's change with a lost answer is not kept, not even said to be; sent again under
     * the same request ID it is the same body with the same signature, over exactly the fields shown.
     */
    @Test
    fun sd20_aComputersChangeIsNeverKeptAndGoesAgainWithItsOneSignature() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        val method = com.example.erp.core.AdminPhone.SETTING_SET
        val args = mapOf("page" to "app", "key" to "late_after", "value" to "20", "before" to "15", "reason" to "Traffic in the rains", "computer_request" to "abcDEF0123456789_-abcd", "request_id" to callId)
        server.scripted[method] = ArrayDeque(listOf(503 to "{}", 417 to """{"code": "signature_used"}"""))
        for (time in 1..2) {
            val lost = Saver(Tracer(), account.transport).save(callId, "Change a setting", method, args)
            assertFalse("never kept", lost.kept)
            assertTrue("nothing waits in the outbox", OutboxStore.of(app).waiting.isEmpty())
        }
        assertFalse(OutboxStore.of(app).keepDecision(method, args, callId, "eyJ1Ijoi.MEUCIQ"))
        val sent = server.requests.filter { it.path.endsWith(method) }
        assertEquals("no second try of the outbox's kind", 2, sent.size)
        assertEquals("the same body", 1, sent.map { it.body }.toSet().size)
        assertEquals("one signature", 1, sent.map { signedHeader(it)!! }.toSet().size)
        assertEquals(args.keys, org.json.JSONObject(sent[0].body).keys().asSequence().toSet())
        for ((name, value) in args) assertEquals(name, value, org.json.JSONObject(sent[0].body).getString(name))
    }

    /** SD17 with P311 (SD15): a payment (0 hours) answered `busy` is sent again online, but never kept, not even before the waits. */
    @Test
    fun sd17_aBusyPaymentIsTriedAgainButNeverKept() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val method = com.example.erp.core.OtherApprovals.DECIDE
        SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(mapOf(
            "hours" to mapOf("payments" to 0, "purchases" to 4, "other" to 24), "methods" to mapOf(method to "by_document"),
            "documents" to mapOf("Payment Entry" to "payments", "Purchase Order" to "purchases"), "by_document" to "by_document",
        ))
        try {
            armedNow()
            busyPauses.clear()
            val busy = 409 to """{"code": "busy"}"""
            server.scripted[method] = ArrayDeque(List(com.example.erp.core.SignedDecision.BUSY_TRIES + 1) { busy })
            val args = mapOf("doctype" to "Payment Entry", "name" to "PE-1", "action" to "Approve", "request_id" to callId)
            val said = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, args)
            assertEquals(com.example.erp.core.SignedDecision.BUSY_TRIES + 1, server.requests.count { it.path.endsWith(method) })
            assertFalse("never kept", said.kept)
            // Owner's review of P319: its own words, not the "needs signal" ones (signal is not the problem).
            assertEquals(com.example.erp.core.SignedDecision.BUSY_NOT_KEPT, said.sentence)
            assertEquals("Someone else is deciding this right now. Try again in a minute.", said.sentence)
            assertTrue("nothing waits in the outbox", OutboxStore.of(app).waiting.isEmpty())
        } finally {
            SettingsInUse.windows = TestWindows.ALL
        }
        Unit
    }

    /**
     * P333 review: [block] while four saves, stuck at the server, hold all 4 ordinary threads; they are still stuck after it.
     * A thread [block] adds to its list is joined once the saves are released, so nothing of it runs into the next test.
     */
    private fun besideFourStuckSaves(block: (Account, Pretend, MutableList<Thread>) -> Unit) = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val held = java.util.concurrent.CountDownLatch(1)
        server.gate = ping to held
        val stuck = (1..4).map { thread { account.transport.call(ping, emptyMap(), callId) } }
        val more = mutableListOf<Thread>()
        try {
            until("four saves are at the server") { server.gateWaits.get() == 4 }
            server.requests.clear()
            block(account, server, more)
            assertTrue("the saves are still stuck", stuck.all { it.isAlive })
        } finally {
            held.countDown()
            (stuck + more).forEach { it.join(5_000) }
        }
    }

    /**
     * P333 review: a decision's token is refused while four saves are stuck. The whole path (the decision, the start call
     * for the 401's code, the renewal, the decision again) runs on the 2 kept threads, so four transfers never push it
     * past its signature's life (120 s by default).
     */
    @Test
    fun aRefusedDecisionFinishesWhileFourSavesAreStuck() = besideFourStuckSaves { account, server, _ ->
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.valid.clear()
        val reply = account.transport.call(method, mapOf("name" to "PE-1", "action" to "Approve", "request_id" to callId), callId)
        assertEquals(200, (reply as Reply.Answer).status)
        assertEquals(listOf(method, SignIn.BOOTSTRAP, SignIn.TOKEN, method), server.asked)
    }

    /** P333 review: the start call, a sign-in's last step, reaches the server while four saves are stuck. */
    @Test
    fun aStartIsAskedWhileFourSavesAreStuck() = besideFourStuckSaves { account, server, more ->
        // Off this thread: after the answer the start goes on to ordinary calls, which wait for the saves.
        more += thread(isDaemon = true) { account.start() }
        val end = System.currentTimeMillis() + 2_000 // the saves are held for 5 s
        while (SignIn.BOOTSTRAP !in server.asked && System.currentTimeMillis() < end) Thread.sleep(10)
        assertEquals(listOf(SignIn.BOOTSTRAP), server.asked.take(1))
    }

    /** P311 (SD15): a kind with 0 hours (payments) is never kept; a lost answer and `signature_expired` say so in the phone's own words. */
    @Test
    fun sd15_aPaymentThatNeedsSignalIsNotKeptAndSaysSo() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val method = com.example.erp.core.OtherApprovals.DECIDE
        SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(mapOf(
            "hours" to mapOf("payments" to 0, "purchases" to 4, "other" to 24), "methods" to mapOf(method to "by_document"),
            "documents" to mapOf("Payment Entry" to "payments", "Purchase Order" to "purchases"), "by_document" to "by_document",
        ))
        try {
            armedNow()
            val args = mapOf("doctype" to "Payment Entry", "name" to "PE-1", "action" to "Approve", "request_id" to callId)
            server.scripted[method] = ArrayDeque(listOf(503 to "{}"))
            val lost = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, args)
            assertFalse("never kept", lost.kept)
            assertEquals(com.example.erp.core.SignedDecision.NOT_KEPT, lost.sentence)
            assertTrue("nothing waits in the outbox", OutboxStore.of(app).waiting.isEmpty())
            armedNow()
            server.scripted[method] = ArrayDeque(listOf(417 to """{"code": "signature_expired"}"""))
            val late = Saver(Tracer(), account.transport).save("req_0123456789abcde2", "Decide approval", method, args + ("request_id" to "req_0123456789abcde2"))
            assertEquals(com.example.erp.core.SignedDecision.SIGNAL_ONLY, late.sentence)
            // A purchase (4 hours) is kept as before.
            armedNow()
            server.scripted[method] = ArrayDeque(listOf(503 to "{}"))
            val purchase = Saver(Tracer(), account.transport).save("req_0123456789abcde3", "Decide approval", method, mapOf("doctype" to "Purchase Order", "name" to "PO-1", "action" to "Approve", "request_id" to "req_0123456789abcde3"))
            assertTrue(purchase.kept)
            assertEquals(4 * 3_600_000L, OutboxStore.of(app).waiting.single().limitMs)
            OutboxStore.of(app).forget()
        } finally {
            SettingsInUse.windows = TestWindows.ALL
        }
        Unit
    }

    private fun armedNow() {
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        DECISIONS.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), "Approve PE-1")
    }

    private fun signedHeader(r: Request) = r.head.lineSequence().firstOrNull { it.startsWith("X-Signed-Decision:") }?.substringAfter(":")?.trim()

    /** b137: the waits before a `busy` decision is sent again (none really waited). */
    private val busyPauses = mutableListOf<Long>()

    /** b137: what happens meanwhile, during a wait before a `busy` decision is sent again. */
    private var onBusyPause: (Long) -> Unit = {}

    /** SD17 (b137): online, `busy` is sent again by itself with the same ID and header, and its later answer stands. */
    @Test
    fun sd17_busyOnlineIsTriedAgainBySelfWithTheSameSignature() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        busyPauses.clear()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", 200 to """{"message": {"code": "done", "state": "Approved"}}"""))
        val result = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertEquals(com.example.erp.core.Outcome.SAVED, result.outcome)
        assertFalse(result.kept)
        val calls = server.requests.filter { it.path.endsWith(method) }
        assertEquals("sent twice, no button", 2, calls.size)
        assertEquals("the same header", signedHeader(calls[0]), signedHeader(calls[1]))
        assertEquals("the same body (and request ID)", calls[0].body, calls[1].body)
        assertEquals(listOf(com.example.erp.core.SignedDecision.BUSY_WAIT_MS), busyPauses)
        assertTrue(OutboxStore.of(app).waiting.isEmpty())
    }

    /**
     * SD17 (b137): still `busy` after the tries: kept (SD6); the outbox's resend meeting `busy` again keeps it (never
     * "Not accepted"), with the same ID and header, until it is carried out.
     */
    @Test
    fun sd17_busyAfterTheTriesGoesToTheOutboxAndStaysThere() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        busyPauses.clear()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val busy = 409 to """{"code": "busy"}"""
        server.scripted[method] = ArrayDeque(List(com.example.erp.core.SignedDecision.BUSY_TRIES + 1) { busy })
        val first = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertTrue("kept: it sends by itself", first.kept)
        assertEquals(com.example.erp.core.SignedDecision.KEPT, first.sentence)
        assertEquals(com.example.erp.core.SignedDecision.BUSY_TRIES + 1, server.requests.count { it.path.endsWith(method) })
        assertEquals(listOf(2_000L, 4_000L), busyPauses)
        val box = OutboxStore.of(app)
        val signed = box.decisionHeader(callId)!!
        DECISIONS.forget()
        val notReceived = 200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(List(10) { notReceived })
        server.scripted[method] = ArrayDeque(List(3) { busy } + listOf(200 to """{"message": {"code": "done", "state": "Approved"}}"""))
        // The outbox's own pass never waits: each busy answer keeps it for the next pass.
        repeat(5) { if (box.waiting.isNotEmpty()) box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {}) }
        assertTrue("never told Not accepted: ${box.told}", box.told.none { !it.ok })
        val calls = server.requests.filter { it.path.endsWith(method) }
        assertTrue("every resend with the same header", calls.all { signedHeader(it) == signed })
        assertTrue("and the same request ID", calls.all { org.json.JSONObject(it.body).getString("request_id") == callId })
        assertEquals(com.example.erp.core.SignedDecision.SENT, box.told.single().sentence)
        assertTrue(box.waiting.isEmpty())
        box.forget()
        Unit
    }

    /**
     * SD5, SD17, SD22: the outbox finishes the kept decision during the page's wait and its signature is forgotten; the
     * page's own next try still goes with the first signature: never unsigned, never with the fingerprint given meanwhile
     * for another question.
     */
    @Test
    fun sd17_aTryAfterTheOutboxFinishedKeepsItsOwnSignature() {
        for (method in listOf(com.example.erp.core.OtherApprovals.DECIDE, com.example.erp.core.AdminLists.BLOCK)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            armedNow()
            busyPauses.clear()
            val done = 200 to """{"message": {"code": "done"}}"""
            server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", done, done, done))
            server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""))
            val box = OutboxStore.of(app).also { it.phoneClock = { com.example.erp.core.ClockMark(START_MS, 50_000, 3) } } // a phone that knows its starts
            onBusyPause = {
                box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), now = { START_MS }, pause = {})
                assertTrue("finished by the outbox: ${box.told}", box.waiting.isEmpty())
                assertNull("and its signature forgotten", DECISIONS.made(callId))
                armedNow() // the person's next question
            }
            fun args(id: String) = mapOf("name" to "PE-1", "user" to "w@example.com", "reason" to "x", "request_id" to id)
            val result = try {
                Saver(Tracer(), account.transport).save(callId, "Decide", method, args(callId))
            } finally {
                onBusyPause = {}
            }
            assertEquals(method, com.example.erp.core.Outcome.SAVED, result.outcome)
            val sent = server.requests.filter { it.path.endsWith(method) }.map(::signedHeader)
            assertEquals("$method: the page, the outbox, the page", 3, sent.size)
            assertNotNull(method, sent[0])
            assertEquals("$method: one signature", setOf(sent[0]), sent.toSet())
            // The next question's fingerprint is still there for its own decision.
            val next = "req_" + "9".repeat(16)
            Saver(Tracer(), account.transport).save(next, "Decide", method, args(next))
            val header = signedHeader(server.requests.last { it.path.endsWith(method) })!!
            assertEquals(next, org.json.JSONObject(String(java.util.Base64.getUrlDecoder().decode(header.substringBeforeLast('.')))).getString("request_id"))
            box.forget()
            DECISIONS.forget()
            OutboxStoreTest.newStore()
        }
    }

    /** Opus b137 (1): `busy`, then `signature_used` on the retry: SD9's status check runs; not done: kept, never "Do it again". */
    @Test
    fun sd17_busyThenSignatureUsedGoesThroughTheStatusCheck() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        busyPauses.clear()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", 417 to """{"code": "signature_used"}"""))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": true, "state": "in_progress", "keep_days": 90}}"""))
        val result = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertTrue("kept: it sends by itself", result.kept)
        assertEquals(com.example.erp.core.SignedDecision.KEPT, result.sentence)
        assertEquals("the status was asked", 1, server.requests.count { it.path.contains(com.example.erp.core.Requests.STATUS) })
        assertEquals(2, server.requests.count { it.path.endsWith(method) })
        assertEquals(callId, OutboxStore.of(app).keptDecision(callId)?.id)
        OutboxStore.of(app).forget()
        // Done: the same call once more gives the first answer, and what this call kept goes.
        val other = "req_" + "2".repeat(16)
        armedNow()
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", 417 to """{"code": "signature_used"}""", 200 to """{"message": {"code": "done", "state": "Approved"}}"""))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": true, "state": "done", "keep_days": 90}}"""))
        val second = Saver(Tracer(), account.transport).save(other, "Decide approval", method, mapOf("name" to "PE-2", "request_id" to other))
        assertEquals(com.example.erp.core.Outcome.SAVED, second.outcome)
        assertFalse(second.kept)
        assertTrue(OutboxStore.of(app).waiting.isEmpty())
        Unit
    }

    /** Opus b137 (4): locked between the tries: nothing more is sent; what was kept before the wait stays for the next unlock. */
    @Test
    fun sd17_aLockBetweenTheTriesStopsTheRetryAndKeepsIt() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(List(3) { 409 to """{"code": "busy"}""" })
        onBusyPause = { Session.lock() }
        val result = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertTrue("said kept", result.kept)
        assertEquals("sent once, nothing while locked", 1, server.requests.count { it.path.endsWith(method) })
        onBusyPause = {}
        open(account)
        assertEquals("kept before the wait", callId, OutboxStore.of(app).keptDecision(callId)?.id)
        OutboxStore.of(app).forget()
        Unit
    }

    /** P319 with P331: signed out while a `busy` decision waits for its next try: not sent again, nothing written after the wipe. */
    @Test
    fun sd17_aSignOutBetweenTheTriesSendsNothingAndWritesNothingBack() = signOutBetweenTheTries { _, _ -> }

    /** The same, and someone is signed in again before the wait ends: the decision never goes under that sign-in (owner's review, 30 Nov). */
    @Test
    fun sd17_aDecisionThatWaitedNeverGoesUnderTheNextSignIn() = signOutBetweenTheTries { account, server ->
        signIn(account, server)
        open(account)
        assertTrue("the next one is in", account.door is Door.In)
    }

    private fun signOutBetweenTheTries(then: (Account, Pretend) -> Unit) = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val jobs = app.getSystemService(android.app.job.JobScheduler::class.java)
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", 200 to """{"message": {"code": "done", "state": "Approved"}}"""))
        busyPauses.clear()
        onBusyPause = {
            assertEquals("kept before the wait", callId, OutboxStore.of(app).keptDecision(callId)?.id)
            assertNotNull("with its reminder", jobs.getPendingJob(DecisionReminder.LATE_ID))
            account.signOut()
            assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
            then(account, server)
        }
        try {
            Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        } finally {
            onBusyPause = {}
        }
        assertEquals("one wait", 1, busyPauses.size)
        assertEquals("sent once, before the sign-out", 1, server.requests.count { it.path.endsWith(method) })
        assertFalse("nor asked about", server.requests.any { it.path.contains(com.example.erp.core.Requests.STATUS) })
        // Locked, nothing kept can be read: then the safe itself holds no outbox.
        if (Session.isOpen) assertTrue("the outbox stays empty", OutboxStore.of(app).waiting.isEmpty()) else assertNull("no outbox in the safe", Safe(app).sealed(OutboxStore.NAME))
        for (job in listOf(DecisionReminder.NETWORK_ID, DecisionReminder.LATE_ID, DecisionReminder.END_ID)) assertNull("no reminder", jobs.getPendingJob(job))
        assertEquals("nor its times", emptyMap<String, Any?>(), plain("decision-reminder"))
        OutboxStore.of(app).forget()
        Unit
    }

    /** A decision's try left and ends without a usable answer: no connection, or a busy server. */
    private val lostEnds = listOf(Reply.NoConnection("reset"), Reply.Answer(503), Reply.Answer(429))

    /**
     * P319 (Opus B1): the decision of [callId] is `busy` until its [last] try, which left; [meanwhile] happens before that
     * try ends as [end]. Then [after], with what the page was told.
     */
    private fun meanwhileOnTheWay(last: Int, end: Reply, meanwhile: (Account, Pretend) -> Unit, after: (Account, Pretend, SaveResult) -> Unit) = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(List(last - 1) { 409 to """{"code": "busy"}""" })
        var tries = 0
        onTheWay = { m ->
            if (m == method && ++tries == last) {
                meanwhile(account, server)
                end
            } else null
        }
        val said = try {
            Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        } finally {
            onTheWay = { null }
        }
        assertEquals("$end: its last try", last, tries)
        after(account, server, said)
        account.signOut() // the next case starts on an empty phone
        Unit
    }

    private fun nothingWaits(case: String, said: SaveResult) {
        assertTrue("$case: open, so the outbox can be read", Session.isOpen)
        assertEquals("$case: nothing kept", emptyList<String>(), OutboxStore.of(app).waiting.map { it.id })
        assertNull("$case: no reminder", app.getSystemService(android.app.job.JobScheduler::class.java).getPendingJob(DecisionReminder.LATE_ID))
        assertFalse("$case: nor said to be kept", said.kept)
    }

    /** P319 (Opus B1): signed out while a try is on its way, the next person (or the same one) in with a new key: never kept for them. */
    @Test
    fun sd6_aDecisionOnItsWayAtTheSignOutIsNeverKeptForTheNextSignIn() {
        for (next in listOf("b@example.com", "a@example.com")) for (last in 1..2) for (end in lostEnds) {
            meanwhileOnTheWay(last, end, { account, server ->
                account.signOut()
                server.user = next
                signIn(account, server)
                app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "the-next-locked-data-key").commit()
                Session.open(ByteArray(32) { 9 })
                assertTrue(account.opened())
                assertEquals(next, account.user)
            }) { _, server, said ->
                nothingWaits("$next, try $last, $end", said)
                assertEquals("only what left before", last, server.requests.count { it.path.endsWith(com.example.erp.core.OtherApprovals.DECIDE) })
            }
        }
    }

    /** P319 (Opus B1): the account switched off meanwhile: the outbox was erased, key and user stay; the decision does not come back. */
    @Test
    fun sd6_aDecisionOnItsWayAsTheAccountIsSwitchedOffIsNotKeptAgain() {
        for (last in 1..2) for (end in lostEnds) {
            meanwhileOnTheWay(last, end, { account, server ->
                server.valid.clear()
                server.tokenCode = "account_disabled"
                account.transport.call(ping, emptyMap(), "req_" + "5".repeat(16))
                assertFalse(account.door is Door.In)
            }) { _, _, said -> nothingWaits("try $last, $end", said) }
        }
    }

    /** P319 (Opus B1), the other way: the server only ended the sign-in: the decision is kept, and goes once the same person signs in again. */
    @Test
    fun sd6_aDecisionOnItsWayAsTheServerEndsTheSignInIsKeptAndSentAtTheNext() {
        val method = com.example.erp.core.OtherApprovals.DECIDE
        for (last in 1..2) for (end in lostEnds) {
            meanwhileOnTheWay(last, end, { account, server ->
                serverEndsIt(server, account)
                assertTrue(account.door is Door.Out)
            }) { account, server, said ->
                val box = OutboxStore.of(app)
                assertTrue("try $last, $end: said kept", said.kept)
                val header = box.decisionHeader(callId)
                assertNotNull("try $last, $end: kept", header)
                signIn(account, server)
                assertTrue(open(account))
                server.requests.clear()
                server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""))
                box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
                assertEquals("sent, with its own header", listOf(header), server.requests.filter { it.path.endsWith(method) }.map { signedHeader(it) })
                assertTrue(box.waiting.isEmpty())
            }
        }
    }

    /**
     * P319 (Opus B1): whether the decision may be kept is asked and the decision written under the lock a wipe holds from
     * its first step to its last, so no wipe fits between the two.
     */
    @Test
    fun sd6_keepingADecisionWaitsForTheLockOfTheWipe() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val answered = java.util.concurrent.CountDownLatch(1)
        onTheWay = { m -> if (m == method) Reply.NoConnection("reset").also { answered.countDown() } else null }
        val box = OutboxStore.of(app)
        val save = thread(start = false) { Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId)) }
        try {
            synchronized(account) {
                save.start()
                assertTrue(answered.await(10, java.util.concurrent.TimeUnit.SECONDS))
                save.join(500)
                assertTrue("it waits", save.isAlive)
                assertTrue("nothing written yet", box.waiting.isEmpty())
            }
            save.join(10_000)
            assertEquals("then kept", callId, box.waiting.single().id)
        } finally {
            onTheWay = { null }
            save.join(10_000)
            box.forget()
        }
        Unit
    }

    /**
     * P319 (Opus S2): the server ends the sign-in between the tries with a 401 that carries a code (here a header's): that is
     * about the sign-in, not the decision, so the kept decision and its reminder stay.
     */
    @Test
    fun sd17_a401WithACodeKeepsTheKeptDecision() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}"""))
        onBusyPause = {
            server.valid.clear()
            server.acceptsWhatItIssues = false
            server.refusalHeader = """WWW-Authenticate: Bearer error="invalid_token""""
        }
        val said = try {
            Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        } finally {
            onBusyPause = {}
        }
        assertTrue("the sign-in ended", account.door is Door.Out)
        assertTrue("said kept", said.kept)
        assertEquals("still kept", callId, OutboxStore.of(app).keptDecision(callId)?.id)
        assertNotNull("with its reminder", app.getSystemService(android.app.job.JobScheduler::class.java).getPendingJob(DecisionReminder.LATE_ID))
        OutboxStore.of(app).forget()
        Unit
    }

    /** The same with `account_disabled`: the unsent work goes, the kept decision too, and nothing says it is kept. */
    @Test
    fun sd17_a401OfAnAccountSwitchedOffStillErasesTheKeptDecision() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}"""))
        onBusyPause = {
            assertEquals("kept before the wait", callId, OutboxStore.of(app).keptDecision(callId)?.id)
            server.valid.clear()
            server.tokenCode = "account_disabled"
        }
        val said = try {
            Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        } finally {
            onBusyPause = {}
        }
        nothingWaits("account_disabled", said)
    }

    /** Opus b137 recheck: after `busy`, an answer not final by the outbox's rule (unsafe, a gateway's code-less 403) leaves it kept. */
    @Test
    fun sd17_busyThenAnAnswerThatIsNotFinalStaysKept() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val box = OutboxStore.of(app)
        // Busy, then the connection is not safe: nothing was decided, the kept decision stays.
        armedNow()
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}"""))
        onBusyPause = { callUnsafe = { m, _ -> m == method } }
        Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertEquals("unsafe: still kept", callId, box.keptDecision(callId)?.id)
        callUnsafe = { _, _ -> false }
        box.forget()
        // Busy, then a gateway's 403 with no code: not final either, kept and said so.
        val other = "req_" + "3".repeat(16)
        armedNow()
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", 403 to "{}"))
        onBusyPause = {}
        val result = Saver(Tracer(), account.transport).save(other, "Decide approval", method, mapOf("name" to "PE-2", "request_id" to other))
        assertTrue("said kept", result.kept)
        assertEquals("a code-less 403: still kept", other, box.keptDecision(other)?.id)
        // A coded refusal is final: what the call kept goes.
        box.forget()
        val third = "req_" + "4".repeat(16)
        armedNow()
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", 403 to """{"code": "not_allowed"}"""))
        Saver(Tracer(), account.transport).save(third, "Decide approval", method, mapOf("name" to "PE-3", "request_id" to third))
        assertNull("final: gone", box.keptDecision(third))
        box.forget()
        Unit
    }

    /** Coordinator, P319 review: the outbox's pass sends a busy item without the inline tries' waits and keeps it for the next pass. */
    @Test
    fun sd17_theOutboxPassNeverWaitsOnBusyAndKeepsBoth() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val busy = 409 to """{"code": "busy"}"""
        val box = OutboxStore.of(app)
        val second = "req_0123456789abcde2"
        for (id in listOf(callId, second)) {
            armedNow()
            server.scripted[method] = ArrayDeque(List(com.example.erp.core.SignedDecision.BUSY_TRIES + 1) { busy })
            assertTrue(Saver(Tracer(), account.transport).save(id, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to id)).kept)
        }
        DECISIONS.forget()
        busyPauses.clear()
        val before = server.requests.count { it.path.endsWith(method) }
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(List(10) { 200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}""" })
        server.scripted[method] = ArrayDeque(List(10) { busy })
        box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        assertEquals("no waits in the outbox's pass", emptyList<Long>(), busyPauses)
        // Once per round of the pass (OutboxStore.ROUNDS, 3; spread by the pass's own pause, as `in_progress`), never inline.
        assertEquals("each sent once per round, no inline tries", 2 * 3, server.requests.count { it.path.endsWith(method) } - before)
        assertEquals("both stay kept", setOf(callId, second), box.waiting.map { it.id }.toSet())
        assertTrue("never told Not accepted: ${box.told}", box.told.none { !it.ok })
        box.forget()
        Unit
    }

    /**
     * Opus b137 (5): kept before the first wait; the outbox sends it meanwhile (the app's pass) and the retry sends it
     * again: the server does one request ID once, the kept item goes, both sends carry the same ID and header.
     */
    @Test
    fun sd17_theOutboxSendingDuringTheWaitIsHarmless() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val done = 200 to """{"message": {"code": "done", "state": "Approved"}}"""
        server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", done, done))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(List(5) { 200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}""" })
        val box = OutboxStore.of(app)
        var keptDuringWait: String? = null
        onBusyPause = {
            keptDuringWait = box.decisionHeader(callId)
            box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        }
        val result = Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        assertEquals(com.example.erp.core.Outcome.SAVED, result.outcome)
        assertNotNull("kept before the wait", keptDuringWait)
        val calls = server.requests.filter { it.path.endsWith(method) }
        assertEquals(3, calls.size)
        assertTrue("one request ID", calls.all { org.json.JSONObject(it.body).getString("request_id") == callId })
        assertTrue("one header", calls.all { signedHeader(it) == keptDuringWait })
        assertTrue("nothing left", box.waiting.isEmpty())
        assertTrue("never told Not accepted: ${box.told}", box.told.none { !it.ok })
        box.forget()
        Unit
    }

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

    /** SD21, SD22: an admin change without an answer, through the real connection: its words, its name, and whether it left the phone. */
    @Test
    fun sd22_anAdminChangeKnowsWhetherItLeftThePhone() {
        val method = com.example.erp.core.AdminLists.BLOCK
        val words = "No answer yet. This must reach the company system within 2 minutes. When there is a connection, open this again and look before you do it again."
        fun block(account: Account, id: String) = Saver(Tracer(), account.transport).save(id, "Block this person now", method, mapOf("user" to "w@example.com", "reason" to "x", "request_id" to id))
        OutboxStoreTest.newStore()
        val server = Pretend()
        val account = signedInAndOpen(server)
        val box = OutboxStore.of(app)
        try {
            server.scripted[method] = ArrayDeque(listOf(503 to "{}"))
            armedNow()
            val busy = "req_" + "a".repeat(16)
            assertEquals(words, block(account, busy).sentence)
            val first = box.keptDecision(busy)!!
            assertEquals("Approve PE-1", first.about)
            assertFalse("an answer came: it had left", first.unsent)
            // The server is gone: the connection is refused, so nothing leaves.
            server.close()
            armedNow()
            val never = "req_" + "b".repeat(16)
            assertEquals(words, block(account, never).sentence)
            assertTrue(box.keptDecision(never)!!.unsent)
        } finally {
            server.close()
            box.forget()
        }
    }

    /**
     * SD22 (security review B1): a change kept as "never left the phone", then sent from its own page under the same ID:
     * its answer lost, answered, or the app stopped in the middle. Its time over without a connection, it is asked about
     * later and never called "not made".
     */
    @Test
    fun sd22_aPagesSendWhoseAnswerIsLost_isNeverCalledNotMade() = pageSendCountsAsLeft("lost")

    @Test
    fun sd22_aPagesSendThatWasAnswered_isNeverCalledNotMade() = pageSendCountsAsLeft("answered")

    @Test
    fun sd22_aPagesSendStoppedHalfway_isNeverCalledNotMade() = pageSendCountsAsLeft("stopped")

    private fun pageSendCountsAsLeft(how: String) {
        val method = com.example.erp.core.AdminLists.BLOCK
        Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            var clock = com.example.erp.core.ClockMark(START_MS, 50_000, 3)
            fun box() = OutboxStore.of(app).also { it.user = { "a@example.com" }; it.phoneClock = { clock } }
            val id = "req_" + how.padEnd(16, '0')
            val args = mapOf("user" to "w@example.com", "reason" to "x", "request_id" to id)
            assertTrue(how, box().keepDecision(method, args, id, "kept.signature", mark = clock, unsent = true))
            val gate = java.util.concurrent.CountDownLatch(1)
            if (how == "lost") server.scripted[method] = ArrayDeque(listOf(-1 to ""))
            if (how == "stopped") server.gate = method to gate
            val send = thread { account.transport.call(method, args, id) }
            if (how == "stopped") {
                while (server.gateWaits.get() == 0 && send.isAlive) Thread.sleep(10)
                OutboxStoreTest.newStore() // the process ends here: only what the safe holds is left
            } else send.join()
            assertEquals("$how: the server had it", "kept.signature", signedHeader(server.requests.first { it.path.endsWith(method) }))
            clock = clock.copy(wallMs = clock.wallMs + 120_000, sinceBootMs = clock.sinceBootMs + 120_000)
            val offline = com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("no signal") }
            box().flush(offline, offline, Tracer(), now = { clock.wallMs }, pause = {})
            assertEquals(how, emptyList<String>(), box().told.map { it.sentence })
            assertEquals(how, listOf(id), box().waiting.map { it.id })
            gate.countDown()
            send.join()
            box().forget()
            OutboxStoreTest.newStore()
        }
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
        // last word, yes or no. P321: the site's time zone name, for the closed app's check.
        assertEquals(setOf("user", "name", "lock-away-minutes", "lock-misses", "lock-offline-hours", "key-unused-days", "last-used", "last-used-phone-clock", "last-used-since-boot", "last-used-boot",
            "last-answer-server", "last-answer-phone-clock", "last-answer-since-boot", "last-answer-boot", "last-answer-time-zone", "signout-on-unauthorized-client"), plain(Account.FILE).keys)
        assertNull("the app itself is shown", screen(KeyState.PRESENT, true, account))
        // A locked app has no token: nothing is sent.
        Session.lock()
        val before = server.requests.size
        assertEquals(Reply.Answer(401), account.transport.call(ping, emptyMap(), callId))
        assertEquals(before, server.requests.size)
    }

    /**
     * P321: the times kept with the last list count in the site's own zone: a start answer naming another zone makes them
     * unknown (a later alert then rings); the marks stay. A sign-out takes the zone.
     */
    @Test
    fun p321_anotherSiteZoneForgetsTheKeptTimes() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val (one, two) = listOf("%032x".format(1), "%032x".format(2))
        app.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().putStringSet("listed", setOf("$one=1000", two)).commit()
        account.start()
        assertEquals("the same zone: kept", setOf("$one=1000", two), plain("alerts")["listed"])
        server.zone = "Asia/Dubai"
        account.start()
        assertEquals(setOf(one, two), plain("alerts")["listed"])
        assertEquals(java.time.ZoneId.of("Asia/Dubai"), account.siteZone())
        account.signOut(null)
        assertFalse(plain(Account.FILE).containsKey(Account.SITE_ZONE))
        assertNull(account.siteZone())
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
            val maps = keptSiteMap()
            server.requests.clear()
            server.valid.clear()
            server.renewStatus = 401
            server.renewCode = code
            account.reader.call(ping, emptyMap(), callId)
            assertFalse("$code: the kept site maps go (P298)", maps.exists())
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
            val chipBefore = SendSafe.chip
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
                // The chip as it was before, also when the wipe throws.
                try {
                    SendSafe.wipe(app)
                } finally {
                    SendSafe.chip = chipBefore
                }
            }
        }
    }

    /** BG-1: `account_disabled` takes the whole second safe, the token and the copies. */
    @Test
    fun bg1AccountDisabledTakesTheSecondSafe() = Pretend().use { server ->
        val chipBefore = SendSafe.chip
        SendSafe.chip = PlayedChip()
        try {
            switchedOff(server) { account ->
                seedSecondSafe()
                val maps = keptSiteMap()
                server.valid.clear()
                server.tokenCode = "account_disabled"
                account.reader.call(ping, emptyMap(), callId)
                assertFalse("the second safe is empty", SendSafe.has(app, SendSafe.TOKEN) || SendSafe.has(app, SendSafe.ITEMS))
                assertFalse("P298: the kept site maps go", maps.exists())
            }
        } finally {
            // The chip as it was before, also when the wipe throws.
            try {
                SendSafe.wipe(app)
            } finally {
                SendSafe.chip = chipBefore
            }
        }
    }

    /** P298 (Opus review of fd78b039): a kept site map, its info and an open copy, as the draw page leaves them. */
    private fun keptSiteMap() = ServerSiteMaps.dir(app).also { folder ->
        java.io.File(folder, "open").mkdirs()
        java.io.File(folder, "a.map").writeText("sealed")
        java.io.File(folder, "a.info").writeText("sealed")
        java.io.File(folder, "open/x.pmtiles").writeText("plain")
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
            // P319 (S1): a decision kept with its reminder; the sign-in ends, the decision stays, so its reminder does too.
            val decision = "req-p319-000000001"
            assertTrue(OutboxStore.of(app).keepDecision(com.example.erp.core.OtherApprovals.DECIDE, mapOf("doctype" to "Leave Application", "name" to "LA-1", "action" to "Approve", "request_id" to decision), decision, "eyJ1Ijoi.MEUCIQ"))
            assertTrue(keepTeamMark())
            PhoneReportsTest.seed(app)
            server.valid.clear()
            server.acceptsWhatItIssues = false
            server.tokenCode = "refresh_reused"
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertEquals(Door.Out(SignInFailure.REUSED.sentence), account.door)
            assertFalse("P331: a server's ending code takes the unsent phone reports", PhoneReportsTest.anyHeld(app))
            assertFalse("the downloaded faces go", faces.exists())
            assertNotNull("the unsent work stays", Safe(app).sealed(OutboxStore.NAME))
            val jobs = app.getSystemService(android.app.job.JobScheduler::class.java)
            assertNotNull("and the reminder of its decision", jobs.getPendingJob(DecisionReminder.LATE_ID))
            // The withdrawal, never the sign-out's FaceKit.forget: the team's unsent marks survive a safety sign-out.
            assertTrue("the team's unsent marks stay", com.example.erp.face.TeamMarks.anyWaiting(app))
        } finally {
            DecisionReminder.cancel(app)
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

    /**
     * b59 review SF3 (c): sign-out during a renewal with a call waiting: nothing is sent, kept or handed out. The renewal is
     * held until the sign-out is over, however slow the computer (5 s was not always enough: then the server gave no pair and
     * there was nothing to end); a sign-out that waited for the renewal would find no pair ended here either.
     */
    @Test
    fun aSignOutDuringARenewalWithACallWaitingKeepsNothing() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.renewGateS = 60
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
        until("A's call is on its way", 30_000) { ping in server.asked }
        // While A's call is on its way, A signs out and B signs in: the server now accepts only B's token.
        account.signOut(null)
        server.user = "b@example.com"
        signIn(account, server)
        assertEquals("b@example.com", person(account.door))
        server.pingGate = null
        gate.countDown() // A's call is answered 401
        call.join(30_000)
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

    /**
     * b121 (Samsung, 16 Dec): a key made for another person wipes the earlier person's data, and signs them out too: the
     * door is Out, so the sign-up's screens (the key being made) are in front, never the app's screens on a door left
     * "In" for nobody (Cockpit "signed out" beside This phone naming the earlier person). The same person, in another
     * case, is not wiped.
     */
    @Test
    fun b121_aKeyForAnotherPersonSignsTheEarlierPersonOut() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        account.forgetEarlier("A@Example.com")
        assertEquals("the same person stays", "a@example.com", person(account.door))
        assertEquals("a@example.com", account.user)
        account.forgetEarlier("someone-else")
        assertTrue("signed out, not a door left In", account.door is Door.Out)
        assertNull(account.user)
        assertEquals("the sign-up's screens are in front of the app's", Welcome.NeedsSignIn(), screen(KeyState.NONE, open = true, account))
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
        app.getSharedPreferences("display", Context.MODE_PRIVATE).edit().putBoolean("outdoor-forced", true).putString(TEXT_SIZE_KEY, TextSize.LARGER.name).commit()
        BatteryAsk(app).apply { ask { true }; card(true) }
        AlertAsk(app).button {}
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
        assertEquals("the phone's own Outdoor switch, text size (P317), battery questions (P334) and alerts questions (P382) stay", mapOf("outdoor-forced" to true, TEXT_SIZE_KEY to "LARGER", BatteryAsk.ASKED to true, BatteryAsk.CARD_DONE to true, AlertAsk.PAGE_DONE to true, AlertAsk.BUTTON_ASKED to true), plain("display"))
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

    /** P353: the registration's answer says alerts wait for a retry (a count): the open app reads its Inbox again; none waiting, nothing. */
    @Test
    fun alertsWaitingSendsAtRegistrationRefreshTheInbox() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        var refreshed = 0
        account.onSendsWaiting = { refreshed++ }
        server.scripted[SignIn.REGISTER_PHONE] = ArrayDeque(listOf(200 to """{"message": {"ok": true, "waiting": 0}}"""))
        account.alertsAt("delivery-address-1")
        assertEquals("nothing waits: the Inbox is not read again", 0, refreshed)
        server.scripted[SignIn.REGISTER_PHONE] = ArrayDeque(listOf(200 to """{"message": {"ok": true, "waiting": 2}}"""))
        account.alertsAt("delivery-address-2")
        assertEquals("alerts wait: the Inbox is read again, once", 1, refreshed)
        server.scripted[SignIn.REGISTER_PHONE] = ArrayDeque(listOf(200 to """{"message": {"ok": true}}"""))
        account.alertsAt("delivery-address-3")
        assertEquals("an older server without the count: nothing", 1, refreshed)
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
        assertEquals("P321: the zone `seq` is counted in", java.time.ZoneId.of("Asia/Kolkata"), account.siteZone())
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

    /** P384, item 18 of the wipe, and U37: a left-over goes with a start answer that offers nothing, and everything at sign-out. */
    @Test
    fun updateALeftOverGoesWithoutAnOfferAndEverythingOfItAtSignOut() = Pretend().use { server ->
        val left = java.io.File(app.noBackupFilesDir, "update/${"a".repeat(64)}.apk")
        fun leave() { left.parentFile!!.mkdirs(); left.writeText("part") }
        leave()
        val account = signedInAndOpen(server)
        until("the left-over is gone") { account.door is Door.In && !left.parentFile!!.exists() }
        leave()
        displaySettings(app).edit().putString("update-wanted", "a".repeat(64)).putBoolean(AppUpdate.DONE, true).putLong(UpdateDesk.LATER, 5).putString("update-refused", "${"a".repeat(64)} OTHER_KEY 35").commit()
        account.signOut()
        assertFalse(left.parentFile!!.exists())
        for (entry in listOf("update-wanted", AppUpdate.DONE, UpdateDesk.LATER, "update-refused")) assertFalse(entry, displaySettings(app).contains(entry))
    }

    /** U40: what the company system names now; without an answer the last one stays, and it is said that none came. */
    @Test
    fun updateTheReleaseIsAskedForAgain() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        fun names(sum: String) { server.boot = """{"user": "a@example.com", "minimum_app_version": "0.0.0", "latest_app_version": "0.2.0", "latest_app_sha256": "$sum"}""" }
        names("a".repeat(64))
        // The pretend server is not encrypted, so no release is offered from it (U4): only that there is a new answer is looked at.
        val before = account.update
        assertTrue(account.askUpdate())
        assertTrue("a new answer, though it says the same", before !== account.update)
        val last = account.update
        server.boot = null
        server.bootstrapStatus = 503
        assertFalse("no answer", account.askUpdate())
        assertTrue(last === account.update)
        server.bootstrapStatus = 200
        val asked = server.asked.size
        Session.lock()
        assertTrue("locked: the last one is all there is", account.askUpdate())
        assertEquals("and nothing is asked", asked, server.asked.size)
    }

    /**
     * U39: the private network's hold (PN20) and the update. A signed-in phone that has not joined: its calls are held, and
     * only the update's file is asked for, with no token (PN25). On the page "Update the app" nobody counts as signed in.
     */
    @Test
    fun updateTheHoldOfThePrivateNetworkLetsOnlyTheFilePass() = Pretend().use { server ->
        val phone = object : UpdatePhone by RealPhone {
            override fun mayInstall(app: Context) = true
            override fun abandon(app: Context) = Unit
            override fun free(dir: File) = Long.MAX_VALUE
            override fun metered(context: Context) = false
        }
        val waits = mutableListOf<Long>()
        fun load() = AppUpdate.run(app, HttpTransport(server.base, route = { null }), com.example.erp.core.UpdateOffer("0.2.0", "a".repeat(64)), UnsentWork({ 0 }, {}, { false }), phone = phone, pause = { waits += it })
        fun loads() = server.requests.count { it.path == com.example.erp.core.SelfUpdate.PATH }
        server.settings = """{"private_network": "yes", "private_network_fallback": "no"}"""
        val account = signedInAndOpen(server)
        AppUpdate.stopped = false
        PrivateLink.server = "127.0.0.1"
        PrivateLink.signedIn = { account.signedIn }
        try {
            account.start()
            assertTrue("${account.door}", account.door is Door.In)
            val before = server.requests.size
            val http = HttpTransport(server.base, route = { null }) { "token-abc" }
            assertTrue("a call is held", http.call(ping, emptyMap(), callId) is com.example.erp.core.Reply.NoConnection)
            assertEquals("held: nothing was sent", before, server.requests.size)
            load()
            assertEquals("only the file is asked for", listOf(com.example.erp.core.SelfUpdate.PATH), server.requests.drop(before).map { it.path })
            assertEquals("without a token", null, server.requests.last().bearer)
            assertTrue("and no waiting for a signal: $waits", waits.isEmpty())
            server.minimum = "0.2.0"
            account.start()
            assertTrue("${account.door}", account.door is Door.Update)
            load()
            assertEquals("a required update is asked for", 2, loads())
        } finally {
            PrivateLink.server = null
            PrivateLink.signedIn = { true }
            PrivateLink.keep(app, false)
            AppUpdate.forget(app)
        }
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

    private fun until(what: String, ms: Long = 5_000, check: () -> Boolean) {
        val end = System.currentTimeMillis() + ms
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
        server.gateS = 30 // a slow computer: the held registration never goes by itself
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
        PhoneReportsTest.seed(app)
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start()
        assertFalse("P331: the unsent phone reports go", PhoneReportsTest.anyHeld(app))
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
        val maps = keptSiteMap()
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start()
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        mailGone()
        assertFalse("P298: the kept site maps go on `no_access` too", maps.exists())
    }

    /** Mail as a mail sign-in leaves it, and what the sign-in service and the mail server are asked afterwards. */
    private fun mailLink(asked: MutableList<String>) = MailLink(
        app, com.example.erp.core.MailSignInConfig("https:" + "//sso.example.com", "office-mail", "erp.example.com", "/mail-signed-in", "https:" + "//mail.example.com/jmap"),
        object : HttpTransport("https:" + "//mail.example.com", signIn = "https:" + "//sso.example.com") {
            override fun signInForm(path: String, fields: String): Reply = Reply.Answer(200).also { asked += "$path $fields" }
            override fun mail(address: String, json: Map<String, Any?>?, bearer: String): com.example.erp.core.MailReply = com.example.erp.core.MailReply.Answer(503, null).also { asked += "mail server" }
        }, { running }, { "a@example.com" }, { wall },
    )

    private fun mailPair() = assertTrue(Safe(app, Safe.MAIL).put(MailLink.TOKENS, com.example.erp.core.Tokens("mail-access", "mail-refresh", wall + 86_400_000).sealed()))

    /** P392 (C5): any ending by the server revokes mail's renewal at the sign-in service too, after mail left the phone. */
    @Test
    fun p392_theServersEndingRevokesTheMailSignIn() {
        for ((status, code) in listOf(401 to "account_disabled", 403 to "no_access", 401 to null)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val asked = CopyOnWriteArrayList<String>()
            val account = account(server, mail = { mailLink(asked) }).also { signIn(it, server); open(it) }
            mailPair()
            if (status == 403) {
                server.bootstrapStatus = 403
                server.bootstrapCode = code
                account.start()
            } else {
                server.valid.clear()
                server.tokenCode = code
                server.renewStatus = 400
                account.reader.call(ping, emptyMap(), callId)
            }
            mailGone()
            // The start answer of the opening may have asked the mail server meanwhile (no mailbox): only the revoking counts here.
            fun revoked() = asked.filter { it.startsWith(com.example.erp.core.MailSignIn.REVOKE + " ") }
            until("$code: the renewal is revoked") { revoked().isNotEmpty() }
            assertTrue("$code", revoked().single().let { "token=mail-refresh" in it && "office-mail" in it })
        }
    }

    /** P392: a start answer without a mailbox has the mail server asked; its failure takes nothing, and with a mailbox or no pair nothing is asked. */
    @Test
    fun p392_aStartAnswerWithoutAMailboxAsksTheMailServerOnlyWhereMailIsKept(): Unit = Pretend().use { server ->
        val asked = CopyOnWriteArrayList<String>()
        val account = account(server, mail = { mailLink(asked) }).also { signIn(it, server); open(it) }
        account.start()
        Thread.sleep(200)
        assertEquals("no pair: nothing to ask about", emptyList<String>(), asked.toList())
        mailPair()
        server.boot = serverBoot("a@example.com", hr = false, sites = "[]").dropLast(1) + ", \"has_mailbox\": true, \"mailboxes\": [\"a@example.com\"]}"
        account.start()
        Thread.sleep(200)
        assertEquals("a mailbox: nothing to ask about", emptyList<String>(), asked.toList())
        server.boot = null
        account.start()
        until("asked") { asked.isNotEmpty() }
        assertEquals(listOf("mail server"), asked.toList())
        assertNotNull("a failure is no answer: mail stays", Safe(app, Safe.MAIL).get(MailLink.TOKENS))
        MailLink.wipe(app)
    }

    /** P392, the owner's rule on a block: ERP, Chat and Mail end together; the unsent work stays, sealed. */
    @Test
    fun aBlockEndsAllThreeAndKeepsTheUnsentWork() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val chat = chatHeld()
        mailKept()
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
        val round = SignInJar().held()
        server.valid.clear()
        server.renewStatus = 401
        server.renewCode = "sign_in_ended"
        account.reader.call(ping, emptyMap(), callId)
        assertEquals(Door.Out(SignIn.ENDING_CODES.getValue("sign_in_ended").sentence), account.door)
        assertNull(stored(Account.TOKENS))
        chatGone(chat)
        mailGone()
        assertTrue("a chat or mail sign-in under way ends too", round.over)
        assertNotNull("the unsent work stays", Safe(app).sealed(OutboxStore.NAME))
    }

    private fun bootWithChatName(name: String?) = serverBoot("a@example.com", hr = false, sites = "[]").dropLast(1) + ", \"chat_name\": ${name?.let { "\"$it\"" }}}"

    /** P392: the server says the chat name is empty: chat goes from this phone, and nothing else does. */
    @Test
    fun aChatNameTakenAwayWipesChatOnly() {
        for (empty in listOf(null, " ")) Pretend().use { server ->
            OutboxStoreTest.newStore()
            server.boot = bootWithChatName("name")
            val account = signedInAndOpen(server)
            account.start()
            val chat = chatHeld()
            mailKept()
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            account.start()
            assertTrue("the name is still there", chat.exists())
            val before = stored(Account.TOKENS)
            server.boot = bootWithChatName(empty)
            account.start()
            chatGone(chat)
            assertTrue("signed in as before", account.door is Door.In)
            assertEquals(before, stored(Account.TOKENS))
            assertNotNull("mail stays", plain(Safe.MAIL)[MailLink.TOKENS])
            assertNotNull("the unsent work stays", Safe(app).sealed(OutboxStore.NAME))
            // The kept answer says it again at the next unlock: only the server's own word counts, so chat signed in since stays.
            val again = chatHeld()
            Session.lock()
            open(account)
            assertTrue(again.exists())
            ChatStore.forget(app)
            MailLink.wipe(app)
        }
    }

    /** P392: "not known" is never "taken away": a server without the field, a failure, a page, no signal. */
    @Test
    fun aMissingChatNameFieldOrNoAnswerWipesNothing() = Pretend().use { server ->
        server.boot = bootWithChatName("name")
        val account = signedInAndOpen(server)
        account.start()
        val chat = chatHeld()
        server.boot = null // the field is not sent at all
        account.start()
        assertTrue("no such field", chat.exists())
        for (status in listOf(403, 429, 500, 502)) {
            server.bootstrapStatus = status
            account.start()
            assertTrue("$status", chat.exists())
        }
        server.bootstrapStatus = 200
        onTheWay = { method -> Reply.NoConnection("no signal").takeIf { method == SignIn.BOOTSTRAP } }
        account.start()
        assertTrue("no signal", chat.exists())
        assertEquals("a chat session", stored(ChatStore.SESSION))
        ChatStore.forget(app)
        Unit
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
            PhoneReportsTest.seed(app)
            server.valid.clear()
            server.tokenCode = "account_disabled"
            server.requests.clear()
            // A read (GET), as the start answer is: a POST's 401 comes without its body through the platform's connection.
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
            assertEquals(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(1)), account.door)
            assertTrue("no renewal was asked", server.requests.none { it.path.endsWith(SignIn.TOKEN) })
            assertFalse("the downloaded faces go", faces.exists())
            assertFalse("P331: the unsent phone reports go", PhoneReportsTest.anyHeld(app))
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

    /** P370 row 7 (the owner, 23 Dec 2026): switched off, and the outbox cannot be read: it goes all the same, the team's waiting marks with it, and the person is told. */
    @Test
    fun p370_row7_switchedOffErasesWorkThatCannotBeReadToo() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        com.example.erp.face.TeamMarks.wipe(app)
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(keepTeamMark())
        assertTrue(Safe(app).put(OutboxStore.NAME, "not an outbox"))
        server.valid.clear()
        server.tokenCode = "account_disabled"
        assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertNull("the outbox goes", Safe(app).sealed(OutboxStore.NAME))
        assertFalse("the marks with the workers' photos go", com.example.erp.face.TeamMarks.anyWaiting(app))
        assertFalse("nothing is left due", eraseDue())
        assertEquals(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(com.example.erp.core.Outbox.UNCOUNTED)), account.door)
    }

    /** P370 row 7: `no_access` at a start while the app is open. */
    @Test
    fun p370_row7_noAccessAtAStartErasesWorkThatCannotBeReadToo() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        com.example.erp.face.TeamMarks.wipe(app)
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(keepTeamMark())
        assertTrue(Safe(app).put(OutboxStore.NAME, "not an outbox"))
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start()
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(com.example.erp.core.Outbox.UNCOUNTED), retry = false), account.door)
        assertNull("the outbox goes", Safe(app).sealed(OutboxStore.NAME))
        assertFalse("the marks with the workers' photos go", com.example.erp.face.TeamMarks.anyWaiting(app))
        assertFalse("nothing is left due", eraseDue())
    }

    /** P370 row 7: an erase left due by a deactivation found while locked (the mark is set by hand here): nothing goes while locked, all of it at the next opening. */
    @Test
    fun p370_row7_anEraseDueWhileLockedTakesWorkThatCannotBeReadAtTheNextOpening() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        com.example.erp.face.TeamMarks.wipe(app)
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(keepTeamMark())
        assertTrue(Safe(app).put(OutboxStore.NAME, "not an outbox"))
        val prefs = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        prefs.edit().putBoolean("outbox-erase-due", true).commit()
        Session.lock()
        assertNull("locked: nothing goes", OutboxStore.of(app).forget())
        assertTrue(com.example.erp.face.TeamMarks.anyWaiting(app))
        Session.open(ByteArray(32) { 7 })
        account.opened()
        assertNull(Safe(app).sealed(OutboxStore.NAME))
        assertFalse(com.example.erp.face.TeamMarks.anyWaiting(app))
        assertFalse(eraseDue())
    }

    private val keptWalk = """{"label":"Site B","points":[[1,2,3,"t"]],"signed":null}"""
    private val keptLeave = """{"request_id":"req-leave-0000000001","leave_type":"Casual Leave","from_date":"2026-12-28","to_date":"2026-12-29"}"""

    /** As MainActivity gives the walk's and the leave request's pages their writes. */
    private fun kept(account: Account, name: String, text: String) = account.whileIn { Safe(app).put(name, text) }

    /** A site walk and a leave request kept outside the outbox, as their pages keep them. */
    private fun keepWalkAndLeave(account: Account) {
        assertTrue(kept(account, ServerWalk.KEPT, keptWalk))
        assertTrue(kept(account, ServerHr.DRAFT, keptLeave))
    }

    private fun walkAndLeave() = listOf(ServerWalk.KEPT, ServerHr.DRAFT).map { Safe(app).sealed(it) != null }

    /** Due, unless the safe says that every erase noted is done; as the app reads it. */
    private fun eraseDue() = (plain(Account.FILE)["outbox-erase-due"]?.toString()?.split(" ").orEmpty() - stored("outbox-erase-done")?.split(" ").orEmpty().toSet()).isNotEmpty()

    private fun erased(count: Int) = SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(count)

    /** P370, the owner's C3 of 23 Dec 2026, point 3: switched off: the kept site walk and the leave draft go too, after the team's marks and the outbox, counted; a page still open puts nothing back. */
    @Test
    fun p370_c3_switchedOffTakesTheKeptWalkAndTheLeaveDraftToo() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
        keepWalkAndLeave(account)
        val before = OutboxStore.of(app).senders
        var first: List<Boolean>? = null
        OutboxStore.of(app).senders = mapOf("team" to object : OutboxStore.Sender {
            override fun send(item: com.example.erp.core.Pending, writer: Transport) = com.example.erp.core.Settled.Keep(stop = true)
            override fun forget() { first = walkAndLeave() }
        })
        try {
            server.valid.clear()
            server.tokenCode = "account_disabled"
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        } finally {
            OutboxStore.of(app).senders = before
        }
        assertEquals("the team's marks go first", listOf(true, true), first)
        assertEquals(listOf(false, false), walkAndLeave())
        assertFalse(eraseDue())
        assertEquals(Door.Out(erased(3)), account.door)
        assertFalse("a page still open", kept(account, ServerWalk.KEPT, keptWalk))
        assertEquals(listOf(false, false), walkAndLeave())
    }

    /** The same after `no_access` at a start; one that cannot be read goes and counts as one. */
    @Test
    fun p370_c3_noAccessTakesTheKeptWalkAndTheLeaveDraftToo() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(kept(account, ServerWalk.KEPT, "not a walk"))
        assertTrue(kept(account, ServerHr.DRAFT, keptLeave))
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start()
        assertEquals(listOf(false, false), walkAndLeave())
        assertEquals(Door.Stuck(erased(2), retry = false), account.door)
        assertFalse(kept(account, ServerHr.DRAFT, keptLeave))
    }

    /**
     * From the tap that confirms "Sign out": no new site walk, leave request or drawn fence is taken, and none of them leaves
     * the phone; what was kept stays as it was for the wipe. The write is refused before a call, so "nothing was sent" is true.
     */
    @Test
    fun onceASignOutIsConfirmedNoNewWalkLeaveRequestOrFenceIsTaken() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        val sends = listOf(com.example.erp.core.LeaveSend.APPLY, com.example.erp.core.BoundaryWalk.START, com.example.erp.core.DrawnFence.PROPOSE)
        fun sent() = server.requests.count { request -> sends.any { request.path.endsWith(it) } }
        signOutAsked(true)
        try {
            for (name in listOf(ServerWalk.KEPT, ServerHr.DRAFT, ServerWalk.DRAWN)) assertFalse(name, kept(account, name, "new"))
            for (method in sends) assertEquals(method, 401, (account.transport.call(method, emptyMap(), callId) as Reply.Answer).status)
            val hr = ServerHr(account.reader, account.transport, Tracer(), loadDraft = { null }, saveDraft = { text -> text != null && kept(account, ServerHr.DRAFT, text) })
            val day = java.time.LocalDate.of(2026, 12, 28)
            assertEquals(LeaveAnswer(false, ServerHr.NOT_SEALED), hr.ask(com.example.erp.core.LeaveForm("Casual Leave", day, day), "req-leave-0000000002", "EMP-A"))
            assertEquals("no call began", 0, sent())
            assertEquals(listOf<String?>(keptWalk, keptLeave, null), listOf(ServerWalk.KEPT, ServerHr.DRAFT, ServerWalk.DRAWN).map(::stored))
        } finally {
            signOutAsked(false)
        }
        assertTrue("without the mark it is taken", kept(account, ServerWalk.DRAWN, "{}"))
    }

    /** P370 with SD22: an admin change the server takes only within minutes goes with the erase and is counted; its page's next try sends nothing. */
    @Test
    fun p370_anAdminChangeBetweenItsTriesGoesWithTheEraseAndIsNotSentAgain() {
        val method = com.example.erp.core.AdminLists.BLOCK
        for (code in listOf("account_disabled", "no_access")) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            keepWalkAndLeave(account)
            armedNow()
            server.scripted[method] = ArrayDeque(listOf(409 to """{"code": "busy"}""", 200 to """{"message": {"code": "done"}}"""))
            onBusyPause = {
                assertTrue("$code: kept before the wait, as one that is refused late", com.example.erp.core.SignedDecision.late(OutboxStore.of(app).waiting.single()))
                if (code == "no_access") {
                    server.bootstrapStatus = 403
                    server.bootstrapCode = code
                    account.start()
                } else {
                    server.valid.clear()
                    server.tokenCode = code
                    account.reader.call(ping, emptyMap(), callId)
                }
            }
            val said = try {
                Saver(Tracer(), account.transport).save(callId, "Block this person now", method, mapOf("user" to "w@example.com", "reason" to "x", "request_id" to callId))
            } finally {
                onBusyPause = {}
            }
            assertFalse("$code: not kept again", said.kept)
            assertEquals("$code: sent once, before the erase", 1, server.requests.count { it.path.endsWith(method) })
            assertTrue("$code: nothing waits or is told", OutboxStore.of(app).waiting.isEmpty() && OutboxStore.of(app).told.isEmpty())
            assertEquals(code, listOf(false, false), walkAndLeave())
            assertFalse(code, eraseDue())
            assertEquals(if (code == "no_access") Door.Stuck(erased(3), retry = false) else Door.Out(erased(3)), account.door)
        }
    }

    /** The same found while locked with an empty outbox: nothing goes until the next opening; stopped half way, the next opening goes on. */
    @Test
    fun p370_c3_whileLockedTheKeptWalkAndTheLeaveDraftWaitForTheNextOpening() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        server.valid.clear()
        server.tokenCode = "account_disabled"
        server.gate = ping to java.util.concurrent.CountDownLatch(1)
        val call = thread { account.reader.call(ping, emptyMap(), callId) }
        until("the call is held") { server.gateWaits.get() == 1 }
        Session.lock()
        server.gate!!.second.countDown()
        call.join(5_000)
        assertTrue("the erase is due", eraseDue())
        assertEquals("locked: nothing goes", listOf(true, true), walkAndLeave())
        // Stopped half way at the opening: the walk is gone already, the mark still stands.
        Safe(app).remove(ServerWalk.KEPT)
        Session.open(ByteArray(32) { 7 })
        account.opened()
        assertEquals(listOf(false, false), walkAndLeave())
        assertFalse(eraseDue())
        assertEquals(Door.Out(erased(1)), account.door)
    }

    /** While the erase runs the leave draft cannot move into the outbox ([ServerHr.adoptUnsent] waits for it, then finds nothing). */
    @Test
    fun p370_c3_theLeaveDraftNeverMovesIntoTheOutboxDuringTheErase() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val store = OutboxStore.of(app)
        val movable = """{"request_id":"req-leave-0000000001","employee":"EMP-A","account":"${store.user()}","made":${System.currentTimeMillis()},"offset_s":0,"leave_type":"Casual Leave","from_date":"2026-12-28","to_date":"2026-12-29"}"""
        assertTrue(kept(account, ServerHr.DRAFT, movable))
        val hr = ServerHr(account.reader, account.transport, outbox = store, loadDraft = { Safe(app).read(ServerHr.DRAFT) }, saveDraft = { if (it == null) Safe(app).remove(ServerHr.DRAFT); true })
        val before = store.senders
        var moved: Boolean? = null
        var other: Thread? = null
        store.senders = mapOf("team" to object : OutboxStore.Sender {
            override fun send(item: com.example.erp.core.Pending, writer: Transport) = com.example.erp.core.Settled.Keep(stop = true)
            override fun forget() {
                // In the middle of the erase: another thread asks for the move, as the app's own background work does.
                other = thread { moved = hr.adoptUnsent() }
                until("the move waits for the erase", 30_000) { other!!.state == Thread.State.BLOCKED }
            }
        })
        try {
            server.valid.clear()
            server.tokenCode = "account_disabled"
            assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        } finally {
            store.senders = before
        }
        other!!.join(30_000)
        assertEquals("nothing left to move", false, moved)
        assertNull(Safe(app).sealed(ServerHr.DRAFT))
        assertNull(Safe(app).sealed(OutboxStore.NAME))
        assertEquals(Door.Out(erased(1)), account.door)
    }

    @Test
    fun p370_c3_aLeaveDraftTheOutboxHoldsAlreadyIsCountedOnceByTheErase() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn().copy(id = "req-leave-0000000001")))
        assertTrue(kept(account, ServerHr.DRAFT, keptLeave))
        server.valid.clear()
        server.tokenCode = "account_disabled"
        account.reader.call(ping, emptyMap(), callId)
        assertEquals(listOf(false, false), walkAndLeave())
        assertEquals(Door.Out(erased(1)), account.door)
    }

    /** A phone whose safe cannot be written while [run] runs, as Android's own: the open app's copy changes, the file does not, and the write says so. */
    private fun fullPhone(owner: Any, run: () -> Unit) {
        val safe = owner.javaClass.getDeclaredField("safe").apply { isAccessible = true }.get(owner)
        val field = Safe::class.java.getDeclaredField("prefs").apply { isAccessible = true }
        val real = field.get(safe) as android.content.SharedPreferences
        field.set(safe, object : android.content.SharedPreferences by real {
            override fun edit(): android.content.SharedPreferences.Editor {
                val edit = real.edit()
                return object : android.content.SharedPreferences.Editor by edit {
                    override fun commit() = false.also { edit.commit() }
                }
            }
        })
        try {
            run()
        } finally {
            field.set(safe, real)
        }
    }

    /** `no_access` keeps the tokens, so the server is asked again right after the unlock that finishes the erase: its refusal says how many went. */
    @Test
    fun p370_c3_theNextRefusalSaysHowManyWentAtTheUnlock() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        fullPhone(account) { account.start() }
        assertTrue("still due", eraseDue())
        assertEquals("not said to be done", Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        assertTrue("the server is asked again", account.opened())
        assertFalse(eraseDue())
        account.start()
        assertEquals(Door.Stuck(erased(2), retry = false), account.door)
        account.start()
        assertEquals("said once", Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
    }

    /** The erase could not be written and the same person is let in again (with room again, or still without): the next unlock never takes what they keep since. */
    @Test
    fun p370_c3_anEraseStillDueNeverTakesWorkKeptAfterANewSignIn() {
        for (room in listOf(true, false)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            keepWalkAndLeave(account)
            fullPhone(account) {
                server.valid.clear()
                server.tokenCode = "account_disabled"
                account.reader.call(ping, emptyMap(), callId)
                assertTrue("still due", eraseDue())
                server.tokenCode = null
                if (!room) signIn(account, server)
            }
            if (room) signIn(account, server)
            until("let in again", 30_000) { account.door is Door.In }
            assertFalse("room $room: finished before the door opened", eraseDue())
            assertEquals("the old work is gone", listOf(false, false), walkAndLeave())
            keepWalkAndLeave(account)
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            Session.lock()
            assertTrue(open(account))
            assertEquals("room $room: the new work is still there", listOf(true, true), walkAndLeave())
            assertEquals(1, OutboxStore.of(app).waiting.size)
            // They read once, inside the app, what went before they were let in again.
            val line = OutboxStore.of(app).told.single()
            assertEquals("room $room", com.example.erp.core.Outbox.erasedWords(2) to false, line.sentence to line.ok)
            assertEquals(0, unsaid())
            OutboxStore.of(app).dismiss(line.id)
            account.start()
            assertEquals("said once", emptyList<Any>(), OutboxStore.of(app).told)
            account.signOut(null)() // the next round starts with an empty phone
        }
    }

    /** The storage is full for these files: Android's own store keeps each change in the memory of the app only. What the returned step leaves is what stood on the storage before. */
    private fun storageFull(vararg names: String): () -> Unit {
        val before = names.associateWith { prefsFile(it).readBytes() }
        val ends = names.map { refusing(it) }
        return {
            ends.forEach { it() }
            before.forEach { (name, bytes) -> prefsFile(name).writeBytes(bytes) }
        }
    }

    /** The app ends and starts again: only what reached the storage is left. */
    private fun appEndsAndStarts(server: Pretend): Account {
        Session.lock()
        for (name in listOf(Safe.FILE, Account.FILE)) {
            val stored = prefsFile(name).readBytes()
            app.deleteSharedPreferences(name) // Android drops its copy in memory only this way
            prefsFile(name).writeBytes(stored)
        }
        OutboxStoreTest.newStore()
        return account(server)
    }

    /** Access is refused while the app is locked: the erase is due. */
    private fun refusedWhileLocked(server: Pretend, account: Account) {
        server.valid.clear()
        server.tokenCode = "account_disabled"
        val gate = java.util.concurrent.CountDownLatch(1)
        val before = server.gateWaits.get()
        server.gate = ping to gate
        val call = thread { account.reader.call(ping, emptyMap(), callId) }
        until("the call is held") { server.gateWaits.get() > before }
        Session.lock()
        gate.countDown()
        call.join(5_000)
        server.gate = null
        server.tokenCode = null
        assertTrue("the erase is due", eraseDue())
        assertEquals("locked: nothing goes", listOf(true, true), walkAndLeave())
    }

    /** The owner's review of #523 (8032160299): refused while locked, let in again on a full phone, then new work: no later start answer of the open app takes it. */
    @Test
    fun p370_c3_workKeptAfterBeingLetInOnAFullPhoneIsNeverErasedByALaterStartAnswer() = letInOnAFullPhone(appEnds = false)

    /** The same, and the app ends before a later start answer: nor does the next unlock. */
    @Test
    fun p370_c3_workKeptAfterBeingLetInOnAFullPhoneIsNeverErasedAtTheNextUnlock() = letInOnAFullPhone(appEnds = true)

    private fun letInOnAFullPhone(appEnds: Boolean) = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val first = signedInAndOpen(server)
        until("the start answer is used") { first.door is Door.In }
        keepWalkAndLeave(first)
        refusedWhileLocked(server, first)
        val room = storageFull(Safe.FILE, Account.FILE)
        open(first)
        signIn(first, server)
        until("let in again", 30_000) { first.door is Door.In }
        assertEquals("the old work is gone", listOf(false, false), walkAndLeave())
        room()
        keepWalkAndLeave(first)
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
        val account = if (appEnds) appEndsAndStarts(server).also { assertTrue("still signed in", open(it)) } else first
        repeat(2) { account.start() } // as every 5 minutes while the app is open
        assertTrue(account.door is Door.In)
        assertEquals("the new work is still there", listOf(true, true), walkAndLeave())
        assertEquals(1, OutboxStore.of(app).waiting.size)
        assertFalse(eraseDue())
    }

    /**
     * The note of an erase that is done still stands (a full phone). The app locks just before a start answer asks for it and
     * is unlocked while the count is read: nothing goes, for nobody could tell then that it is done. The note goes once
     * the storage surely says so, never on a full phone.
     */
    @Test
    fun p370_c3_aLockWhileADoneEraseIsAskedForNeverTakesTheNewWork() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putString("outbox-erase-due", "erase-0").commit()
        assertTrue(Safe(app).put("outbox-erase-done", "erase-0 erase-1"))
        keepWalkAndLeave(account)
        timesAndChat(twoTimes, 0) {
            (SendSafe.chip as PlayedChip).onUnwrap = { Session.open(ByteArray(32) { 7 }) }
            Session.lock()
            assertNull(Account::class.java.getDeclaredMethod("finishErase").apply { isAccessible = true }.invoke(account))
            Session.open(ByteArray(32) { 7 })
            assertEquals("the new work is still there", listOf(true, true), walkAndLeave())
            assertTrue("the new times too", SendSafe.has(app, SendSafe.FENCE_EVENTS))
            fullPhone(account) { account.start() }
            assertEquals("not surely on the storage: the note stays", "erase-0", plain(Account.FILE)["outbox-erase-due"])
            account.start()
            assertNull("the note goes", plain(Account.FILE)["outbox-erase-due"])
            assertEquals(listOf(true, true), walkAndLeave())
        }
    }

    /** The other way round: the storage took everything but the erase itself, and the app ended: the old work is on the phone again and still goes before the door opens. */
    @Test
    fun p370_c3_oldWorkWhoseErasureNeverReachedTheStorageStillGoes() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
        refusedWhileLocked(server, account)
        val room = storageFull(Safe.FILE)
        open(account)
        signIn(account, server)
        until("let in again", 30_000) { account.door is Door.In }
        room()
        val next = appEndsAndStarts(server)
        assertEquals("on the phone again", listOf(true, true), walkAndLeave())
        open(next)
        signIn(next, server)
        until("let in once more", 30_000) { next.door is Door.In }
        assertEquals(listOf(false, false), walkAndLeave())
        assertEquals("nothing of it is left to send", 0, OutboxStore.of(app).waiting.size)
        assertFalse(eraseDue())
    }

    /**
     * The owner's review of #523 (24 December 2026): refused twice while locked, and the storage refuses the second note, so it
     * keeps the first one's number. The one erase that follows is the erase of both: after a restart the first number never
     * takes the work kept since.
     */
    @Test
    fun p370_c3_anEarlierNumberTheStorageKeptNeverErasesNewWork() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        fun note() = plain(Account.FILE)["outbox-erase-due"]?.toString()
        refusedWhileLocked(server, account)
        val first = note()!!
        val room = storageFull(Account.FILE)
        signIn(account, server)
        Session.open(ByteArray(32) { 7 }) // unlocked, and locked again before the opening's own erase ran ([Account.opened])
        refusedWhileLocked(server, account)
        assertNotEquals("the second refusal is noted, in the app's memory only", first, note())
        signIn(account, server)
        open(account)
        assertEquals("the erase ran", listOf(false, false), walkAndLeave())
        account.start()
        assertTrue("let in again", account.door is Door.In)
        keepWalkAndLeave(account)
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
        room()
        val next = appEndsAndStarts(server)
        assertEquals("the storage kept the first number", first, note())
        assertTrue("still signed in", open(next))
        next.start()
        assertTrue(next.door is Door.In)
        assertEquals("the new work is still there", listOf(true, true), walkAndLeave())
        assertEquals(1, OutboxStore.of(app).waiting.size)
        assertFalse(eraseDue())
    }

    /**
     * Opus review of 2b391d2c9: the erase ran, and the storage refused to take its note away. The key is erased and made anew,
     * and the safe's word that the erase is done goes with the old one. After a restart that note never takes the work kept
     * since; also when one more refusal was noted in between ([again]).
     */
    @Test
    fun p370_c3_aNoteTheStorageKeptNeverErasesWorkKeptUnderANewKey() {
        for (again in listOf(false, true)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            keepWalkAndLeave(account)
            refusedWhileLocked(server, account)
            val first = plain(Account.FILE)["outbox-erase-due"]
            val room = storageFull(Account.FILE)
            fun letIn() {
                signIn(account, server)
                open(account)
                account.start()
                assertTrue("again $again: let in", account.door is Door.In)
                assertFalse("no erase holds up a signed decision", eraseDue())
            }
            letIn()
            assertEquals("the erase ran", listOf(false, false), walkAndLeave())
            if (again) {
                keepWalkAndLeave(account)
                refusedWhileLocked(server, account)
            }
            var erased = false
            repeat(20) { if (!erased) erased = PhoneLock(app).countMiss() }
            assertTrue("the key went", erased)
            assertNull("the safe's word with it", Safe(app).sealed("outbox-erase-done"))
            letIn() // the same person, a new key
            keepWalkAndLeave(account)
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            account.start()
            room()
            val next = appEndsAndStarts(server)
            assertEquals("the storage kept the note", first, plain(Account.FILE)["outbox-erase-due"])
            assertTrue("still signed in", open(next))
            next.start()
            assertTrue(next.door is Door.In)
            assertEquals("again $again: the new work is still there", listOf(true, true), walkAndLeave())
            assertEquals(1, OutboxStore.of(app).waiting.size)
            assertNull("the note goes once the storage takes it", plain(Account.FILE)["outbox-erase-due"])
            next.signOut(null)() // the next round starts with an empty phone
        }
    }

    /** A note stands already, an earlier build's plain yes or one whose erase is done: a refusal while locked is due under a number of its own beside it, and one erase finishes both. */
    @Test
    fun p370_c3_aRefusalWhileLockedIsDueBesideTheNoteThatStands() {
        for (isDone in listOf(false, true)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putBoolean("outbox-erase-due", true).commit()
            if (isDone) assertTrue(Safe(app).put("outbox-erase-done", "true"))
            keepWalkAndLeave(account)
            refusedWhileLocked(server, account)
            val noted = (plain(Account.FILE)["outbox-erase-due"] as String).split(" ")
            assertEquals("done $isDone", "true" to 2, noted.first() to noted.size)
            open(account)
            assertEquals("done $isDone: the work goes", listOf(false, false), walkAndLeave())
            assertEquals("each number once", noted, stored("outbox-erase-done")?.split(" "))
            assertNull("the note goes", plain(Account.FILE)["outbox-erase-due"])
            account.signOut(null)() // the next round starts with an empty phone
        }
    }

    private fun unsaid() = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).getInt("outbox-erase-unsaid", 0)

    /** What an erase took is the earlier person's: the next person never reads it, nor does it outlive a sign-out. */
    @Test
    fun p370_c3_howManyWentIsNeverSaidToAnotherPerson() {
        for (signOut in listOf(true, false)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putInt("outbox-erase-unsaid", 2).commit()
            if (signOut) {
                account.signOut(null)()
                assertEquals("a sign-out leaves no count", 0, unsaid())
            }
            server.user = "b@example.com"
            signIn(account, server)
            assertEquals("b@example.com", person(account.door))
            open(account)
            account.start()
            assertEquals(emptyList<Any>(), OutboxStore.of(app).told)
            assertEquals(0, unsaid())
        }
    }

    /** B's sign-in is refused before the server named them: the earlier person's number is not said to B, and waits for A. */
    @Test
    fun p370_c3_aRefusedSignInNobodyIsNamedForNeverReadsTheEarlierNumber() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        serverEndsIt(server, account)
        assertTrue(account.door is Door.Out)
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putInt("outbox-erase-unsaid", 2).commit()
        server.user = "b@example.com"
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        signIn(account, server)
        assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
        assertEquals("kept for the person it belongs to", 2, unsaid())
        server.user = "a@example.com"
        server.bootstrapStatus = 200
        server.bootstrapCode = null
        signIn(account, server)
        assertEquals("a@example.com", person(account.door))
        assertEquals(com.example.erp.core.Outbox.erasedWords(2), OutboxStore.of(app).told.single().sentence)
        assertEquals(0, unsaid())
    }

    /** A full phone cannot keep the line: each start answer tries again, and there is only ever one line. */
    @Test
    fun p370_c3_aFullPhoneNeverSaysTheNumberTwice() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putInt("outbox-erase-unsaid", 2).commit()
        fullPhone(OutboxStore.of(app)) {
            repeat(2) { account.start() }
            assertEquals("not written: tried again", 2, unsaid())
        }
        account.start()
        assertEquals(listOf(com.example.erp.core.Outbox.erasedWords(2)), OutboxStore.of(app).told.map { it.sentence })
        assertEquals(0, unsaid())
    }

    /** `no_access`: what goes with it goes under the account's lock, to the last (here chat, held up). */
    @Test
    fun theAccountsRefusalHoldsTheLockToTheLast() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        Account.countWaitMs = countWaitBefore
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        val (held, go) = java.util.concurrent.CountDownLatch(1) to java.util.concurrent.CountDownLatch(1)
        val holder = thread { synchronized(ChatStore) { held.countDown(); go.await() } }
        held.await()
        val refusal = thread { account.start() }
        val next = java.util.concurrent.CountDownLatch(1)
        try {
            until("the start answer goes", 20_000) { Safe(app).sealed(Account.START) == null }
            thread { synchronized(account) { next.countDown() } }
            assertFalse("the lock is held", next.await(2, java.util.concurrent.TimeUnit.SECONDS))
        } finally {
            go.countDown()
            holder.join()
            refusal.join(20_000)
        }
        assertTrue("and then free", next.await(20, java.util.concurrent.TimeUnit.SECONDS))
        assertEquals(Door.Stuck(erased(com.example.erp.core.Outbox.UNCOUNTED), retry = false), account.door)
    }

    @Test
    fun p370_c3_aHeldChatStoreNeverHoldsUpTheErase() = neverHeldUp("chat")

    @Test
    fun p370_c3_aChipThatDoesNotAnswerNeverHoldsUpTheErase() = neverHeldUp("chip")

    /**
     * Review of 8ba3a7768: the erase never waits on a number for its sentence. The chat store's lock is held, or the send
     * key's chip does not answer ([stuck]): the outbox, the walk, the draft, the site times and the tokens or the start answer go all
     * the same, and no number is said. The late count changes nothing afterwards.
     */
    private fun neverHeldUp(stuck: String) {
        Account.countWaitMs = countWaitBefore
        for (code in listOf("account_disabled", "no_access")) Pretend().use { server ->
            val round = "$stuck $code"
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            keepWalkAndLeave(account)
            timesAndChat(twoTimes, 3) {
                val (held, go) = java.util.concurrent.CountDownLatch(1) to java.util.concurrent.CountDownLatch(1)
                val holder = thread { if (stuck == "chat") synchronized(ChatStore) { held.countDown(); go.await() } else held.countDown() }
                held.await()
                if (stuck == "chip") (SendSafe.chip as PlayedChip).onUnwrap = { go.await() }
                val call = if (code == "no_access") {
                    server.bootstrapStatus = 403
                    server.bootstrapCode = code
                    thread { account.start() }
                } else {
                    server.valid.clear()
                    server.tokenCode = code
                    thread { account.reader.call(ping, emptyMap(), callId) }
                }
                try {
                    until("$round: the work goes", 20_000) { Safe(app).sealed(OutboxStore.NAME) == null && walkAndLeave() == listOf(false, false) && !SendSafe.has(app, SendSafe.FENCE_EVENTS) }
                    until("$round: the sign-in or its start answer goes", 20_000) { Safe(app).sealed(if (code == "no_access") Account.START else Account.TOKENS) == null }
                } finally {
                    go.countDown()
                    holder.join()
                    call.join(20_000)
                }
                val says = erased(com.example.erp.core.Outbox.UNCOUNTED)
                assertEquals(round, if (code == "no_access") Door.Stuck(says, retry = false) else Door.Out(says), account.door)
                assertFalse(ChatStore.dir(app).exists())
                assertFalse(eraseDue())
                assertEquals(0, unsaid())
            }
        }
    }

    /** [times] site entry and exit times and [chat] unsent chat messages (null: their number is missing), as the app keeps them; the played chip goes after [run]. */
    private fun timesAndChat(times: String, chat: Int?, run: () -> Unit) {
        val chip = SendSafe.chip
        SendSafe.chip = PlayedChip()
        try {
            assertTrue(SendSafe.ready(app))
            assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, times))
            assertTrue(Safe(app).put(ChatStore.SESSION, "a chat session"))
            assertTrue(ChatStore.note(ChatStore.dir(app).apply { mkdirs() }, chat))
            run()
        } finally {
            ChatStore.forget(app)
            SendSafe.wipe(app)
            SendSafe.chip = chip
        }
    }

    private val twoTimes = """[{"id":"e-1"},{"id":"e-2"}]"""

    /** The owner's agent's review of 3de434d2b: the site times and the chat messages go too, so they are counted; one not known: no number is claimed. The erase itself is the same. */
    @Test
    fun p370_c3_theErasedCountHoldsTheSiteTimesAndTheChatMessages() {
        val unknown = com.example.erp.core.Outbox.UNCOUNTED
        for ((times, chat, says) in listOf(Triple(twoTimes, 3, 7), Triple("[]", 0, 2), Triple(twoTimes, null, unknown), Triple("not a list", 3, unknown), Triple("[]", null, unknown))) {
            for (code in listOf("account_disabled", "no_access")) Pretend().use { server ->
                OutboxStoreTest.newStore()
                val account = signedInAndOpen(server)
                until("the start answer is used") { account.door is Door.In }
                // The last one: nothing kept, only Chat not opened since the update: no number either (row 12 of the texts).
                if (times != "[]" || chat != null) keepWalkAndLeave(account)
                timesAndChat(times, chat) {
                    if (code == "no_access") {
                        server.bootstrapStatus = 403
                        server.bootstrapCode = code
                        account.start()
                        assertEquals("$code $says", Door.Stuck(erased(says), retry = false), account.door)
                    } else {
                        server.valid.clear()
                        server.tokenCode = code
                        account.reader.call(ping, emptyMap(), callId)
                        assertEquals("$code $says", Door.Out(erased(says)), account.door)
                    }
                    assertEquals(listOf(false, false), walkAndLeave())
                    assertFalse(SendSafe.has(app, SendSafe.FENCE_EVENTS))
                    assertFalse(ChatStore.dir(app).exists())
                    assertEquals(0, unsaid())
                    assertFalse(eraseDue())
                }
            }
        }
    }

    /** P392: chat signed in by itself and was never opened: its count is 0, not "not known", so the sentence names how many things went. */
    @Test
    fun p392_theErasedCountIsNamedWhenChatWasNeverOpened() {
        val (signInHost, appHost, chatHost) = listOf("chat-signin.example.com", "app.example.com", "chat.example.com")
        val config = com.example.erp.core.ChatSignInConfig("https://$signInHost", "chat-app-client", "https://$appHost/chat-signed-in")
        val address = "https://$signInHost/authorize?response_type=code&client_id=chat-app-client&redirect_uri=" +
            java.net.URLEncoder.encode(config.returnLink, "UTF-8") + "&state=state-1&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM&code_challenge_method=S256" +
            "&scope=urn%3Amatrix%3Aclient%3Aapi%3A*+urn%3Amatrix%3Aclient%3Adevice%3AAbCdEf1234"
        for (code in listOf("account_disabled", "no_access")) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            for (n in 1..3) assertTrue(OutboxStore.of(app).keep(waitingCheckIn().copy(id = "req-000000000000000$n", doc = "own|SITE-$n|2026-12-06", key = "in|SITE-$n|2026-12-06")))
            val chat = ChatLink(
                app, config, who = { ChatWho(1, "a") }, connect = { error("Chat is never opened") },
                round = { dir, _, _ ->
                    object : ChatSignInRound {
                        override suspend fun address() = address.also { File(dir, "data").mkdirs() }
                        override suspend fun finish(link: String) = com.example.erp.core.ChatSession("@a:chat.example.com", "DEVICE1", "access-1", "refresh-1", "https://$chatHost", null)
                        override fun close() = Unit
                    }
                },
            )
            val signedIn = java.util.concurrent.CountDownLatch(1)
            chat.signIn({ 1_000L }, { _, back -> back(config.returnLink + "?code=code-1&state=state-1#") }) { signedIn.countDown() }
            assertTrue(signedIn.await(5, java.util.concurrent.TimeUnit.SECONDS))
            assertTrue("chat signed in by itself", ChatStore.SESSION in Safe(app).names())
            val says = SignInFailure.NOT_ALLOWED.sentence + " 3 things saved on this phone and not sent were erased."
            if (code == "no_access") {
                server.bootstrapStatus = 403
                server.bootstrapCode = code
                account.start()
                assertEquals(code, Door.Stuck(says, retry = false), account.door)
            } else {
                server.valid.clear()
                server.tokenCode = code
                account.reader.call(ping, emptyMap(), callId)
                assertEquals(code, Door.Out(says), account.door)
            }
            assertFalse("chat goes as before", ChatStore.dir(app).exists())
            assertFalse(ChatStore.SESSION in Safe(app).names())
        }
    }

    /** Locked: the site times and chat go at once and the rest at the next unlock, also in a restarted app: all of it is counted there, once. */
    @Test
    fun p370_c3_whatWentWhileLockedIsCountedAtTheNextUnlock() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        timesAndChat(twoTimes, 3) {
            server.valid.clear()
            server.tokenCode = "account_disabled"
            val gate = java.util.concurrent.CountDownLatch(1)
            val before = server.gateWaits.get()
            server.gate = ping to gate
            val call = thread { account.reader.call(ping, emptyMap(), callId) }
            until("the call is held") { server.gateWaits.get() > before }
            Session.lock()
            gate.countDown()
            call.join(5_000)
            server.gate = null
            assertTrue("the erase is due", eraseDue())
            assertFalse("the times go at once", SendSafe.has(app, SendSafe.FENCE_EVENTS))
            assertFalse("chat too", ChatStore.dir(app).exists())
            assertEquals("kept as a number for the next unlock", 5, unsaid())
            assertEquals("nothing claimed yet", Door.Out(SignInFailure.NOT_ALLOWED.sentence), account.door)
            val restarted = account(server)
            Session.open(ByteArray(32) { 7 })
            restarted.opened()
            assertFalse(eraseDue())
            assertEquals(Door.Out(erased(7)), restarted.door)
            assertEquals(0, unsaid())
        }
    }

    /** A full phone does not write the removal: the erase is not said to be done and stays due; the next opening does it and says how much went. */
    @Test
    fun p370_c3_anEraseThePhoneCouldNotWriteStaysDue() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        fullPhone(account) {
            server.valid.clear()
            server.tokenCode = "account_disabled"
            account.reader.call(ping, emptyMap(), callId)
            assertTrue("still due", eraseDue())
            assertEquals("not said to be done", Door.Out(SignInFailure.NOT_ALLOWED.sentence), account.door)
            account.opened()
            assertTrue("still full: still due", eraseDue())
            assertFalse("the note does not grow", " " in plain(Account.FILE)["outbox-erase-due"] as String)
        }
        account.opened()
        assertFalse(eraseDue())
        assertEquals(listOf(false, false), walkAndLeave())
        assertEquals("said once it is done", Door.Out(erased(2)), account.door)
    }

    /** Point 3 is about a switched-off account only: every other ending keeps the walk and the draft for the next sign-in. */
    @Test
    fun p370_c3_anotherEndingKeepsTheKeptWalkAndTheLeaveDraft() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        keepWalkAndLeave(account)
        server.valid.clear()
        server.acceptsWhatItIssues = false // else the renewal works and the person rightly stays in
        server.tokenCode = "sign_in_ended"
        assertEquals(401, (account.reader.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertTrue("signed out", account.door is Door.Out)
        assertEquals(listOf(true, true), walkAndLeave())
        assertFalse(eraseDue())
    }

    private fun fence(name: String, more: String = "") = """{"site":"SITE-A","name":"$name","reason":"","args":{"request_id":"draw-request-$name","label":"$name"},"corners":[]$more}"""
    private val twoFences = """{"draw-request-Yard":${fence("Yard")},"draw-request-Gate":${fence("Gate")}}"""

    private fun drawn() = Safe(app).sealed(ServerWalk.DRAWN)

    /** The drawn fences' page and sending pass, wired as MainActivity wires them. */
    private fun fences(account: Account) = ServerWalk(
        account.reader, account.transport, Tracer(), user = { account.user }, grants = { emptyList() }, load = { null }, save = { true }, sign = { _, _, _ -> },
        loadDrawn = { Safe(app).get(ServerWalk.DRAWN) },
        saveDrawn = { text -> if (text == null) true.also { Safe(app).remove(ServerWalk.DRAWN) } else kept(account, ServerWalk.DRAWN, text) },
        drawnStored = { drawn() != null }, sessionOpen = { Session.isOpen },
        drawnWriter = { account.signedInAs()?.let { (made, _) -> account.transportFor(made) } }, drawnLock = account,
    )

    /** The server says [code]: `account_disabled` to a call, `no_access` to a start. */
    private fun refuse(server: Pretend, account: Account, code: String) {
        if (code == "no_access") {
            server.bootstrapStatus = 403
            server.bootstrapCode = code
            account.start()
        } else {
            server.valid.clear()
            server.tokenCode = code
            account.reader.call(ping, emptyMap(), callId)
        }
    }

    private fun refusedDoor(code: String, says: String) = if (code == "no_access") Door.Stuck(says, retry = false) else Door.Out(says)

    /** The owner, 25 December 2026 (#225): a signed fence not sent yet goes with the kept walk, counted in the same sentence; a page still open puts nothing back and sends nothing. */
    @Test
    fun p370_fence_bothAnswersTakeTheSignedFencesAndCountThem() {
        for (code in listOf("account_disabled", "no_access")) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
            keepWalkAndLeave(account)
            assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
            val page = fences(account)
            assertTrue(page.drawnKept() is DrawnStore.Kept)
            assertEquals(2, DrawnWaiting.count)
            refuse(server, account, code)
            assertNull("$code: the fences go", drawn())
            assertEquals(listOf(false, false), walkAndLeave())
            assertEquals("$code: nothing is said to wait", 0, DrawnWaiting.count)
            assertEquals(refusedDoor(code, erased(5)), account.door)
            assertFalse(eraseDue())
            server.requests.clear()
            assertFalse("a page still open", page.keepDrawn("draw-request-Shed", org.json.JSONObject(fence("Shed"))))
            page.proposeDrawn(mapOf("request_id" to "draw-request-Yard", "label" to "Yard"))
            page.sendDrawn()
            assertFalse("$code: nothing is sent afterwards", com.example.erp.core.DrawnFence.PROPOSE in server.asked)
            assertNull(drawn())
        }
    }

    /** What is counted: never one the company system refused (it is no unsent work, as in the sign-out question); one that cannot be read: no number is claimed. All of them go. */
    @Test
    fun p370_fence_refusedOnesAreNotCountedAndUnreadableOnesClaimNoNumber() {
        val refused = """"b":${fence("Gate", ""","refused":"No."""")}"""
        val unknown = com.example.erp.core.Outbox.UNCOUNTED
        val cases = listOf(
            """{"a":${fence("Yard")},$refused}""" to 1, "{$refused}" to 0,
            "not the fences" to unknown, """{"a":${fence("Yard")},"c":{"name":"Pit","args":"x"}}""" to unknown, null to unknown,
        )
        for (code in listOf("account_disabled", "no_access")) for ((text, says) in cases) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            // Null: sealed with another key, so it does not open with the open one.
            if (text != null) assertTrue(Safe(app).put(ServerWalk.DRAWN, text))
            else app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).edit().putString(ServerWalk.DRAWN, "AAAA").commit()
            refuse(server, account, code)
            assertNull("$code $text", drawn())
            assertEquals("$code $text", refusedDoor(code, if (says == 0) SignInFailure.NOT_ALLOWED.sentence else erased(says)), account.door)
        }
    }

    /** Refused while locked and the app ends: the fence stays sealed, is not sent, and goes at the next start's unlock, counted. */
    @Test
    fun p370_fence_whileLockedItWaitsForTheUnlockOfTheNextStart() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
        keepWalkAndLeave(account)
        refusedWhileLocked(server, account)
        assertNotNull("locked: nothing goes", drawn())
        val next = appEndsAndStarts(server)
        assertNotNull(drawn())
        open(next)
        assertNull(drawn())
        assertFalse(eraseDue())
        assertEquals(Door.Out(erased(4)), next.door)
        assertFalse(com.example.erp.core.DrawnFence.PROPOSE in server.asked)
    }

    /** A full phone: the erase is not said to be done and stays due; what the storage brings back goes before the door opens and is never sent; a fence kept after that stays. */
    @Test
    fun p370_fence_aFullPhoneNeverKeepsNorSendsTheOldOneNorTakesANewOne() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
        fullPhone(account) {
            refuse(server, account, "account_disabled")
            assertTrue("still due", eraseDue())
            assertEquals("not said to be done", Door.Out(SignInFailure.NOT_ALLOWED.sentence), account.door)
            assertEquals(2, unsaid())
        }
        account.opened()
        assertFalse(eraseDue())
        assertEquals(Door.Out(erased(2)), account.door)
        // Once more, and the app ends before the storage took it.
        server.tokenCode = null
        signIn(account, server)
        until("let in again", 30_000) { account.door is Door.In }
        assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
        val room = storageFull(Safe.FILE)
        refuse(server, account, "account_disabled")
        assertNull(drawn())
        room()
        val next = appEndsAndStarts(server)
        assertNotNull("on the phone again", drawn())
        server.tokenCode = null
        open(next)
        signIn(next, server)
        until("let in once more", 30_000) { next.door is Door.In }
        assertNull("gone before the door opened", drawn())
        assertFalse(fences(next).sendDrawn())
        assertFalse(com.example.erp.core.DrawnFence.PROPOSE in server.asked)
        assertTrue(fences(next).keepDrawn("draw-request-Shed", org.json.JSONObject(fence("Shed"))))
        Session.lock()
        assertTrue(open(next))
        next.start()
        assertNotNull("the new one stays", drawn())
    }

    /** One fence is on its way when the refusal comes: its answer (taken, or refused in words) writes nothing back, and the next fence is not sent. */
    @Test
    fun p370_fence_aSendingUnderWayPutsNothingBackAndSendsNoMore() {
        val propose = com.example.erp.core.DrawnFence.PROPOSE
        for (code in listOf("account_disabled", "no_access")) for (taken in listOf(true, false)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
            if (!taken) server.scripted[propose] = ArrayDeque(listOf(417 to """{"exc_type":"ValidationError","code":"area_too_small"}"""))
            server.gateS = 60
            server.gate = propose to java.util.concurrent.CountDownLatch(1)
            val pass = thread { fences(account).sendDrawn() }
            until("one is on its way", 30_000) { server.gateWaits.get() == 1 }
            refuse(server, account, code)
            server.gate!!.second.countDown()
            pass.join(30_000)
            assertFalse(pass.isAlive)
            assertNull("$code $taken", drawn())
            assertEquals("$code $taken: only the one on its way", 1, server.asked.count { it == propose })
            assertEquals(0, DrawnWaiting.count)
            assertEquals(refusedDoor(code, erased(2)), account.door)
        }
    }

    /** How many fences went is the earlier person's: B never reads it, let in or refused before the server named them. */
    @Test
    fun p370_fence_theNextPersonNeverReadsTheNumber() {
        for (letIn in listOf(true, false)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            until("the start answer is used") { account.door is Door.In }
            assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
            fullPhone(account) { refuse(server, account, "account_disabled") }
            assertEquals("not said yet", 2, unsaid())
            server.tokenCode = null
            server.user = "b@example.com"
            if (!letIn) {
                server.bootstrapStatus = 403
                server.bootstrapCode = "no_access"
            }
            signIn(account, server)
            assertNull(drawn())
            assertEquals(emptyList<Any>(), OutboxStore.of(app).told)
            if (letIn) {
                assertEquals("b@example.com", person(account.door))
                assertEquals(0, unsaid())
            } else {
                assertEquals(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false), account.door)
                assertEquals("kept for the person it belongs to", 2, unsaid())
            }
            account.signOut(null)() // the next round starts with an empty phone
        }
    }

    /** Only these two answers erase: a pause, a plain 401, a 403 of anything else and every other ending keep the fences. */
    @Test
    fun p370_fence_everyOtherAnswerKeepsTheFences() {
        fun start(status: Int, code: String?): (Pretend, Account) -> Unit = { server, account ->
            server.bootstrapStatus = status
            server.bootstrapCode = code
            account.start()
        }
        fun renewal(status: Int, code: String?): (Pretend, Account) -> Unit = { server, account ->
            server.valid.clear()
            server.renewStatus = status
            server.renewCode = code
            account.reader.call(ping, emptyMap(), callId)
        }
        val answers = mapOf(
            "a start's 503" to start(503, null), "a start's paused 503" to start(503, SignIn.CLIENT_REVOKED),
            "a 403 without a code" to start(403, null), "a 403 with another code" to start(403, "not_allowed"), "a 429" to start(429, null),
            "client_revoked" to renewal(401, SignIn.CLIENT_REVOKED), "a 503 to the renewal" to renewal(503, null),
            "a plain 401" to { server, account -> serverEndsIt(server, account) }, "an ending code" to renewal(401, "sign_in_ended"),
        )
        val lost = answers.filter { (_, answer) ->
            Pretend().use { server ->
                OutboxStoreTest.newStore()
                val account = signedInAndOpen(server)
                until("the start answer is used") { account.door is Door.In }
                assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
                answer(server, account)
                val gone = Safe(app).get(ServerWalk.DRAWN) != twoFences || eraseDue() || unsaid() != 0
                account.signOut(null)() // the next round starts with an empty phone
                gone
            }
        }
        assertEquals("these took the fences", emptySet<String>(), lost.keys)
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
        assertTrue("the erase is due", eraseDue())
        assertNotNull("nothing erased uncounted", Safe(app).sealed(OutboxStore.NAME))
        // The next opening erases it, clears the mark and says how much went.
        Session.open(ByteArray(32) { 7 })
        account.opened()
        assertNull(Safe(app).sealed(OutboxStore.NAME))
        assertFalse(eraseDue())
        assertEquals(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + com.example.erp.core.Outbox.erasedWords(1)), account.door)
        // Sign-out clears a mark still due.
        prefs.edit().putBoolean("outbox-erase-due", true).commit()
        account.signOut(null)()
        assertFalse(eraseDue())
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
    private fun lateStartOfA(server: Pretend, account: Account, byItself: Boolean = false, then: () -> Unit) {
        val gate = java.util.concurrent.CountDownLatch(1)
        val before = server.gateWaits.get()
        server.gate = SignIn.BOOTSTRAP to gate
        val late = thread { account.start(byItself) }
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

    /** The open app's own question of A, answered after A signed out and B signed in: nothing of B changes. */
    @Test
    fun aLateAnswerOfTheOpenAppsOwnQuestionChangesNothingForTheNextPerson() {
        for (status in listOf(200, 403, 503)) Pretend().use { server ->
            OutboxStoreTest.newStore()
            val account = signedInAndOpen(server)
            lateStartOfA(server, account, byItself = true) {
                open(account)
                assertTrue(OutboxStore.of(app).keep(waitingCheckIn("b@example.com")))
                server.user = "a@example.com"
                server.bootstrapStatus = status
                server.bootstrapCode = "no_access"
            }
            assertEquals("$status", "b@example.com", person(account.door))
            assertEquals("$status", "b@example.com", account.user)
            assertTrue("$status: B's sign-in stays", account.signedIn)
            assertEquals("$status: B's unsent work stays", 1, OutboxStore.of(app).waiting.size)
            account.signOut(null)
        }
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
        assertEquals(Door.Stuck(SignInFailure.WHO_UNKNOWN.sentence, retry = true, quick = true), account.door)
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

    /** Chat C19: a chat store, its key and the chat session on the phone, with the number chat keeps of its unsent messages (P370): none. */
    private fun chatHeld(): java.io.File {
        assertTrue(Safe(app).put(ChatStore.SESSION, "a chat session"))
        assertTrue(Safe(app).put(ChatStore.STORE_KEY, "a store key"))
        assertTrue(ChatStore.note(ChatStore.dir(app).apply { mkdirs() }, 0))
        return java.io.File(ChatStore.dir(app), "store.sqlite3").apply { writeText("x") }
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

    /** Chat C24: a sign-out, and an earlier person's wipe, tell the chat server after the wipe with the session read before it. */
    @Test
    fun chatEveryWipeOfAnOpenPhoneTellsTheChatServer() = Pretend().use { server ->
        val told = java.util.concurrent.CopyOnWriteArrayList<Pair<String, String?>>()
        val stillThere = java.util.concurrent.CopyOnWriteArrayList<Boolean>()
        val real = ChatStore.tell
        ChatStore.tell = { s, a -> stillThere += ChatStore.SESSION in storedRaw().keys; told += s.access to a }
        fun session(n: Int) = com.example.erp.core.ChatSession("@a:chat.example.com", "D", "access-$n", null, "https" + "://chat.example.com", null).sealed()
        try {
            val account = signedInAndOpen(server)
            account.alertsAt("address-1") // the ERP's address is the chat server's too
            chatHeld()
            assertTrue(Safe(app).put(ChatStore.SESSION, session(1)))
            account.signOut()
            until("told at the sign-out") { told.size == 1 }
            signIn(account, server)
            open(account)
            chatHeld()
            assertTrue(Safe(app).put(ChatStore.SESSION, session(2)))
            account.forgetEarlier("someone.else")
            until("told for another person") { told.size == 2 }
            Thread.sleep(100)
            assertEquals(listOf("access-1" to "address-1", "access-2" to "address-1"), told.toList())
            assertEquals("after the wipe", listOf(false, false), stillThere.toList())
        } finally {
            ChatStore.tell = real
        }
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
        assertTrue(ChatStore.forget(app))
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
        assertEquals("2 days offline: nothing shown", Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true, quick = true), account.door)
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

    private val offlineStuck = Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true, quick = true)

    /** P308: at the B46 gate a try without any answer says so (noAnswer); a 5xx is an answer. Both get the quick tries. */
    @Test
    fun b46TheGateTellsNoAnswerFromAServerFailure() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        running += 3 * 3_600_000L + 1
        assertTrue(open(account))
        account.start()
        assertEquals("a 503: answered", Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true, noAnswer = false, quick = true), account.door)
        server.close()
        account.retry()
        assertEquals("no connection: no answer", Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true, noAnswer = true, quick = true), account.door)
    }

    /** P308 (Opus re-review): at the B46 gate a paused app, a refused safe connection and a gateway's 403 keep Recovery's pace. */
    @Test
    fun b46TheGateIsQuickOnlyForNoAnswerOrAServerFailure() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        running += 3 * 3_600_000L + 1
        assertTrue(open(account))
        val slow = Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true, noAnswer = false, quick = false)
        server.bootstrapCode = SignIn.CLIENT_REVOKED
        account.start()
        assertEquals("a paused app", slow, account.door)
        server.bootstrapCode = null
        server.bootstrapStatus = 403
        account.retry()
        assertEquals("a gateway's 403", slow, account.door)
        try {
            callUnsafe = { method, _ -> method == SignIn.BOOTSTRAP }
            account.retry()
            assertEquals("a refused safe connection", slow, account.door)
        } finally {
            callUnsafe = { _, _ -> false }
        }
        server.bootstrapStatus = 503
        account.retry()
        assertEquals("a 5xx: quick", offlineStuck, account.door)
    }

    /** P308: outside the B46 gate only no answer or a 5xx gets the quick tries; a gateway's 403 keeps Recovery's pace. */
    @Test
    fun aStuckStartIsQuickOnlyForNoAnswerOrAServerFailure() = Pretend().use { server ->
        val account = account(server)
        server.bootstrapStatus = 500
        signIn(account, server)
        assertEquals("a 5xx: quick", Door.Stuck(SignInFailure.WHO_UNKNOWN.sentence, retry = true, noAnswer = false, quick = true), account.door)
        server.bootstrapStatus = 403
        account.retry()
        assertEquals("a gateway's 403: Recovery's pace", Door.Stuck(SignInFailure.TRY_LATER.sentence, retry = true, noAnswer = false, quick = false), account.door)
        server.close()
        account.retry()
        assertEquals("no connection: quick, no answer", Door.Stuck(SignInFailure.NO_CONNECTION.sentence, retry = true, noAnswer = true, quick = true), account.door)
    }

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

    /** The owner and the MD, 24 Dec 2026: only a start answer ends the hiding; one the open app asks for by itself changes nothing when it fails. */
    @Test
    fun theOpenAppsOwnQuestionEndsTheHidingAndAFailedOneChangesNothing() = Pretend().use { server ->
        server.settings = """{"offline_lock_hours": 3}"""
        boot = 1
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In && !account.copiesHidden() }
        val answered = running
        assertEquals(answered, account.answeredAt())
        assertEquals(3 * 3_600_000L, account.offlineMs)
        val shown = account.door
        server.bootstrapStatus = 503
        running += 3 * 3_600_000L
        account.start(byItself = true)
        assertTrue("the hours exactly, no answer: the same screen", shown === account.door)
        assertFalse(account.copiesHidden())
        running += 1
        assertTrue(account.copiesHidden())
        account.start(byItself = true)
        assertTrue("past the hours: still the same screen", shown === account.door)
        assertTrue("and still hidden", account.copiesHidden())
        assertEquals(answered, account.answeredAt())
        server.bootstrapStatus = 200
        account.start(byItself = true)
        assertTrue(account.door is Door.In)
        assertFalse(account.copiesHidden())
        assertEquals(running, account.answeredAt())
        // The unlock's question past the hours: as before.
        running += 3 * 3_600_000L + 1
        server.bootstrapStatus = 503
        account.start()
        assertEquals(offlineStuck, account.door)
        account.start(byItself = true)
        assertEquals("not in: as before too", offlineStuck, account.door)
    }

    /** An answer that refuses the person works as at every unlock. */
    @Test
    fun aRefusalOfTheOpenAppsOwnQuestionWorksAsAtAnUnlock() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        server.bootstrapStatus = 403
        server.bootstrapCode = "no_access"
        account.start(byItself = true)
        assertTrue("${account.door}", (account.door as Door.Stuck).sentence.startsWith(SignInFailure.NOT_ALLOWED.sentence))
        assertNull("the kept start went", stored(Account.START))
    }

    /** After a restart of the phone the last answer's time comes from the server's time at that answer. */
    @Test
    fun theLastAnswersTimeAfterARestart() = Pretend().use { server ->
        val account = offlineAfterAnAnswer(server)
        val before = account.copiesHiddenInMs()
        boot = 2
        running = 1_000L
        wall += 3_600_000L
        val at = account.answeredAt()!!
        assertEquals("an hour later: ${running - at} ms", (before - 3_600_000L).toDouble(), (3 * 3_600_000L - (running - at)).toDouble(), 60_000.0)
    }

    /** The app's own screen ([MainActivity]), open and signed in, with three hours set; the test holds the clocks. */
    private inner class OpenScreen(val server: Pretend, val account: Account, private val tracer: Tracer) {
        val minute = 60_000L
        val token = Any()
        lateinit var screen: org.robolectric.android.controller.ActivityController<MainActivity>

        /** The account's own questions only: the attendance pages read the same function for themselves. */
        fun asked() = tracer.all().count { it.action == "Start" }

        /** A question is not over with its answer: the answer is still used, and the screen told ([OneAtATime]). */
        fun onItsWay(): Boolean {
            val starting = MainActivity::class.java.getDeclaredMethod("getStarting").apply { isAccessible = true }.invoke(screen.get())
            return synchronized(starting) { OneAtATime::class.java.getDeclaredField("busy").apply { isAccessible = true }.getBoolean(starting) }
        }

        fun idle() = org.robolectric.shadows.ShadowLooper.idleMainLooper()

        fun later(ms: Long) {
            var left = ms
            while (left > 0) {
                val step = minOf(left, 1_000L)
                running += step
                org.robolectric.shadows.ShadowLooper.idleMainLooper(step, java.util.concurrent.TimeUnit.MILLISECONDS)
                left -= step
            }
        }

        /** [ms] pass at once, with no tick in between. */
        fun jump(ms: Long) {
            running += ms
            org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofMillis(ms))
            idle()
        }

        /** The question went, and its end reached the main thread. */
        fun until(count: Int, what: String) {
            until(what) { idle(); asked() >= count && !onItsWay() }
            Thread.sleep(200)
            later(1)
            assertEquals(what, count, asked())
        }

        /** The person's fingerprint matched: the app's own way after an unlock. */
        fun unlock() {
            app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
            val ask: (androidx.fragment.app.FragmentActivity, (LockResult) -> Unit) -> Unit = { _, done -> done(LockResult.Opened(ByteArray(32) { 7 })) }
            MainActivity::class.java.getDeclaredMethod("touch", Function2::class.java).apply { isAccessible = true }.invoke(screen.get(), ask)
        }
    }

    private fun onTheOpenScreen(test: OpenScreen.() -> Unit) = Pretend().use { server ->
        server.settings = """{"offline_lock_hours": 3}"""
        boot = 1
        running = android.os.SystemClock.elapsedRealtime()
        val tracer = Tracer(limit = 1_000)
        val account = signedInAndOpen(server, tracer)
        until("the start answer is used") { account.door is Door.In }
        val desk = SignupDesk(app, account, null, null, null, "erp.example.invalid", main = { it() }, worker = { it() })
        val one = listOf(Account::class.java to account, SignupDesk::class.java to desk).map { (type, made) -> type.getDeclaredField("one").apply { isAccessible = true } to made }
        val earlier = one.map { (field, _) -> field.get(null) }
        Recover.reset()
        val open = OpenScreen(server, account, tracer)
        try {
            one.forEach { (field, made) -> field.set(null, made) }
            open.screen = org.robolectric.Robolectric.buildActivity(MainActivity::class.java).setup()
            open.test()
        } finally {
            Recover.mark(open.token, false)
            runCatching { open.screen.pause().stop().destroy() }
            Session.back() // its "left at" is of this test's clock: the next test starts earlier and would be locked
            Recover.reset()
            Session.askOnArrival = true
            one.forEachIndexed { i, (field, _) -> field.set(null, earlier[i]) }
        }
    }

    /** It asks when the network is back, at half of the hours and past them at the recovery's passes, never while it is locked or not in front. */
    @Test
    fun theOpenScreenAsksForTheStartAnswerByItself() = onTheOpenScreen {
        val first = asked()
        fun versions() = listOf("getChatVersion", "getMailVersion").map { MainActivity::class.java.getDeclaredMethod(it).apply { isAccessible = true }.invoke(screen.get()) as Int }
        Recover.network(true)
        Recover.network(false)
        later(10 * minute)
        assertEquals("no signal, long before half: nothing", first, asked())
        // The network comes back, twice in a minute.
        Recover.network(true)
        later(3_000)
        until(first + 1, "the network is back: one question")
        Recover.network(false)
        Recover.network(true)
        later(4 * minute)
        assertEquals("again within five minutes: it waits", first + 1, asked())
        later(2 * minute)
        until(first + 2, "and goes then")
        // Half of the three hours.
        later(88 * minute)
        assertEquals(first + 2, asked())
        server.bootstrapStatus = 503
        val shown = account.door
        later(3 * minute)
        until(first + 3, "half of the hours")
        assertTrue("no answer before the limit: the same screen", shown === account.door)
        later(6 * minute)
        until(first + 4, "five minutes later once more")
        // Past the hours: not in front, nothing is asked; locked neither.
        screen.pause().stop()
        later(minute)
        running += 100 * minute
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofMillis(100 * minute))
        org.robolectric.shadows.ShadowLooper.idleMainLooper()
        assertTrue(account.copiesHidden())
        assertEquals("not in front", first + 4, asked())
        Session.lock()
        Session.askOnArrival = false
        screen.restart().resume() // as the phone does: after a bare start() the next stop() would not reach the app
        later(minute)
        assertEquals("locked", first + 4, asked())
        assertTrue(shown === account.door)
        Session.open(ByteArray(32) { 7 })
        Recover.known(true) // the return to the front read the test phone's own network, which is never validated (Recovery R7)
        Recover.mark(token, true) // as Chat or Mail with the offline sentence
        Recover.arrived()
        later(1_000)
        until(first + 5, "past the hours: at the pass")
        assertTrue("no answer: the same screen", shown === account.door)
        later(7_000)
        until(first + 6, "about 5 seconds")
        val versions = versions()
        server.bootstrapStatus = 200
        later(17_000)
        until(first + 7, "about 15 seconds")
        assertFalse("open again", account.copiesHidden())
        assertEquals("Chat and Mail look at once", versions.map { it + 1 }, versions())
    }

    /** Recovery R7: a network known to be lost gets no question, so a long time without it never slows the first one after it. */
    @Test
    fun aReturnLongPastTheHoursAsksAtItsOwnPass() = onTheOpenScreen {
        val first = asked()
        Recover.network(true)
        Recover.network(false)
        server.bootstrapStatus = 503 // no answer, as without a network
        Recover.mark(token, true)
        jump(180 * minute + 1)
        assertTrue(account.copiesHidden())
        repeat(6) {
            later(5 * minute)
            Recover.arrived() // the app left and came back: a pass also without a network
            later(1_000)
            Thread.sleep(50)
        }
        idle()
        assertEquals("30 minutes past the hours without a network: nothing is asked", first, asked())
        server.bootstrapStatus = 200
        Recover.network(true)
        later(3_000)
        until(first + 1, "the network is back: at that pass")
        assertFalse(account.copiesHidden())
    }

    /** Past the hours, a network that comes and goes: its real questions without an answer still slow the next ones. */
    @Test
    fun aNetworkThatComesAndGoesPastTheHoursIsStillSlowedDown() = onTheOpenScreen {
        val first = asked()
        server.bootstrapStatus = 503
        Recover.network(true)
        Recover.network(false)
        jump(180 * minute + 1)
        assertTrue(account.copiesHidden())
        fun back() {
            Recover.network(false)
            later(2_000)
            Recover.network(true)
            later(3_000)
        }
        back()
        until(first + 1, "the first return")
        back()
        until(first + 2, "about 5 seconds later")
        back()
        Thread.sleep(200)
        idle()
        assertEquals("5 seconds after the second: it waits", first + 2, asked())
        later(6_000)
        back()
        until(first + 3, "about 15 seconds after the second")
        repeat(6) { back() }
        Thread.sleep(200)
        idle()
        assertEquals("half a minute of coming and going: nothing", first + 3, asked())
    }

    /** An unlock's own question is not lost to one the open app asked for by itself: it goes when that one ended. */
    private fun unlockWhileOneIsHeld(pastTheHours: Boolean) = onTheOpenScreen {
        Recover.network(true)
        Recover.network(false)
        jump((if (pastTheHours) 181 else 10) * minute)
        assertEquals(pastTheHours, account.copiesHidden())
        val first = asked()
        val used = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).getLong(Account.LAST_USED_SINCE_BOOT, -1)
        val held = java.util.concurrent.CountDownLatch(1)
        server.gateS = 30
        server.gate = SignIn.BOOTSTRAP to held
        val before = server.gateWaits.get()
        Recover.network(true)
        later(3_000)
        until("the app's own question waits at the server") { idle(); server.gateWaits.get() > before }
        Session.lock()
        later(1_000)
        unlock()
        later(1_000)
        assertEquals("one is on its way, the unlock's waits", first + 1, asked())
        held.countDown()
        until(first + 2, "the unlock's question went too")
        assertTrue("${account.door}", account.door is Door.In)
        assertFalse(account.copiesHidden())
        assertTrue("and it was a normal one: a use", app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).getLong(Account.LAST_USED_SINCE_BOOT, -1) > used)
    }

    @Test
    fun anUnlocksQuestionIsNotLostWithinTheHours() = unlockWhileOneIsHeld(pastTheHours = false)

    @Test
    fun anUnlocksQuestionIsNotLostPastTheHours() = unlockWhileOneIsHeld(pastTheHours = true)

    /** S34: only the person's opening is a use. A tablet left open does not renew its days by the questions it asks itself. */
    @Test
    fun theOpenAppsOwnQuestionIsNoUse() = Pretend().use { server ->
        boot = 1
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        val prefs = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        fun use() = listOf(Account.LAST_USED, Account.LAST_USED_WALL, Account.LAST_USED_SINCE_BOOT).map { prefs.getLong(it, -1) }
        val opened = use()
        repeat(4) { day ->
            running += 86_400_000L
            wall += 86_400_000L
            server.bootstrapStatus = if (day == 1 || day == 3) 503 else 200
            account.start(byItself = true)
            assertEquals("day ${day + 1}: not a use", opened, use())
        }
        assertTrue("still open: the fourth day brought no answer", account.door is Door.In)
        assertEquals(running - 86_400_000L, account.answeredAt())
        Session.lock()
        assertFalse("the next opening, 4 days after the last one", open(account))
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
    }

    /** S34: an answer the open app asked for checks the days all the same: past them the sign-in ends as at an unlock. */
    @Test
    fun theOpenAppsOwnAnswerEndsAKeyUnusedForTooLong() = Pretend().use { server ->
        boot = 1
        server.settings = """{"key_unused_days": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        running += 3 * 86_400_000L
        wall += 3 * 86_400_000L
        account.start(byItself = true)
        assertTrue("the third day is within them", account.door is Door.In)
        running += 1
        wall += 1
        account.start(byItself = true)
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
        assertNull("the tokens go", stored(Account.TOKENS))
        until("the server is told, as at a sign-out") { server.revoked > 0 }
    }

    /**
     * S34 (the owner's review of #548): the phone restarted with a clock days behind and was unlocked without signal, so by
     * its own clock the key was still within its days. The answer the open app then asks for brings the server's time.
     */
    @Test
    fun afterARestartWithAWrongClockTheOpenAppsOwnAnswerDecides() = Pretend().use { server ->
        boot = 1
        server.settings = """{"key_unused_days": 3}"""
        signedInAndOpen(server).let { first -> until("the start answer is used") { first.door is Door.In } }
        Session.lock()
        // Four days later; the phone's clock says one hour.
        val day4 = wall + 4 * 86_400_000L
        server.serverNow = { day4 }
        boot = 2
        running = 1_000L
        wall += 3_600_000L
        val account = account(server)
        server.bootstrapStatus = 503
        assertTrue(open(account))
        account.start()
        assertTrue("without signal, by the phone's clock: the kept start", account.door is Door.In)
        server.bootstrapStatus = 200
        account.start(byItself = true)
        assertEquals(Door.Out(SignInFailure.UNUSED.sentence), account.door)
    }

    /** B46 with S34: after a restart the clock is not believed before the last answer, also one that was no use. */
    @Test
    fun aClockSetBackBehindTheOpenAppsOwnAnswerIsNotBelieved() = Pretend().use { server ->
        boot = 1
        server.settings = """{"offline_lock_hours": 3}"""
        val account = signedInAndOpen(server)
        until("the start answer is used") { account.door is Door.In }
        running += 2 * 86_400_000L
        wall += 2 * 86_400_000L
        account.start(byItself = true)
        assertFalse(account.copiesHidden())
        boot = 2
        running = 1_000L
        wall += 3_600_000L
        assertFalse("an honest restart an hour later", account.copiesHidden())
        wall -= 86_400_000L // after the last opening, before the last answer
        assertTrue(account.copiesHidden())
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

    /** P323: the app stopped by the phone after a step of the wipe (played by this exception from the step's end). */
    private class Stopped : RuntimeException()

    /** How many steps a wipe has: counted on a sign-out of its own. */
    private fun wipeSteps(server: Pretend): Int {
        val account = signedInAndOpen(server)
        var steps = 0
        Account.afterWipeStep = { steps = it + 1 }
        account.signOut(null)
        Account.afterWipeStep = {}
        return steps
    }

    /** P336: every kind of file the speed records have. */
    private fun speedFiles() = PhoneReports.speedDir(app).let { dir ->
        dir.mkdirs()
        for (name in listOf("state", "pause", "1-5-rows.bin", "batch-1-5.bin")) File(dir, name).writeText("x")
    }

    /** P384: where the app's own update is loaded, and a begun one. */
    private val updateFolder get() = File(app.noBackupFilesDir, "update")

    private fun begunUpdate() {
        updateFolder.mkdirs()
        File(updateFolder, "${"a".repeat(64)}.apk").writeText("part")
        assertTrue(displaySettings(app).edit().putString("update-wanted", "a".repeat(64)).putString("update-refused", "${"b".repeat(64)} OTHER_KEY 35").commit())
    }

    /** P349: where the person's own face is kept; beside it the plain files with its times and with the role answer. */
    private val ownFace get() = File(app.noBackupFilesDir, "own-face/own.sealed")

    /** P349: this person's own face on the phone, as the app keeps it: their yes in the safe, the server's answer sealed, its times, the role answer. */
    private fun keepOwnFace(server: Pretend, account: Account) {
        val random = java.util.Random(1)
        val numbers = java.nio.ByteBuffer.allocate(2048).order(java.nio.ByteOrder.LITTLE_ENDIAN).apply { repeat(512) { putFloat(random.nextGaussian().toFloat()) } }.array()
        val answer = 200 to """{"message": {"user": "${server.user}", "registered": true, "employee": "EMP-0001", "version": "7", "model_id": "${OwnFace.MODEL_ID}",
            "templates": ["${java.util.Base64.getEncoder().encodeToString(numbers)}"], "match_line": 0.6, "wipe_after_days": 3}}"""
        server.scripted[OwnFace.CALL] = ArrayDeque(List(3) { answer }) // the start's own look may ask too
        OwnFaceKeep.set(app, OwnFace.Offer(OwnFace.CONSENT, "4"), server.user, FaceLine.of(account))
        assertTrue(Safe(app).put(OwnFaceKeep.CONSENT, "yes\n" + OwnFace.CONSENT))
        OwnFaceKeep.refreshNow(app)
        OwnFaceKeep.faceWork(app, false)
        assertTrue("the own face is kept", ownFace.exists())
        assertTrue("with its times", plain("own-face").isNotEmpty())
        assertTrue("and the role answer", plain("own-face-work").isNotEmpty())
    }

    /** P349: nothing of the own face is left; its yes was in the safe. */
    private fun assertNoOwnFace(why: String) {
        assertFalse("$why: the own face is gone", ownFace.parentFile!!.exists())
        assertEquals("$why: its times are gone", nothing, plain("own-face"))
        assertEquals("$why: the role answer is gone", nothing, plain("own-face-work"))
    }

    /** P349: the time since the phone started, as the own face's days read it. */
    private inner class OwnFaceDays(var up: Long = 1_000L) : com.example.erp.face.FaceClock {
        override fun wall(context: Context) = wall
        override fun up(context: Context) = up
        override fun boot(context: Context) = 3
        override fun networkNow(context: Context): Long? = null
    }

    /** P349 (review of 0e17bbebb): a sign-in that ended by itself takes the own face; the yes stays for the same person's next one. */
    @Test
    fun p349_theEndOfASignInTakesTheOwnFaceAndKeepsTheYes() = Pretend().use { server ->
        val ends = mapOf<String, (Account) -> Unit>(
            "a bare 401" to { a -> serverEndsIt(server, a) },
            "too long unused" to { a -> wall += 40 * 86_400_000L; a.start() },
        )
        for ((why, end) in ends) {
            val account = signedInAndOpen(server)
            until("in") { account.door is Door.In }
            keepOwnFace(server, account)
            end(account)
            assertTrue("$why: signed out", account.door is Door.Out)
            assertFalse("$why: the own face is gone", ownFace.exists())
            assertEquals("$why: the yes stays", "yes\n" + OwnFace.CONSENT, Safe(app).get(OwnFaceKeep.CONSENT))
        }
    }

    /** P349: a phone without signal, opened every day: the offline limit's door comes first, and the own face goes all the same once its days passed. */
    @Test
    fun p349_theOwnFacePastItsDaysGoesBehindTheOfflineDoor() = Pretend().use { server ->
        val days = OwnFaceDays()
        OwnFaceKeep.clock = days
        val account = offlineAfterAnAnswer(server)
        assertTrue(open(account))
        keepOwnFace(server, account)
        running += 3 * 3_600_000L + 1
        fun openedAfter(d: Int) {
            days.up += d * 86_400_000L
            account.start()
            assertEquals(offlineStuck, account.door)
        }
        openedAfter(1)
        Thread.sleep(300)
        assertTrue("within its days", ownFace.exists())
        openedAfter(2)
        until("the own face goes") { !ownFace.exists() }
    }

    /** P349: and when the app's process starts (a push, an alarm, the icon), locked and before any answer. */
    @Test
    fun p349_theOwnFacePastItsDaysGoesWhenTheProcessStarts() = Pretend().use { server ->
        val days = OwnFaceDays()
        OwnFaceKeep.clock = days
        keepOwnFace(server, signedInAndOpen(server))
        OwnFaceKeep.upAtAnswer = null
        days.up += 3 * 86_400_000L
        startAgain()
        until("the own face goes") { !ownFace.exists() }
        assertFalse("and nothing else was wiped", Account.wipeDue(app))
        assertTrue(storedRaw().isNotEmpty())
    }

    /** P349: a sign-out while a start answer is on its last lines: that answer leaves no role answer and no offer behind the wipe. */
    @Test
    fun p349_aStartAnswerDuringTheSignOutLeavesNothingOfTheOwnFace() = Pretend().use { server ->
        val beforeLast = wipeSteps(server) - 2
        val account = signedInAndOpen(server)
        until("in") { account.door is Door.In }
        server.scripted[SignIn.REGISTER_PHONE] = ArrayDeque(listOf(503 to "{}"))
        account.alertsAt("address-1") // refused once, so the next start tells it again
        val told = java.util.concurrent.CountDownLatch(1)
        val goOn = java.util.concurrent.CountDownLatch(1)
        val wiping = java.util.concurrent.CountDownLatch(1)
        val finish = java.util.concurrent.CountDownLatch(1)
        val before = server.asked.count { it == SignIn.REGISTER_PHONE }
        lateinit var starting: Thread
        account.onChange = {
            // After the door was set, just before the own face's lines.
            if (Thread.currentThread() === starting && server.asked.count { it == SignIn.REGISTER_PHONE } > before) {
                told.countDown()
                goOn.await(5, java.util.concurrent.TimeUnit.SECONDS)
            }
        }
        starting = Thread { account.start() }.apply { isDaemon = true; start() }
        assertTrue("the answer is held", told.await(5, java.util.concurrent.TimeUnit.SECONDS))
        // The wipe is held before its last step, still under the account's lock: the face step is done, the person still named.
        var steps = 0
        Account.afterWipeStep = { steps = it; if (it == beforeLast) { wiping.countDown(); finish.await(5, java.util.concurrent.TimeUnit.SECONDS) } }
        val out = Thread { account.signOut(null) }.apply { isDaemon = true; start() }
        assertTrue("the wipe is held, after step $steps", wiping.await(5, java.util.concurrent.TimeUnit.SECONDS))
        goOn.countDown()
        until("the start waits for the wipe, or ran past it") { starting.state == Thread.State.BLOCKED || !starting.isAlive }
        finish.countDown()
        out.join(5_000)
        starting.join(5_000)
        assertFalse(starting.isAlive || out.isAlive)
        assertEquals("no role answer after the wipe", nothing, plain("own-face-work"))
        assertNull("no offer either", OwnFaceKeep.offer)
        assertTrue(account.door is Door.Out)
    }

    /** What a finished wipe leaves: nothing of the person, no note, and no sign-in that can be taken up again. */
    private fun assertWiped(next: Account, why: String) {
        assertFalse("$why: the note is gone", Account.wipeDue(app))
        assertNull("$why: nobody", next.user)
        assertEquals("$why: the safe is empty", nothing, storedRaw())
        assertEquals("$why: the plain file is empty", nothing, plain(Account.FILE))
        assertFalse("$why: the lock's key is gone", plain("lock").containsKey(PhoneLock.WRAPPED))
        assertNull("$why: the sign-up's record is gone", SignupStore(app).name)
        assertFalse("$why: the speed records are gone (P336)", PhoneReports.speedDir(app).exists())
        assertFalse("$why: the kept site maps are gone (P298)", ServerSiteMaps.dir(app).exists())
        assertEquals("$why: no drawn fence is said to wait (P298)", 0, DrawnWaiting.count)
        assertNoOwnFace(why)
        assertFalse("$why: the update's folder is gone (P384)", updateFolder.exists())
        assertFalse("$why: no update is asked for (P384)", displaySettings(app).contains("update-wanted"))
        assertFalse("$why: nor one called refused (P384)", displaySettings(app).contains("update-refused"))
        // Condition 2: the stored sign-in is never taken up again, even with the fingerprint matched.
        assertFalse("$why: no sign-in resumes", open(next))
        assertTrue("$why: the door is out", next.door is Door.Out)
    }

    /** P323: a wipe stopped after any one of its steps is finished at the next start, before the account is used. */
    @Test
    fun p323_aWipeStoppedAfterAnyStepIsFinishedAtTheNextStart() = Pretend().use { server ->
        val steps = wipeSteps(server)
        assertTrue("the wipe has its steps: $steps", steps >= 20)
        for (stop in 0 until steps) {
            val account = signedInAndOpen(server)
            SignupStore(app).making("a@example.com", byteArrayOf(1, 2, 3))
            speedFiles()
            keptSiteMap()
            assertTrue(Safe(app).put(ServerWalk.DRAWN, "[]")) // P298: a signed fence that still waits
            DrawnWaiting.count = 1
            keepOwnFace(server, account)
            begunUpdate()
            Account.afterWipeStep = { if (it == stop) throw Stopped() }
            assertTrue("stopped after step $stop", runCatching { account.signOut(null) }.exceptionOrNull() is Stopped)
            Account.afterWipeStep = {}
            assertTrue("step $stop: the note stays", Account.wipeDue(app))
            Session.lock() // the process is gone: nothing open, nothing in memory of that account
            assertWiped(account(server), "stopped after step $stop")
        }
    }

    /** P323: a sign-out that ends normally leaves no note, and every step ran. */
    @Test
    fun p323_aNormalSignOutLeavesNoNote() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        var ran = -1
        Account.afterWipeStep = { ran = it }
        account.signOut(null)
        assertFalse(Account.wipeDue(app))
        assertEquals(Account.SIGNED_OUT, (account.door as Door.Out).why)
        assertEquals("every step ran", wipeSteps(server) - 1, ran)
    }

    /**
     * The lock's key is not found below Android 12 (no answer): an ending by the server that reaches the open app erases as ever,
     * and so does a sign-out, open or locked. While the app is locked no signed call leaves, so no such order can arrive then.
     */
    @Test
    fun theServersEndingAndASignOutEraseWhileTheLocksKeyGivesNoAnswer() = onAndroid(30) {
        for (order in listOf("account_disabled", "no_access", "sign-out", "sign-out while locked")) Pretend().use { server ->
            val chipBefore = SendSafe.chip
            SendSafe.chip = PlayedChip()
            try {
                OutboxStoreTest.newStore()
                val account = signedInAndOpen(server)
                until("$order: in") { account.door is Door.In }
                app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, android.util.Base64.encodeToString(ByteArray(60), android.util.Base64.NO_WRAP)).commit()
                PlayedKeys.holds = { throw PlayedKeys.fault() } // "not found" would lock the open app
                assertEquals(order, KeyState.PRESENT, PhoneLock(app).state())
                assertNull("$order: no answer", SendJob.lockKeyNow(app))
                seedSecondSafe()
                val faces = File(app.noBackupFilesDir, "face-phone/faces.sealed").apply { parentFile!!.mkdirs(); writeText("sealed") }
                when (order) {
                    "account_disabled" -> {
                        server.valid.clear()
                        server.tokenCode = order
                        account.reader.call(ping, emptyMap(), callId)
                    }
                    "no_access" -> {
                        server.bootstrapStatus = 403
                        server.bootstrapCode = order
                        account.start()
                    }
                    else -> {
                        if ("locked" in order) {
                            PlayedKeys.holds = { null }
                            assertEquals(order, KeyState.PRESENT, PhoneLock(app).state())
                            assertFalse("$order: the look locked it", Session.isOpen)
                            server.requests.clear()
                            account.reader.call(ping, emptyMap(), callId)
                            assertTrue("locked: nothing is asked, so nothing can be ordered", server.requests.none { it.path.endsWith(ping) })
                            assertTrue("locked: all stays", faces.exists())
                        }
                        account.signOut(null)
                        assertEquals(order, Account.SIGNED_OUT, (account.door as Door.Out).why)
                        assertFalse("$order: finished", Account.wipeDue(app))
                        assertFalse("$order: the lock's file is empty", PhoneLock.hasKey(app))
                    }
                }
                assertFalse("$order: the faces went", faces.exists())
                // `no_access` keeps the sign-in, as ever (B70: a restart follows the server's last word); what was granted goes.
                assertEquals("$order: the sign-in", order == "no_access", Account.TOKENS in storedRaw())
                assertFalse("$order: the kept start answer went", Account.START in storedRaw())
                assertNull("$order: the send-only token went", SendBox.token(app))
                Session.lock()
                PhoneLock(app).forget()
            } finally {
                SendSafe.chip = chipBefore
            }
        }
    }

    /** P323: a start without a note changes nothing: the person stays signed in. */
    @Test
    fun p323_aStartWithoutANoteChangesNothing() = Pretend().use { server ->
        signedInAndOpen(server)
        Session.lock()
        val next = account(server)
        assertFalse(Account.wipeDue(app))
        assertEquals("a@example.com", next.user)
        assertEquals(setOf(Account.TOKENS, Account.START), storedRaw().keys)
        assertTrue("the sign-in is taken up again", open(next))
    }

    /**
     * P323 (owner's condition 2): the app's process start ([ErpApp], which Android runs before any screen, the send job,
     * an alert or a receiver) finishes a stopped wipe by itself, before anything asks for the account.
     */
    @Test
    fun p323_theProcessStartFinishesTheWipeBeforeAnyPartRuns() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        SignupStore(app).making("a@example.com", byteArrayOf(1, 2, 3))
        Account.afterWipeStep = { if (it == 0) throw Stopped() }
        assertTrue(runCatching { account.signOut(null) }.exceptionOrNull() is Stopped)
        Account.afterWipeStep = {}
        Session.lock()
        assertTrue("left: the tokens", storedRaw().isNotEmpty())
        // A new process: no account made yet.
        val one = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
        val before = one.get(null)
        one.set(null, null)
        try {
            (app as ErpApp).onCreate()
            assertFalse("finished at the process start", Account.wipeDue(app))
            assertEquals("the safe is empty", nothing, storedRaw())
            assertEquals("the plain file is empty", nothing, plain(Account.FILE))
            assertNull("the sign-up's record is gone", SignupStore(app).name)
            assertNull("the send-only token is gone", SendBox.token(app))
        } finally {
            one.set(null, before)
        }
    }

    /** P323 (round-2 audit R2-2): a step that throws, played by this exception from inside the step. */
    private class Broken : RuntimeException()

    /**
     * P323 (round-2 audit R2-2, proposal H): a step that throws, at a sign-out and again at every start, never stops the
     * app nor the other steps; the note stays, so the wipe runs again at the next start and finishes once the step works.
     */
    @Test
    fun p323_aThrowingStepNeverCrashesTheStartAndTheOtherStepsStillRun() = Pretend().use { server ->
        val steps = wipeSteps(server)
        for (bad in 0 until steps) {
            val account = signedInAndOpen(server)
            SignupStore(app).making("a@example.com", byteArrayOf(1, 2, 3))
            keptSiteMap()
            assertTrue(Safe(app).put(ServerWalk.DRAWN, "[]")) // P298: a signed fence that still waits
            DrawnWaiting.count = 1
            keepOwnFace(server, account)
            begunUpdate()
            val ran = mutableListOf<Int>()
            Account.afterWipeStep = { ran += it }
            Account.wipeStepFault = { if (it == bad) throw Broken() }
            account.signOut(null) // does not throw
            assertEquals("step $bad broken: not called done", Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
            assertEquals("step $bad broken at the sign-out: every step ran", (0 until steps).toList(), ran)
            // P298 (Opus review of 00ba1dffb, 2 and 3): without the lock's step, which empties the safe and all that goes with
            // it, the account's own steps do it.
            if (bad == 1) {
                assertFalse("the maps' own step", ServerSiteMaps.dir(app).exists())
                assertEquals("the memory's own step", 0, DrawnWaiting.count)
            }
            assertTrue("step $bad broken at the sign-out: the note stays", Account.wipeDue(app))
            assertNoOwnFace("step $bad broken at the sign-out") // P349: two steps delete it, so one broken step never keeps it
            // The next start, with the step still broken: no crash, every step runs again, the note stays.
            Session.lock()
            ran.clear()
            account(server)
            assertEquals("step $bad broken at the start: every step ran", (0 until steps).toList(), ran)
            assertTrue("step $bad broken at the start: the note stays", Account.wipeDue(app))
            // The start after, with the step working again: the wipe is finished.
            Account.afterWipeStep = {}
            Account.wipeStepFault = {}
            Session.lock()
            assertWiped(account(server), "step $bad broken, then working")
        }
    }

    /**
     * P323 (Opus review of 73c687413): the safe's wipe stops half-way with an error, after the key went and before the
     * safe's file is cleared. In the same process nothing of the earlier person is handed out or taken up again, the door
     * stays out, and the next start finishes the wipe.
     */
    @Test
    fun p323_aWipeStoppedHalfWayInTheLockLeavesNothingToTakeUp() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        keepOwnFace(server, account)
        Safe.wipeFault = { throw Broken() }
        try {
            account.signOut(null)
        } finally {
            Safe.wipeFault = {}
        }
        assertTrue("the note stays", Account.wipeDue(app))
        assertEquals("the sign-out says it is not finished", Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        assertNoOwnFace("stopped half-way in the lock, at the sign-out")
        val tokens = Account::class.java.getDeclaredMethod("tokens").apply { isAccessible = true }
        assertNull("no pair handed out", tokens.invoke(account))
        assertFalse("no sign-in taken up", account.opened())
        assertTrue("the door stays out", account.door is Door.Out)
        assertFalse("not even with the fingerprint matched", open(account))
        assertTrue("the door still out", account.door is Door.Out)
        Session.lock()
        assertWiped(account(server), "stopped half-way in the lock")
    }

    /**
     * P323 (Opus re-review of a508a5c75, 1): a wipe that cannot finish starts no sign-in, in the same process and at the
     * next start: each new sign-in runs it again first, the door says it is not finished (no endless "Busy"), and the
     * sign-in starts once the step works again.
     */
    @Test
    fun p323_anUnfinishedWipeStartsNoSignInUntilItIsFinished() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        Account.wipeStepFault = { if (it == 3) throw Broken() }
        account.signOut(null)
        assertTrue(Account.wipeDue(app))
        var runs = 0
        Account.afterWipeStep = { if (it == 0) runs++ }
        assertNull("same process: no sign-in started", account.begin())
        assertEquals("the wipe ran again first", 1, runs)
        assertEquals(Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        Session.lock()
        val next = account(server)
        assertEquals("next start: the wipe ran again", 2, runs)
        assertEquals("next start: the door says so", Account.SIGNOUT_UNFINISHED, (next.door as Door.Out).why)
        assertNull("next start: no sign-in started", next.begin())
        Account.wipeStepFault = {}
        assertNotNull("the step works again: the wipe finishes, then the sign-in starts", next.begin())
        assertFalse(Account.wipeDue(app))
        assertTrue(next.door is Door.Out)
    }

    /** P323 (Opus re-review of a508a5c75, 1): a sign-in's return while a wipe cannot finish signs nobody in. */
    @Test
    fun p323_aReturnWhileAWipeCannotFinishSignsNobodyIn() = Pretend().use { server ->
        val account = account(server)
        val address = account.begin()!!
        server.challenge = param(address, "code_challenge")
        // A wipe left unfinished meanwhile (its note), with a step that still fails.
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit()
        Account.wipeStepFault = { if (it == 3) throw Broken() }
        account.returned(server.config.returnAddress + "?code=code-1&state=" + param(address, "state"))
        assertEquals(Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        assertNull("nobody signed in", account.user)
        assertFalse("the code was never exchanged", SignIn.TOKEN in server.asked)
        assertTrue(Account.wipeDue(app))
    }

    /** P323 (Opus re-review of a508a5c75, 1): no key for another person while the earlier person's wipe cannot finish. */
    @Test
    fun p323_noKeyForAnotherPersonWhileTheWipeCannotFinish() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        Account.wipeStepFault = { if (it == 3) throw Broken() }
        assertFalse(account.forgetEarlier("b@example.com"))
        assertEquals(Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        assertTrue(Account.wipeDue(app))
        Account.wipeStepFault = {}
        assertTrue("finished first; nobody is left", account.forgetEarlier("b@example.com"))
        assertFalse(Account.wipeDue(app))
    }

    /**
     * P323 (Opus re-review of a508a5c75, 4): the lock's forget never ran (its step failed), so the safe keeps its file;
     * with the app opened again the safe can be read, and still no pair and no kept start are handed out.
     */
    @Test
    fun p323_nothingIsHandedOutWhileAWipeIsDueEvenWithTheSafeReadable() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        Account.wipeStepFault = { if (it == 1) throw Broken() }
        account.signOut(null)
        assertTrue(Account.wipeDue(app))
        assertFalse("no sign-in taken up", open(account))
        assertNotNull("the safe is readable: the old pair is still in it", stored(Account.TOKENS))
        val tokens = Account::class.java.getDeclaredMethod("tokens").apply { isAccessible = true }
        assertNull("no pair handed out", tokens.invoke(account))
        assertNull("no kept start handed out", account.keptStart())
    }

    /**
     * P323 (Opus re-review of 8d02ee56a, 2): another person's start answer while the earlier person's wipe fails: nothing
     * of the new person is written or kept, and their new pair is ended at the server.
     */
    @Test
    fun p323_anotherPersonThroughAFailingWipeIsNeverSignedInAndTheirPairIsEnded() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        serverEndsIt(server, account)
        val revokedBefore = server.revoked
        server.user = "b@example.com"
        Account.wipeStepFault = { if (it == 3) throw Broken() }
        signIn(account, server)
        assertEquals(Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        assertNotEquals("never the new person's", "b@example.com", account.user)
        fun field(name: String) = Account::class.java.getDeclaredField(name).apply { isAccessible = true }.get(account)
        assertNull("no pair kept", field("fresh"))
        assertNull("no start kept", field("freshStart"))
        assertTrue(Account.wipeDue(app))
        val told = System.currentTimeMillis() + 5_000
        while (server.revoked == revokedBefore && System.currentTimeMillis() < told) Thread.sleep(10)
        assertEquals("the new pair was ended on the server", revokedBefore + 1, server.revoked)
    }

    /**
     * P323 (owner's review of 3086bd617, 1): a storage that refuses the note (full): every step still runs, the sign-out
     * says it did not finish, and nobody signs in on this run until a wipe writes and removes the note. The note is really
     * never written here, so only what this run remembers holds it (Opus review of cfa697fe8, 2).
     */
    @Test
    fun p323_aNoteTheStorageRefusesStillWipesEveryStepAndHoldsThisRun() = Pretend().use { server ->
        val steps = wipeSteps(server)
        val again = signedInAndOpen(server)
        Account.noteWritten = { writing, run -> if (writing) false else run() }
        val ran = mutableListOf<Int>()
        Account.afterWipeStep = { ran += it }
        again.signOut(null)
        assertEquals("every step ran", (0 until steps).toList(), ran)
        assertEquals(Account.SIGNOUT_UNFINISHED, (again.door as Door.Out).why)
        assertEquals("the storage has no note", nothing, plain(Account.WIPING))
        assertTrue("held in this run", Account.wipeDue(app))
        assertNull("nobody signs in on this run", again.begin())
        Account.noteWritten = { _, run -> run() }
        assertNotNull("the storage takes it again: the wipe finishes, then the sign-in starts", again.begin())
        assertFalse(Account.wipeDue(app))
    }

    /**
     * P323 (owner's review of 3086bd617, 2): a note the storage keeps after the wipe (its removal refused) would erase the
     * next person's work at the next start: nobody signs in on this run, and the sign-out says it did not finish.
     */
    @Test
    fun p323_aNoteTheStorageKeepsLetsNobodySignInThisRun() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        Account.noteWritten = { writing, run -> run() && writing } // the phone forgets the note, its storage does not
        Account.freeBytes = { 0 }
        account.signOut(null)
        assertFalse("the storage has the note: closing the app does not end the tries", Account.storageFull)
        assertEquals(Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        assertTrue("held in this run", Account.wipeDue(app))
        assertNull("nobody signs in on this run", account.begin())
        Account.noteWritten = { _, run -> run() }
        assertNotNull("the note can go: the wipe finishes, then the sign-in starts", account.begin())
        assertFalse(Account.wipeDue(app))
    }

    /** P323: the space the page's sentence asks about is the phone's own count, and "full" is Android's own 1 MB. */
    @Test
    fun p323_theFreeSpaceIsThePhonesOwnCount() {
        assertEquals(app.dataDir.usableSpace.toDouble(), Account.freeBytes(app).toDouble(), 256.0 * (1L shl 20)) // other work on this computer writes too
        assertEquals(1_048_576L, Account.FULL_BYTES)
    }

    private fun prefsFile(name: String) = File(app.dataDir, "shared_prefs/$name.xml")

    /**
     * P323 (Opus review of cfa697fe8, 2 and 5): a refused note is tried again at once, and once more after the kept copies'
     * file, the opened files and the kept site maps (P298) are deleted to make room; taken then, the sign-out ends as any other.
     */
    @Test
    fun p323_aRefusedNoteIsTriedAgainAndOnceMoreAfterMakingRoom() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        assertTrue(Safe(app, Safe.COPIES).put("copy-1", "{}"))
        val opened = File(DriveOpen.root(app), "one/plan.pdf").apply { parentFile!!.mkdirs(); writeText("x") }
        val maps = keptSiteMap()
        val there = mutableListOf<List<Boolean>>()
        var mark = true // the sign-out's own mark (P331) is written first
        Account.noteWritten = { writing, run ->
            if (!writing || mark) run().also { mark = false } else {
                there += listOf(prefsFile(Safe.COPIES).exists(), opened.exists(), maps.exists())
                there.size == 3 && run()
            }
        }
        account.signOut(null)
        assertEquals("the copies' file, the opened file and the site maps at each try", listOf(true, true, false).map { kept -> List(3) { kept } }, there)
        assertEquals("taken before the steps: an ordinary sign-out", Account.SIGNED_OUT, (account.door as Door.Out).why)
        assertFalse(Account.wipeDue(app))
    }

    /**
     * P323 (Opus review of cfa697fe8, 1): a note refused before the steps is written after them, so the next start finishes
     * the wipe although this run's memory is gone.
     */
    @Test
    fun p323_aNoteRefusedBeforeTheStepsIsWrittenAfterThemForTheNextStart() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        var tries = -1 // the sign-out's own mark (P331) is written first
        Account.noteWritten = { writing, run -> if (writing && ++tries in 1..3) false else run() }
        Account.wipeStepFault = { if (it == 1) throw Broken() } // so something is left for the next start
        Account.freeBytes = { 0 }
        account.signOut(null)
        assertFalse("written after the steps", Account.storageFull)
        assertEquals("three tries before the steps, one after", 4, tries)
        assertEquals("the storage has the note", true, plain(Account.WIPING)[Account.WIPE_STARTED])
        assertEquals(Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        assertTrue("left: the tokens", storedRaw().isNotEmpty())
        Account.wipeStepFault = {}
        Account.noteStuck = false // the process is gone, and what it remembered
        Session.lock()
        assertWiped(account(server), "noted after the steps")
    }

    /**
     * P323 (Opus review of cfa697fe8, 1): "the account names a person and the lock's key is gone" is also what these
     * ordinary phones look like, so it is never taken for a wipe that is due: nothing is wiped at their start.
     */
    @Test
    fun p323_aPhoneWithoutTheLocksKeyIsNeverTakenForADueWipe() = Pretend().use { server ->
        var ran = 0
        Account.afterWipeStep = { ran++ }
        fun starts(why: String, user: String?) {
            Session.lock()
            val next = account(server)
            assertFalse("$why: no key", PhoneLock.hasKey(app))
            assertFalse("$why: no wipe due", Account.wipeDue(app))
            assertEquals("$why: no step ran", 0, ran)
            assertEquals("$why: the person stays", user, next.user)
        }
        starts("newly installed", null)
        signIn(account(server), server)
        starts("signed in, the app closed before the key was made", "a@example.com")
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.LOSS, KeyLoss.MISSES.name).commit()
        starts("the key erased", "a@example.com")
        PhoneLock(app).forgetLoss()
        starts("a new key asked for, not made yet", "a@example.com")
    }

    /** A folder that cannot be deleted whole: a folder in it lets nothing go (Linux, not as root: the build machines). Returns its end. */
    private fun stuck(dir: File): () -> Unit {
        val held = File(dir, "held").apply { mkdirs() }
        File(held, "left").writeText("x")
        held.setWritable(false)
        return { held.setWritable(true) }
    }

    /** A plain file whose writes the storage really refuses (a folder stands in its place). Returns its end. */
    private fun refusing(name: String): () -> Unit {
        plain(name) // read before: only the writes fail
        val xml = prefsFile(name)
        val backup = File(xml.path + ".bak")
        xml.delete()
        File(xml, "left").mkdirs()
        backup.mkdirs()
        return { backup.delete(); xml.deleteRecursively() }
    }

    /**
     * P323 (Opus review of cfa697fe8, 3): each part of the wipe that really could not be done keeps the note and the
     * sign-out says so; once it can, the next start finishes.
     */
    @Test
    fun p323_aPartThatCouldNotBeDoneKeepsTheNoteAndTheSignOutSaysSo() = Pretend().use { server ->
        val parts = mapOf(
            "the safe" to { refusing(Safe.FILE) },
            "the private network's folder" to { stuck(File(app.noBackupFilesDir, "pn")) },
            "the proof photos" to { stuck(File(app.noBackupFilesDir, "proof-photos")) },
            "the send copies" to { stuck(File(app.noBackupFilesDir, "send-items")) },
            "the face folder" to { stuck(File(app.filesDir, "face")) },
            "the downloaded faces' folder" to { stuck(File(app.noBackupFilesDir, "face-phone")) },
            "the downloaded faces' last step" to { refusing("face-phone") },
            "the chat store" to { stuck(ChatStore.dir(app)) },
            "the account's plain file" to { refusing(Account.FILE) },
            "the opened files" to { stuck(DriveOpen.root(app)) },
            "the speed records" to { speedFiles(); stuck(PhoneReports.speedDir(app)) }, // P336
            "the phone reports" to { stuck(File(app.noBackupFilesDir, "phone-reports")) },
            "the kept site maps (P298)" to { stuck(ServerSiteMaps.dir(app)) },
            "the own face's folder" to { stuck(ownFace.parentFile!!) }, // P349
            "the own face's times" to { refusing("own-face") },
            "the own face's role answer" to { refusing("own-face-work") },
        )
        for ((part, block) in parts) {
            val account = signedInAndOpen(server)
            keepOwnFace(server, account)
            val end = block()
            try {
                account.signOut(null)
            } finally {
                end()
            }
            assertEquals("$part: not called done", Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
            assertTrue("$part: the note stays", Account.wipeDue(app))
            Session.lock()
            assertWiped(account(server), "$part, then possible")
        }
    }

    /**
     * P323 (Opus review of cfa697fe8, 4): the safe's wipe throws; the app's sign-in key, the lock's file and the alerts
     * (after the receiver's key) go all the same, and the sign-out is not called done.
     */
    @Test
    fun p323_theKeysAndTheAlertsGoEvenWhenTheSafesWipeThrows() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val files = listOf(AppKey.FILE, "alerts")
        for (file in files) app.getSharedPreferences(file, Context.MODE_PRIVATE).edit().putString("left", "x").commit()
        Safe.wipeFault = { throw Broken() }
        account.signOut(null)
        for (file in files) assertEquals("$file is empty", nothing, plain(file))
        assertFalse("the lock's key is gone", PhoneLock.hasKey(app))
        assertEquals(Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
        assertTrue("the note stays", Account.wipeDue(app))
    }

    /**
     * P323 with P331 (Opus review of 9cd367587): a sign-out's wipe that failed keeps the sign-out's mark, and nothing else of
     * the person. The next start then wipes again although the storage never took the wipe's note, and says it is done.
     * Another person's wipe has no mark and stays silent.
     */
    @Test
    fun p323_aFailedSignOutKeepsItsMarkSoTheNextStartFinishesAndSaysSo() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        var marked = false
        Account.noteWritten = { writing, run -> if (writing && marked) false else run().also { marked = true } } // the mark, then no note
        Account.wipeStepFault = { if (it == 5) throw Broken() }
        account.signOut(null)
        assertEquals("the mark alone", mapOf<String, Any?>(Account.SIGN_OUT_DUE to true), plain(Account.FILE))
        assertNull("no note", plain(Account.WIPING)[Account.WIPE_STARTED])
        Account.wipeStepFault = {}
        Account.noteWritten = { _, run -> run() }
        var ran = 0
        Account.afterWipeStep = { ran++ }
        startAgain()
        assertTrue("wiped again", ran > 0)
        assertEquals(Door.Out(Account.SIGNED_OUT), (oneAccount.get(null) as Account).door)
        assertFalse(Account.signOutDue(app))
        assertEquals(nothing, plain(Account.FILE))

        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, true).commit()
        Account.wipeStepFault = { if (it == 5) throw Broken() }
        startAgain()
        assertEquals("no mark of its own", nothing, plain(Account.FILE))
        Account.wipeStepFault = {}
        startAgain()
        assertFalse(Account.wipeDue(app))
        assertEquals("another person's: silent", Door.Out(null), (oneAccount.get(null) as Account).door)
    }

    /** P323: the app's process starts again: nothing of the last one is in memory. */
    private fun startAgain() {
        Session.lock()
        Account.noteStuck = false
        Account.eraseReady = false
        oneAccount.set(null, null)
        (app as ErpApp).onCreate()
    }

    /** P323: a sign-out whose wipe cannot finish: the lock's and the send safe's steps fail, so the safe keeps its file. */
    private fun signOutStuck(server: Pretend): Account {
        val account = signedInAndOpen(server)
        assertTrue(Safe(app).put(OutboxStore.NAME, "[]"))
        Account.wipeStepFault = { if (it == 1 || it == 3) throw Broken() }
        account.signOut(null)
        assertTrue(Account.wipeDue(app))
        return account
    }

    /** P331: the mark of a sign-out the app was closed in. */
    private fun closedAtTheMark() {
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putBoolean(Account.SIGN_OUT_DUE, true).commit()
    }

    private fun failedStarts() = plain(Account.WIPING)[Account.FAILED_STARTS]

    /** P323, the erase button: not after the sign-out nor 1 or 2 failed starts, after 3 and every one after it; a wipe that finishes ends it and the count. */
    @Test
    fun p323_theEraseIsOfferedAfterThreeFailedStartsAndACleanWipeEndsTheCount() = Pretend().use { server ->
        signOutStuck(server)
        assertFalse("not at the sign-out", Account.eraseOffered(app))
        for (start in 1..2) {
            startAgain()
            assertFalse("not after start $start", Account.eraseOffered(app))
            assertEquals(start, failedStarts())
        }
        for (start in 3..5) {
            startAgain()
            assertTrue("after start $start", Account.eraseOffered(app))
        }
        // The wipe is still tried at each start: once it can, the phone is as after any sign-out and nothing is offered.
        Account.wipeStepFault = {}
        startAgain()
        assertFalse("finished", Account.wipeDue(app))
        assertFalse(Account.eraseOffered(app))
        assertEquals("note and count are gone", nothing, plain(Account.WIPING))
        // The next failed sign-out counts from nothing.
        signOutStuck(server)
        for (start in 1..2) {
            startAgain()
            assertFalse("the next sign-out, start $start", Account.eraseOffered(app))
        }
    }

    /** P323: finished inside the same run (a sign-in's own try): the offer ends at once, and a later failed sign-out of that run is not offered it. */
    @Test
    fun p323_aWipeFinishedLaterInTheSameRunEndsTheOffer() = Pretend().use { server ->
        signOutStuck(server)
        repeat(3) { startAgain() }
        assertTrue(Account.eraseOffered(app))
        Account.wipeStepFault = {}
        assertNotNull(account(server).begin())
        assertFalse(Account.eraseOffered(app))
        signOutStuck(server)
        assertFalse("a new sign-out has no failed start yet", Account.eraseOffered(app))
    }

    /**
     * P323: one start counts once, whatever runs the wipe again in it. It is counted before its wipe runs (security review
     * of 22 December 2026), so one that ends before its wipe did counts too.
     */
    @Test
    fun p323_oneStartCountsOnceAlsoWhenItEndsBeforeItsWipe() = Pretend().use { server ->
        signOutStuck(server)
        startAgain()
        assertEquals(1, failedStarts())
        repeat(3) {
            Account.of(app) // a screen made again (rotation), a second activity
            assertNull(account(server).begin()) // each runs the wipe again, which fails again
            Account.finishWipe(app)
        }
        assertEquals("the same process", 1, failedStarts())
        assertFalse(Account.eraseOffered(app))
        Account.afterWipeStep = { if (it == 5) throw Stopped() }
        for (start in 2..3) {
            assertTrue(runCatching { startAgain() }.exceptionOrNull() is Stopped)
            assertEquals("the process ended half-way", start, failedStarts())
        }
        Account.afterWipeStep = {}
        startAgain()
        assertTrue("three starts did not finish it", Account.eraseOffered(app))
    }

    /**
     * P323 (the same review): a wipe that never comes back: after three such starts the fourth no longer waits for it. The
     * signed-out person's lock is still there then, and an approval's signal shows nothing.
     */
    @Test
    fun p323_aWipeThatHangsIsOfferedTheEraseAtTheFourthStart() = Pretend().use { server ->
        signOutStuck(server)
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putInt(Account.FAILED_STARTS, 3).commit() // the phone ended them
        val alerts = app.getSystemService(android.app.NotificationManager::class.java)
        org.robolectric.Shadows.shadowOf(app as android.app.Application).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS)
        alerts.cancelAll()
        val answer = java.util.concurrent.CountDownLatch(1)
        Account.wipeStepFault = { if (it == 1) answer.await(30, java.util.concurrent.TimeUnit.SECONDS) } // the chip does not answer; at most so long, so a broken check fails and never blocks the run
        try {
            startAgain()
            assertTrue(Account.eraseOffered(app))
            assertEquals(4, failedStarts())
            assertNull("the wipe still holds the account", oneAccount.get(null))
            assertTrue(PhoneLock.hasKey(app))
            val alert = com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").addData("v", "2").addData("kind", "approval")
                .addData("needs", "decide").addData("mark", STAND_IN_PAYMENT).addData("about", "payment").build()
            org.robolectric.Robolectric.setupService(AlertService::class.java).apply {
                onMessageReceived(alert)
                onNewToken("another-address")
                onMessageReceived(com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").addData("kind", PhoneReports.KIND).build())
            }
            assertNull("a phone report asks for nobody", PhoneReports.signIn(app, 0))
            assertEquals("no alert for a person who signed out", 0, alerts.activeNotifications.size)
            assertNull("nothing waited for the account", oneAccount.get(null))
        } finally {
            answer.countDown()
        }
        // It answers after all: the wipe finishes and the offer ends.
        val until = System.currentTimeMillis() + 20_000
        while (oneAccount.get(null) == null && System.currentTimeMillis() < until) Thread.sleep(20)
        assertFalse("finished", Account.wipeDue(app))
        assertFalse(Account.eraseOffered(app))
    }

    /** P323 (the same review): from the fourth start on an error of the machine itself (out of memory) leaves the app standing, with the page. */
    @Test
    fun p323_aWipeOutOfMemoryAtTheFourthStartLeavesTheErasePage() = Pretend().use { server ->
        signOutStuck(server)
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putInt(Account.FAILED_STARTS, 3).commit()
        Account.wipeStepFault = { if (it == 1) throw OutOfMemoryError() }
        val before = Thread.getDefaultUncaughtExceptionHandler()
        val ended = CopyOnWriteArrayList<Throwable>()
        Thread.setDefaultUncaughtExceptionHandler { _, e -> ended += e } // on a phone this ends the app
        try {
            startAgain()
        } finally {
            Thread.setDefaultUncaughtExceptionHandler(before)
        }
        assertEquals(emptyList<Throwable>(), ended)
        assertTrue(Account.eraseOffered(app))
    }

    /** P323: a storage that takes no count: never offered on a fresh note, and offered once the note is a day old, so nobody waits for ever. */
    @Test
    fun p323_aCountThatCannotBeWrittenFallsBackOnTheNotesAge() = Pretend().use { server ->
        signOutStuck(server)
        Account.noteWritten = { writing, run -> if (writing) false else run() }
        val note = prefsFile(Account.WIPING)
        assertTrue(note.exists())
        repeat(4) {
            startAgain()
            assertFalse("a fresh note", Account.eraseOffered(app))
        }
        assertNull("nothing was counted", failedStarts())
        assertTrue(note.setLastModified(System.currentTimeMillis() - Account.ERASE_AFTER_MS + 600_000L))
        startAgain()
        assertFalse("almost a day", Account.eraseOffered(app))
        for (off in listOf(-Account.ERASE_AFTER_MS - 60_000L, Account.ERASE_AFTER_MS + 600_000L)) { // a day old; a clock since set back
            assertTrue(note.setLastModified(System.currentTimeMillis() + off))
            startAgain()
            assertTrue("$off", Account.eraseOffered(app))
        }
    }

    /** P331 with P323: a sign-out the app was closed in before its wipe is a start to count too, and no early offer when it cannot be. */
    @Test
    fun p323_aSignOutClosedBeforeItsWipeIsCountedAndNotOfferedEarly() = Pretend().use { server ->
        fun closedInTheSignOut() {
            signedInAndOpen(server)
            closedAtTheMark()
            Account.wipeStepFault = { if (it == 3) throw Broken() }
        }
        closedInTheSignOut()
        for (start in 1..3) {
            startAgain()
            assertEquals("start $start", start, failedStarts())
            assertEquals("start $start", start == 3, Account.eraseOffered(app))
        }
        Account.wipeStepFault = {}
        startAgain()
        assertFalse(Account.wipeDue(app))
        // The storage takes neither note nor count: the mark's file says how old it is, not the empty file that an earlier
        // finished wipe left (Opus review of 80b0b78e7), nor one that is not there.
        for (left in listOf(true, false)) {
            Account.wipeStepFault = {}
            Account.noteWritten = { _, run -> run() }
            startAgain()
            closedInTheSignOut()
            if (left) assertTrue(prefsFile(Account.WIPING).setLastModified(System.currentTimeMillis() - 2 * 24 * 3_600_000L))
            else assertTrue(app.deleteSharedPreferences(Account.WIPING))
            Account.noteWritten = { writing, run -> if (writing) false else run() }
            val mark = prefsFile(Account.FILE)
            // A failed wipe writes the mark's file again; it keeps its time, or the day would start anew at every start.
            val at = System.currentTimeMillis() / 1_000 * 1_000 - Account.ERASE_AFTER_MS + 3_600_000L
            assertTrue(mark.setLastModified(at))
            for (start in 1..2) {
                startAgain()
                assertTrue(Account.wipeDue(app))
                assertFalse("start $start, the old file left: $left", Account.eraseOffered(app))
                assertEquals("start $start: still when the sign-out was noted", at, mark.lastModified())
            }
            assertTrue(mark.setLastModified(at - 2 * 3_600_000L))
            for (start in 3..4) {
                startAgain()
                assertTrue("a day after the sign-out, start $start", Account.eraseOffered(app))
            }
        }
    }

    /** P323: everything went but the note, whose refused removal has already taken note and count from memory: still counted. */
    @Test
    fun p323_aNoteThatCannotBeTakenAwayIsCountedToo() = Pretend().use { server ->
        signOutStuck(server)
        Account.wipeStepFault = {}
        Account.noteWritten = { writing, run -> run() && writing }
        for (start in 1..3) {
            startAgain()
            assertEquals("start $start", start == 3, Account.eraseOffered(app))
        }
    }

    /** P323: a write Android refused leaves no account file until the next one: its time is then unknown, and the day begins now, never in 1970. */
    @Test
    fun p323_aMarkWhoseFileWasGoneIsNotADayOld() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        var marked = false
        Account.noteWritten = { writing, run -> if (writing && marked) false else run().also { marked = true } } // the mark, then no note
        Account.wipeStepFault = {
            prefsFile(Account.FILE).delete() // before every step, so also before the last
            if (it == 3) throw Broken()
        }
        account.signOut(null)
        assertTrue("the mark was written again", prefsFile(Account.FILE).exists())
        startAgain()
        assertTrue(Account.wipeDue(app))
        assertFalse("minutes after the sign-out", Account.eraseOffered(app))
    }

    /** P323 (review of #486): a write that throws instead of being refused is a failed wipe too, never a finished one, and the app starts. */
    @Test
    fun p323_aWriteThatThrowsIsAFailedWipeAndTheAppStarts() = Pretend().use { server ->
        val unfinished = Door.Out(Account.SIGNOUT_UNFINISHED)
        for (writing in listOf(true, false)) {
            signOutStuck(server)
            Account.wipeStepFault = {}
            Account.noteWritten = { w, run -> if (w == writing) error("the file could not be loaded") else run() }
            startAgain()
            assertEquals("writing $writing", unfinished, (oneAccount.get(null) as Account).door)
            assertTrue("writing $writing", Account.wipeDue(app))
            Account.noteWritten = { _, run -> run() }
            startAgain()
            assertFalse("writing $writing", Account.wipeDue(app))
        }
        // The tap itself: every step runs all the same.
        val account = signedInAndOpen(server)
        Account.noteWritten = { _, _ -> error("the file could not be loaded") }
        account.signOut(null)
        assertEquals(unfinished, account.door)
        assertFalse("the lock went", PhoneLock.hasKey(app))
    }

    /** P323: with someone signed in, or no wipe due, nothing is offered and nothing is erased, whatever the flag says. */
    @Test
    fun p323_nothingIsErasedWhileNoWipeIsDue() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        var asked = 0
        Account.eraser = { asked++; true }
        Account.eraseReady = true
        assertTrue(account.door is Door.In)
        assertFalse(Account.eraseOffered(app))
        assertFalse(Account.eraseApp(app))
        Account.eraseReady = false
        signOutStuck(server)
        assertFalse("due, but before the third start", Account.eraseApp(app))
        assertEquals("Android was never asked", 0, asked)
    }

    /** P323: the phone refuses the erase (an answer of false, or an error): the block stays, and the work with it. */
    @Test
    fun p323_aRefusedEraseKeepsTheBlock() = Pretend().use { server ->
        signOutStuck(server)
        repeat(3) { startAgain() }
        for (refusal in listOf<(Context) -> Boolean>({ false }, { throw SecurityException("protected") })) {
            Account.eraser = refusal
            assertFalse(Account.eraseApp(app))
            assertTrue("still blocked", Account.wipeDue(app))
            assertTrue(Account.eraseOffered(app))
            assertNull("no sign-in", account(server).begin())
        }
        assertTrue("nothing else was erased", storedRaw().containsKey(OutboxStore.NAME))
    }

    /** P323: the unsent work is there until the erase, which is Android's own "clear data" (played here by Robolectric, which only notes the call). */
    @Test
    fun p323_theEraseIsAndroidsOwnAndNothingGoesBeforeIt() = Pretend().use { server ->
        signOutStuck(server)
        repeat(3) { startAgain() }
        val android = org.robolectric.Shadows.shadowOf(app.getSystemService(android.app.ActivityManager::class.java))
        assertTrue("the unsent work is still there", storedRaw().containsKey(OutboxStore.NAME))
        assertFalse(android.isApplicationUserDataCleared)
        Account.eraseApp(app)
        assertTrue(android.isApplicationUserDataCleared)
    }

    /**
     * P323 (the owner's agent's review, 22 December 2026): each of the phone's keys the chip does not delete, or says it
     * deleted and still lists: the sign-out is not called done, the note stays, the other keys go, and the start after
     * the chip answers again finishes. A key that is not there is no failure (every other test here).
     */
    private fun leftInTheChip(key: String) = Pretend().use { server ->
        val keys = setOf(PhoneLock.ALIAS, SendSafe.ALIAS, ReceiverChip.ALIAS, AppKey.PREFIX + "x", com.example.erp.face.ChipKey.ALIAS, PhoneReports.KeyStoreLock.ALIAS)
        for (answers in listOf(false, true)) {
            val why = "$key, ${if (answers) "still listed" else "no answer"}"
            val account = signedInAndOpen(server)
            PlayedKeys.names += keys
            if (answers) PlayedKeys.stays = setOf(key) else PlayedKeys.silent = setOf(key)
            account.signOut(null)
            assertEquals("$why: not called done", Account.SIGNOUT_UNFINISHED, (account.door as Door.Out).why)
            assertTrue("$why: the note stays", Account.wipeDue(app))
            assertEquals("$why: the other keys went", setOf(key), PlayedKeys.names.toSet())
            assertNull("$why: nobody signs in", account.begin())
            PlayedKeys.stays = emptySet()
            PlayedKeys.silent = emptySet()
            Session.lock()
            assertWiped(account(server), "$why, then possible")
            assertTrue("$why: every key went", PlayedKeys.names.isEmpty())
        }
    }

    /** P323: what waits for the number check could not be cleared: the receiver's forget says so, its key gone all the same. */
    @Test
    fun p323_theReceiversForgetSaysWhenItsMessagesStay() {
        app.getSharedPreferences("safe-receiver", Context.MODE_PRIVATE).edit().putString("left", "x").commit()
        PlayedKeys.names += ReceiverChip.ALIAS
        val end = refusing("safe-receiver")
        try {
            assertFalse(ReceiverChip.forget(app))
        } finally {
            end()
        }
        assertTrue(PlayedKeys.names.isEmpty())
        app.getSharedPreferences("safe-receiver", Context.MODE_PRIVATE).edit().putString("left", "x").commit()
        assertTrue(ReceiverChip.forget(app))
    }

    @Test
    fun p323_theLocksKeyLeftInTheChipKeepsTheNote() = leftInTheChip(PhoneLock.ALIAS)

    @Test
    fun p323_theSendKeyLeftInTheChipKeepsTheNote() = leftInTheChip(SendSafe.ALIAS)

    @Test
    fun p323_theReceiversKeyLeftInTheChipKeepsTheNote() = leftInTheChip(ReceiverChip.ALIAS)

    @Test
    fun p323_aSignInKeyLeftInTheChipKeepsTheNote() = leftInTheChip(AppKey.PREFIX + "x")

    @Test
    fun p323_theFaceKeyLeftInTheChipKeepsTheNote() = leftInTheChip(com.example.erp.face.ChipKey.ALIAS)

    /**
     * P323 (the owner's agent's re-review of 7bf1241f1): a sign-in key that was not deleted, and a chip whose list is empty
     * (Android's is, when it cannot list): the next start does not call the wipe done; one with a working chip does.
     */
    @Test
    fun p323_aSignInKeyTheChipDoesNotListIsStillDeletedByItsName() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val records = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE)
        records.edit().putString("x", "y").commit()
        PlayedKeys.names += AppKey.PREFIX + "x"
        PlayedKeys.silent = setOf(AppKey.PREFIX + "x")
        PlayedKeys.blind = true
        account.signOut(null)
        assertTrue(Account.wipeDue(app))
        startAgain()
        assertTrue("the key is still in the chip", Account.wipeDue(app))
        PlayedKeys.silent = emptySet()
        startAgain()
        assertFalse(Account.wipeDue(app))
        assertTrue("the key went", PlayedKeys.names.isEmpty())
        assertTrue("then its record", records.all.isEmpty())
    }

    /**
     * P323 (the owner's agent's review of 7b9ecc983): the storage refuses the wipe's note: the key that stayed keeps no
     * record, although an earlier wipe's note was saved. With a saved note it keeps it (the test above).
     */
    @Test
    fun p323_aRefusedNoteLeavesNoRecordOfAKeyThatStayed() = Pretend().use { server ->
        signedInAndOpen(server).signOut(null)
        val account = signedInAndOpen(server)
        val records = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE)
        records.edit().putString("x", "y").commit()
        PlayedKeys.names += AppKey.PREFIX + "x"
        PlayedKeys.silent = setOf(AppKey.PREFIX + "x")
        Account.noteWritten = { writing, run -> if (writing) false else run() }
        account.signOut(null)
        assertTrue("held in this run", Account.wipeDue(app))
        assertTrue("the key stayed", AppKey.PREFIX + "x" in PlayedKeys.names)
        assertTrue("its record went", records.all.isEmpty())
    }

    /** P323: a chip that never lets the lock's key go is a wipe that keeps failing: the erase button is the way out. */
    @Test
    fun p323_aChipThatNeverLetsAKeyGoIsOfferedTheErase() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        PlayedKeys.silent = setOf(PhoneLock.ALIAS)
        account.signOut(null)
        repeat(2) { startAgain() }
        assertFalse(Account.eraseOffered(app))
        startAgain()
        assertTrue(Account.eraseOffered(app))
    }

    @Test
    fun p323_theReportsKeyLeftInTheChipKeepsTheNote() = leftInTheChip(PhoneReports.KeyStoreLock.ALIAS)

    /**
     * P331 (Opus review of ff313ac48): while the next person's sign-in waits for its start answer, the number is already
     * theirs and the kept person still the earlier one: a phone report is then neither taken nor sent.
     */
    @Test
    fun p331_aPhoneReportNeverGoesWithTheNextPersonsToken() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        noticeRead()
        assertEquals(account.signInNumber to "a@example.com", account.signedInAs())
        assertEquals(account.signInNumber, PhoneReports.signedIn(app, account)?.made)
        val before = account.signInNumber
        val held = java.util.concurrent.CountDownLatch(1)
        server.user = "b@example.com"
        server.gate = SignIn.BOOTSTRAP to held
        val next = Thread { signIn(account, server) }.apply { start() }
        until("B's sign-in waits for its start answer") { account.signInNumber != before && server.gateWaits.get() > 0 }
        assertEquals("a@example.com", account.user)
        // The app comes to the front meanwhile: A's kept start answer opens the door again, the number already B's.
        account.opened()
        assertEquals("a@example.com", person(account.door))
        assertNull(account.signedInAs())
        assertNull(PhoneReports.signedIn(app, account))
        held.countDown()
        next.join(5_000)
        server.gate = null
        // Whatever follows, the earlier person is never paired with the new number.
        assertTrue(account.signedInAs()?.second in setOf(null, "b@example.com"))
    }

    /** The [i]th report's ID, in the form [HttpTransport] takes for a tracking number (16 to 80; a real one is a UUID). */
    private fun reportId(i: Int) = "report-000000000$i"

    /**
     * P331: [n] unsent phone reports of the person signed in, sealed by a played key store; [run]; then P331 as before. The
     * last sending has time enough for a slow computer; a test about the app's limit (5 s) sets its own [limitMs].
     */
    private fun withReports(n: Int = 2, person: String = "a@example.com", limitMs: () -> Long = { 60_000L }, read: Boolean = true, run: (PlayedReportLock) -> Unit) {
        if (read) noticeRead()
        val lockBefore = PhoneReports.lock
        val limitBefore = PhoneReports.lastSendMs
        val lock = PlayedReportLock()
        PhoneReports.forget(app)
        PhoneReports.lock = lock
        PhoneReports.lastSendMs = limitMs
        try {
            val now = System.currentTimeMillis()
            repeat(n) {
                val text = org.json.JSONObject().put("report_id", reportId(it)).put("kind", "crash").toString()
                PhoneReports.keep(app, PhoneReports.hashOf(app, person), text, now - n + it)
            }
            java.io.File(app.noBackupFilesDir, "phone-report-exits-seen.txt").writeText("1\nowner\n1")
            assertEquals(n, PhoneReports.kept(app).size)
            run(lock)
        } finally {
            PhoneReports.forget(app)
            PhoneReports.lock = lockBefore
            PhoneReports.lastSendMs = limitBefore
        }
    }

    /** The person signed in has read the reports' notice (its text before P336), in a build that names whom to ask. */
    private fun noticeRead() {
        Account.reportsContact = CONTACT
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putBoolean(Account.REPORTS_NOTICE, true).commit()
    }

    private fun noReportLeft(lock: PlayedReportLock) {
        assertEquals("the reports, the mark file and the name key are gone", emptyList<String>(), PhoneReportsTest.left(app))
        assertFalse("the reports' own key is gone", lock.made)
    }

    private fun sending() = Thread.getAllStackTraces().keys.any { it.name == "phone-report-last" }

    private fun sentReports(server: Pretend) = server.requests.filter { it.path.endsWith(PhoneReports.METHOD) }

    /**
     * P331, a sign-out (the owner, 22 Dec 2026: "at sign-out the phone first tries to send the unsent reports, then deletes
     * whatever is left, along with their mark file and name key"; the MD the same day: "ok"). With signal: each is sent
     * once under the session that ends, before the server is told of the sign-out, also within the pause after a failure.
     */
    @Test
    fun p331_aSignOutSendsTheUnsentReportsThenDeletesThem() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports { lock ->
            java.io.File(app.noBackupFilesDir, "phone-report-rest.txt").writeText("${System.currentTimeMillis()} ${PhoneReports.REST_MS}")
            val tellServer = account.signOut(null)
            val sent = sentReports(server)
            assertEquals(listOf(reportId(0), reportId(1)), sent.map { org.json.JSONObject(it.body).getString("report_id") })
            assertEquals("under the session that ends", setOf<String?>("access-1"), sent.map { it.bearer }.toSet())
            noReportLeft(lock)
            assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
            assertEquals("nothing else of the person stays", nothing, storedRaw())
            tellServer()
            assertTrue("the session ends after the reports went", server.asked.indexOf(SignIn.REVOKE) > server.asked.lastIndexOf(PhoneReports.METHOD))
        }
    }

    /** P388: a red error sentence sends a report by itself under a push's own consent: the notice read, no wipe due. */
    @Test
    fun p388_anErrorSentenceIsReportedOnlyAfterTheOkAndNeverWhileAWipeIsDue() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        reportThreadDone()
        withReports(0, read = false) {
            oneAccount.set(null, account)
            Account.reportsContact = CONTACT
            fun sentAfter(sentence: String): Int {
                PhoneReports.onError(app, sentence, "1.0.0-test") { true }
                until("its report ends") { org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle(); Thread.getAllStackTraces().keys.none { it.name == "phone-report" } }
                return sentReports(server).size
            }
            assertEquals("the notice is not read", 0, sentAfter("One."))
            noticeRead()
            Account.noteStuck = true
            assertEquals("a wipe is due", 0, sentAfter("One."))
            Account.noteStuck = false
            assertEquals(1, sentAfter("One."))
        }
    }

    /** P331: without signal the reports are deleted unsent, and nothing about them is shown. */
    @Test
    fun p331_aSignOutWithoutSignalDeletesTheReports() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports { lock ->
            server.close()
            account.signOut(null)
            noReportLeft(lock)
            assertEquals("no word of it", Door.Out(Account.SIGNED_OUT), account.door)
            assertEquals(nothing, storedRaw())
        }
    }

    /** P331: a busy server: one attempt, then the reports are deleted. */
    @Test
    fun p331_aSignOutWithABusyServerDeletesTheReports() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports { lock ->
            server.scripted[PhoneReports.METHOD] = ArrayDeque(listOf(503 to "{}"))
            account.signOut(null)
            assertEquals("one attempt, stopped at the first failure", 1, sentReports(server).size)
            noReportLeft(lock)
            assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
        }
    }

    /**
     * P331: a slow server holds the sign-out no longer than the limit; its late answer brings nothing back. No clock: the
     * limit ends once the report is at the server, and the server answers only after the sign-out returned.
     */
    @Test
    fun p331_aSlowServerHoldsTheSignOutNoLongerThanTheLimit() = Pretend().use { server ->
        assertEquals("the limit in the app, as decided on 22 December 2026", 5_000L, PhoneReports.lastSendMs())
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports(limitMs = { until("the report is at the server") { server.gateWaits.get() == 1 }; 1L }) { lock ->
            val held = java.util.concurrent.CountDownLatch(1)
            server.gateS = 30
            server.gate = PhoneReports.METHOD to held
            server.scripted[PhoneReports.METHOD] = ArrayDeque(listOf(503 to "{}"))
            try {
                account.signOut(null)
                assertEquals("the report was at the server", 1, server.gateWaits.get())
                assertTrue("the sign-out did not wait for the server's answer", sending())
                assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
                assertFalse(PhoneLock.hasKey(app))
                noReportLeft(lock)
            } finally {
                held.countDown()
            }
            until("the late sending ends") { !sending() }
            assertEquals("the second report is never sent", 1, sentReports(server).size)
            noReportLeft(lock)
        }
    }

    /**
     * P331 (the owner's review of 259da64e4): the app is closed while the last reports are being sent. The next start of
     * its process ([Account.finishWipe], which [ErpApp] calls before any screen, job, alert or receiver) signs the
     * person out: everything goes, nothing more is sent, and the sign-in cannot be taken up again. The next start is
     * played inside the wait, where the wipe of the closed run has not begun; what it left is written down there, before
     * that run goes on in this test. Not the whole `ErpApp.onCreate`: its look at the kept reports would wait here for the
     * hanging send, which a new process does not have. The wipe itself waits for no send: that one still hangs after it.
     */
    @Test
    fun p331_aSignOutWhoseAppIsClosedWhileSendingIsDoneAtTheNextStart() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        val one = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
        val before = one.get(null)
        val held = java.util.concurrent.CountDownLatch(1)
        val seen = mutableListOf<Pair<String, Any?>>()
        val nextStart = {
            until("the report is at the server") { server.gateWaits.get() == 1 }
            seen += "still the person's until the next start" to storedRaw().containsKey(Account.TOKENS)
            Session.lock() // the process is gone: nothing open, no account made yet
            one.set(null, null)
            Account.finishWipe(app)
            val next = one.get(null) as Account?
            seen += "the sending still hangs" to sending()
            seen += "the door" to next?.door
            seen += "nobody" to next?.user
            seen += "the safe" to storedRaw()
            seen += "the plain file, the mark in it" to plain(Account.FILE)
            seen += "the lock's key" to PhoneLock.hasKey(app)
            seen += "the reports" to PhoneReportsTest.left(app)
            seen += "calls for the reports" to sentReports(server).size
            seen += "taken up again" to next?.let(::open)
            1L
        }
        withReports(limitMs = nextStart) {
            server.gateS = 30
            server.gate = PhoneReports.METHOD to held
            try {
                account.signOut(null)
            } finally {
                held.countDown()
                one.set(null, before)
            }
            until("the closed run's sending ends") { !sending() }
            assertEquals(
                listOf(
                    "still the person's until the next start" to true, "the sending still hangs" to true, "the door" to Door.Out(Account.SIGNED_OUT), "nobody" to null,
                    "the safe" to nothing, "the plain file, the mark in it" to nothing, "the lock's key" to false,
                    "the reports" to emptyList<String>(), "calls for the reports" to 1, "taken up again" to false,
                ),
                seen,
            )
        }
    }

    /**
     * P331 (the review of 4a238991e): a wipe that fails at the next start (played at the sign-up's file, after the lock and
     * the safe) neither keeps the app from starting nor leaves anyone signed in, and the start after it does the wipe.
     */
    @Test
    fun p331_aWipeThatFailsAtTheStartStartsTheAppAndIsDoneAtTheNextOne() = Pretend().use { server ->
        signedInAndOpen(server)
        val one = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
        val before = one.get(null)
        closedAtTheMark()
        var failed = 0
        val failing = object : android.content.ContextWrapper(app) {
            override fun getApplicationContext(): Context = this
            override fun getSharedPreferences(name: String, mode: Int): android.content.SharedPreferences {
                if (name == SignupStore.FILE && !PhoneLock.hasKey(app)) { failed++; throw IllegalStateException("played") }
                return super.getSharedPreferences(name, mode)
            }
        }
        try {
            one.set(null, null)
            Account.finishWipe(failing)
            assertTrue("the wipe failed", failed > 0)
            val next = one.get(null) as Account
            assertEquals(Door.Out(Account.SIGNOUT_UNFINISHED), next.door)
            assertEquals("no sign-in left to open", nothing, storedRaw())
            assertTrue("the wipe's note stays", Account.wipeDue(app))
            one.set(null, null)
            Account.finishWipe(app)
            assertFalse("the wipe is done", Account.wipeDue(app))
            assertEquals("nobody signed in", Door.Out(Account.SIGNED_OUT), (one.get(null) as Account).door)
            assertEquals("done: the plain file, the mark in it", nothing, plain(Account.FILE))
        } finally {
            one.set(null, before)
        }
    }

    /**
     * P331 (the review of 53682cd03): the wipe fails at the next start before the safe is emptied. The sign-in is still
     * on the phone, but an unlock does not take it up; the start after it wipes it.
     */
    @Test
    fun p331_anUnlockAfterAFailedWipeSignsNobodyIn() = Pretend().use { server ->
        signedInAndOpen(server)
        val one = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
        val before = one.get(null)
        closedAtTheMark()
        val failing = object : android.content.ContextWrapper(app) {
            override fun getApplicationContext(): Context = this
            override fun getSharedPreferences(name: String, mode: Int): android.content.SharedPreferences {
                if (name == Safe.FILE && Thread.currentThread().stackTrace.any { it.methodName == "wipe" }) throw IllegalStateException("played")
                return super.getSharedPreferences(name, mode)
            }
        }
        try {
            one.set(null, null)
            Account.finishWipe(failing)
            val next = one.get(null) as Account
            assertTrue("the sign-in is still there", storedRaw().containsKey(Account.TOKENS))
            assertFalse("not taken up", open(next))
            assertEquals(Door.Out(Account.SIGNOUT_UNFINISHED), next.door)
            Session.lock()
            one.set(null, null)
            Account.finishWipe(app)
            assertFalse("the wipe is done", Account.wipeDue(app))
            assertEquals("nobody signed in", Door.Out(Account.SIGNED_OUT), (one.get(null) as Account).door)
            assertEquals(nothing, storedRaw())
        } finally {
            one.set(null, before)
        }
    }

    /**
     * P331 (the same review): the phone's storage refuses the mark (full): no attempt to send, the wipe comes at once. The
     * app still runs, so the server is told as at every sign-out: the alert address removed, then the token ended.
     */
    @Test
    fun p331_aSignOutThatCannotBeMarkedWipesAtOnceWithoutSending() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        var waited = false
        withReports(limitMs = { waited = true; 1L }) { lock ->
            Account.noteWritten = { writing, _ -> !writing }
            val tellServer = account.signOut("this-phones-address")
            assertFalse("no attempt", waited)
            assertTrue(sentReports(server).isEmpty())
            noReportLeft(lock)
            // P323: the storage refused the wipe's note too, so it is not called done and nobody signs in on this run.
            assertEquals(Door.Out(Account.SIGNOUT_UNFINISHED), account.door)
            assertEquals(nothing, storedRaw())
            tellServer()
            assertTrue("the address, then the token", server.asked.indexOf(SignIn.FORGET_PHONE) in 0 until server.asked.indexOf(SignIn.REVOKE))
        }
    }

    /** P331 (the owner, 22 Dec 2026): the reports' notice once for each person on this phone, only in a build with a contact. */
    @Test
    fun p331_theReportsNoticeIsDueOnceForEachPerson() = Pretend().use { server ->
        val contact = "A Person, 00000 00000"
        val account = account(server)
        assertFalse("nobody signed in", account.reportsNoticeDue(contact))
        signIn(account, server)
        open(account)
        assertTrue(account.reportsNoticeDue(contact))
        assertFalse("a build that names nobody sends no reports", account.reportsNoticeDue(""))
        account.reportsNoticeRead()
        assertFalse(account.reportsNoticeDue(contact))
        Account.reportsContact = contact
        assertTrue("P336: the text names the speed records, so its OK allows them", Account.speedAllowed(app))
        Account.reportsContact = ""
        // The next start of the app, and the same person signing in again after the server ended the sign-in.
        val later = account(server)
        assertTrue(later.opened())
        assertFalse("said once: the next start", later.reportsNoticeDue(contact))
        serverEndsIt(server, later)
        signIn(later, server)
        assertEquals("a@example.com", person(later.door))
        assertFalse("said once: the same person again", later.reportsNoticeDue(contact))
        // Another person on the same phone reads it too.
        serverEndsIt(server, later)
        server.user = "b@example.com"
        signIn(later, server)
        assertEquals("b@example.com", person(later.door))
        assertTrue(later.reportsNoticeDue(contact))
    }

    /**
     * P336 (the owner and the MD, 23 Dec 2026): who tapped OK on the notice before it named the speed records sees it once
     * more. Until then no speed is recorded; the reports, which that person read about, go on.
     */
    @Test
    fun p336_anOkOnTheOldNoticeIsAskedOnceMore() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        noticeRead() // as the app before kept it
        assertTrue("shown once more", account.reportsNoticeDue())
        assertFalse("no speed record before the new OK", Account.speedAllowed(app))
        assertEquals("the reports go on", account.signInNumber, PhoneReports.signedIn(app, account)?.made)
        account.reportsNoticeRead()
        assertFalse("only once", account.reportsNoticeDue())
        assertTrue(Account.speedAllowed(app))
        assertEquals(account.signInNumber, PhoneReports.signedIn(app, account)?.made)
    }

    /** P336: the tap on OK itself begins the recording, only while the setting is yes; a call on its way at the tap is not in it. */
    @Test
    fun p336_theOkBeginsTheRecordingOnlyWhileTheSettingIsYes() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        val working = { Thread.getAllStackTraces().keys.any { it.name == "phone-report-start" } }
        until("the start's own look ends") { !working() }
        val one = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
        val before = one.get(null)
        val settings = SettingsInUse.now
        SpeedCatcher(app).use { speed ->
            fun call() = Speed.begin("frappe.ping", java.util.UUID.randomUUID().toString())
            fun rowsAfterTheOk(yes: Boolean): Int {
                speed.noticed(false)
                speed.start(record = false)
                SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS.with(com.example.erp.core.AppSettings.SPEED_RECORD, yes)!!
                val onItsWay = call()
                account.reportsNoticeRead()
                until("the OK's own work ends") { !working() }
                Speed.ended(onItsWay)
                Speed.ended(call())
                Speed.flush(waitMs = 5_000)
                return speed.files().sumOf { it.name.split("-")[1].toInt() }
            }
            try {
                one.set(null, account)
                assertEquals("the setting is no", 0, rowsAfterTheOk(false))
                assertEquals("the call begun after the OK", 1, rowsAfterTheOk(true))
            } finally {
                until("nothing runs on") { !working() }
                SettingsInUse.now = settings
                one.set(null, before)
            }
        }
    }

    /**
     * P331 (the reviews of a697b1608 and b33d59e38): the sign-in ends just after [PhoneReports.signedIn] read who it is (played
     * at that very read). The notice is then not due, as nobody is in, and still nothing is allowed: it was not read.
     */
    @Test
    fun p331_aSignInThatChangesLetsNoReportThroughBeforeTheOk() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        Account.reportsContact = CONTACT
        fun field(name: String) = Account::class.java.getDeclaredField(name).apply { isAccessible = true }
        val real = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        var changed = false
        field("prefs").set(account, object : android.content.SharedPreferences by real {
            override fun getString(key: String?, defValue: String?): String? = real.getString(key, defValue).also {
                if (key == "user") { field("door").set(account, Door.Out()); changed = true }
            }
        })
        assertNull(PhoneReports.signedIn(app, account))
        assertTrue("it changed inside the read", changed)
        assertFalse("nobody is in: not due", account.reportsNoticeDue())
    }

    /** The mark a sign-out sets before its few seconds of sending phone reports. */
    private fun signOutAsked(due: Boolean) = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putBoolean(Account.SIGN_OUT_DUE, due).commit()

    /** Runs [work] while the server holds [method]'s answer; a sign-out is asked for meanwhile. */
    private fun askedDuring(server: Pretend, method: String, work: () -> Unit) {
        val latch = java.util.concurrent.CountDownLatch(1)
        server.gateWaits.set(0)
        server.gate = method to latch
        val run = thread { work() }
        try {
            until("$method is on its way") { server.gateWaits.get() == 1 }
            signOutAsked(true)
        } finally {
            server.gate = null
            latch.countDown()
            run.join(10_000)
        }
        assertFalse("it ended", run.isAlive)
    }

    /**
     * P331 (the review of b33d59e38): one item can make two calls. A tried check-in asks `request_status` first; the sign-out
     * is asked for during it: the check-in itself does not go, and nothing after it. Before the mark it was ready to go.
     */
    @Test
    fun p331_aTriedItemIsNotSentWhenTheSignOutComesDuringItsQuestion() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        val box = OutboxStore.of(app)
        val status = com.example.erp.core.Requests.STATUS
        val checkIn = com.example.erp.core.Attendance.CHECK_IN
        val notReceived = 200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""
        val flush = { box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {}) }
        fun sent(method: String) = server.asked.count { it.substringBefore('?') == method }
        assertTrue(box.keep(waitingCheckIn().copy(tried = true))) // its first send had no answer
        server.scripted[status] = ArrayDeque(List(20) { notReceived })
        askedDuring(server, status, flush)
        assertEquals("only its question", 1 to 0, sent(status) to sent(checkIn))
        signOutAsked(false)
        flush()
        assertEquals("it was ready to go", 1, sent(checkIn))
        box.forget()
        Unit
    }

    /**
     * P331 with P333's lanes: a call that passed the guard waits for its turn behind calls on their way; the sign-out is asked
     * for (or even done, the mark cleared again) meanwhile. When its turn comes it does not leave: ordinary calls and decisions.
     */
    @Test
    fun p331_aCallThatWaitedForItsTurnDoesNotLeaveAfterTheSignOut() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        server.gateS = 60
        fun held(method: String, lane: java.util.concurrent.ThreadPoolExecutor, size: Int, signOut: () -> Unit) {
            val latch = java.util.concurrent.CountDownLatch(1)
            server.requests.clear()
            server.gateWaits.set(0)
            server.gate = method to latch
            fun call(i: Int) = account.transport.call(method, mapOf("name" to "PE-$i", "request_id" to "req_00000000000000$i"), "req_00000000000000$i")
            val ahead = (1..size).map { i -> thread { call(i) } }
            var last: Reply? = null
            try {
                until("the lane is full") { server.gateWaits.get() == size }
                val waiter = thread { last = call(9) }
                until("the next one waits for its turn") { lane.queue.size == 1 }
                signOut()
                latch.countDown()
                waiter.join(60_000)
            } finally {
                latch.countDown()
                server.gate = null
                ahead.forEach { it.join(60_000) }
            }
            assertTrue("no connection, nothing sent: $last", (last as? Reply.NoConnection)?.sent == false)
            assertEquals("only those on their way", size, server.asked.count { it == method })
        }
        held(ping, calls, 4) { signOutAsked(true) }
        signOutAsked(false)
        held(com.example.erp.core.OtherApprovals.DECIDE, first, 2) { signOutAsked(true) }
        signOutAsked(false)
        held(ping, calls, 4) { account.signOut() }
        assertFalse("the mark was cleared before its turn came", account.signOutDue)
    }

    /**
     * P336: the same for the speed batch, which uses the reports' own call: one that waited for its turn, also after a renewal
     * of the pair, does not leave once the sign-out is asked for. A report in the same place still goes.
     */
    @Test
    fun p336_aSpeedBatchThatWaitedForItsTurnDoesNotLeaveAfterTheSignOutAndAReportDoes() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        /** The upload's answer and how many reached the server; the mark comes while it waits behind four others. */
        fun waited(kind: String, renewed: Boolean): Pair<Reply?, Int> {
            server.requests.clear()
            val renewal = java.util.concurrent.CountDownLatch(1)
            val turn = java.util.concurrent.CountDownLatch(1)
            fun fill() {
                repeat(4) { calls.execute { turn.await(60, java.util.concurrent.TimeUnit.SECONDS) } }
                until("the lane is full") { calls.activeCount == 4 && calls.queue.isEmpty() }
            }
            if (renewed) { server.valid.clear(); server.renewGate = renewal } else fill()
            var last: Reply? = null
            val upload = thread { last = account.transport.call(PhoneReports.METHOD, mapOf("kind" to kind), java.util.UUID.randomUUID().toString()) }
            try {
                if (renewed) {
                    until("refused once, the renewal is on its way") { SignIn.TOKEN in server.asked }
                    fill()
                    renewal.countDown()
                }
                until("it waits for its turn") { calls.queue.size == 1 }
                signOutAsked(true)
            } finally {
                renewal.countDown()
                turn.countDown()
                upload.join(60_000)
                server.renewGate = null
                signOutAsked(false)
            }
            return last to sentReports(server).size
        }
        for (renewed in listOf(false, true)) {
            val before = if (renewed) 1 else 0 // the refused one, sent before the mark
            val (batch, batches) = waited(Speed.KIND, renewed)
            assertTrue("no connection, nothing sent: $batch", (batch as? Reply.NoConnection)?.sent == false)
            assertEquals("no batch at the server after the mark (renewed: $renewed)", before, batches)
            val (report, reports) = waited("crash", renewed)
            assertEquals("a report goes (renewed: $renewed)", 200 to before + 1, (report as? Reply.Answer)?.status to reports)
        }
    }

    /** P331 (the same review): an approval whose signature was used asks `request_status`, then is sent once more: not after the mark. */
    @Test
    fun p331_anApprovalIsNotSentAgainWhenTheSignOutComesDuringItsQuestion() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(417 to """{"code": "signature_used"}"""))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": true, "state": "done", "keep_days": 90}}"""))
        askedDuring(server, com.example.erp.core.Requests.STATUS) {
            Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PE-1", "request_id" to callId))
        }
        assertEquals("sent once", 1, server.asked.count { it == method })
        signOutAsked(false)
        OutboxStore.of(app).forget()
        Unit
    }

    /** P331 (the same review): the one guard: every call and every file is held back, but a phone report and the start call go. */
    @Test
    fun p331_onceASignOutIsAskedForOnlyThePhoneReportsGo() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        signOutAsked(true)
        server.requests.clear()
        val refused = Reply.Answer(401)
        assertEquals(refused, account.transport.call(ping, emptyMap(), callId))
        assertEquals(refused, account.reader.call(ping, emptyMap(), callId))
        assertEquals(Fetched.Refused(401, null), account.fetch("face_file", emptyMap(), java.io.File(app.cacheDir, "p331.part"), 10, {}))
        assertNull(account.picture("entry_photo", emptyMap()))
        assertTrue("nothing left the phone", server.requests.isEmpty())
        account.transport.call(PhoneReports.METHOD, emptyMap(), callId)
        account.reader.call(SignIn.BOOTSTRAP, emptyMap(), callId)
        assertEquals(listOf(PhoneReports.METHOD, SignIn.BOOTSTRAP), server.asked)
        assertTrue("held back is not signed out", account.door is Door.In)
        signOutAsked(false)
        assertEquals(200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
    }

    /**
     * P331 (the same review): the wipe failed at the start and the mark stays; the SAME person signs in again. Their sign-in does
     * that wipe first, so the mark neither holds back what they do from now on nor erases it at the next start.
     */
    @Test
    fun p331_theSamePersonsNewSignInFinishesTheWipeThatFailed() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        signedInAndOpen(server)
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
        val next = account(server) // the next start; its wipe failed, played by the mark that stays
        signOutAsked(true)
        assertFalse(next.opened())
        signIn(next, server)
        assertEquals("a@example.com", person(next.door))
        assertFalse("the mark is gone", next.signOutDue)
        assertNull("what waited is gone", Safe(app).sealed(OutboxStore.NAME))
        assertTrue("the new sign-in is taken up", open(next))
        assertEquals("and its work goes", 200, (next.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
    }

    /** P331 (the review of ca72f927c): that wipe fails once more: no crash at the sign-in; it says so, and the next try does it. */
    @Test
    fun p331_aWipeThatFailsAgainAtTheNewSignInSaysSo() = Pretend().use { server ->
        signedInAndOpen(server)
        val next = account(server)
        signOutAsked(true)
        next.onWipe = { throw IllegalStateException("played") }
        signIn(next, server)
        assertEquals(Door.Out(Account.SIGNOUT_UNFINISHED), next.door)
        assertTrue("the wipe is still due", next.signOutDue)
        next.onWipe = null
        signIn(next, server)
        assertEquals("a@example.com", person(next.door))
        assertFalse(next.signOutDue)
    }

    /**
     * P331 (the same review): every call carries the waiting check-in itself in a header (OB7). Once a sign-out is asked for the
     * two calls that still go, a phone report and the start call, carry it no more.
     */
    @Test
    fun p331_theLastReportCarriesNoWaitingCheckIn() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        assertTrue(OutboxStore.of(app).keep(waitingCheckIn().copy(header = "eyJ1Ijoi.AQID")))
        fun carried(): List<Boolean> {
            server.requests.clear()
            account.transport.call(PhoneReports.METHOD, emptyMap(), callId)
            account.reader.call(SignIn.BOOTSTRAP, emptyMap(), callId)
            return server.requests.map { "X-Unformat-Pending-Check-In: eyJ1Ijoi.AQID" in it.head }
        }
        assertEquals("before: both carry it", listOf(true, true), carried())
        signOutAsked(true)
        assertEquals("after: neither", listOf(false, false), carried())
        signOutAsked(false)
        OutboxStore.of(app).forget()
        Unit
    }

    /** P331 (the same review): the sign-out is asked for while the call's token is renewed, before its first send or after a 401: it does not go (again). */
    @Test
    fun p331_aCallWhoseRenewalMeetsTheSignOutDoesNotGo() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        server.renewGateS = 60
        for (refused in listOf(false, true)) {
            server.requests.clear()
            if (refused) server.valid.clear() else wall += 3_600_000 // refused by the server, or due by the clock
            val gate = java.util.concurrent.CountDownLatch(1)
            server.renewGate = gate
            val call = thread { account.transport.call(ping, emptyMap(), callId) }
            try {
                until("the renewal is on its way") { SignIn.TOKEN in server.asked }
                signOutAsked(true)
            } finally {
                gate.countDown()
                call.join(60_000)
                server.renewGate = null
            }
            assertEquals("refused first: $refused", if (refused) 1 else 0, server.asked.count { it == ping })
            signOutAsked(false)
            assertEquals("the sign-in goes on", 200, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
        }
    }

    /** P331: a start answer that comes while a sign-out is sending its reports does not wipe before it: the reports still go. */
    @Test
    fun p331_aStartAnswerDuringTheSendingDoesNotWipeBeforeIt() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        val one = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
        val before = one.get(null)
        one.set(null, account) // the app's one account, as in the app: another one made now would do the wipe itself
        try {
            withReports(limitMs = { 30_000 }) { lock ->
                val latch = java.util.concurrent.CountDownLatch(1)
                server.gate = PhoneReports.METHOD to latch
                val out = thread { account.signOut() }
                until("the first report is on its way") { server.gateWaits.get() == 1 }
                account.start()
                assertTrue("the mark stays", account.signOutDue)
                assertTrue("nothing is wiped yet", PhoneReportsTest.left(app).isNotEmpty())
                latch.countDown()
                out.join(40_000)
                assertEquals("both went", 2, sentReports(server).size)
                assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
                noReportLeft(lock)
            }
        } finally {
            one.set(null, before)
        }
    }

    /** P331 (the same review): chat has a queue and a connection of its own: closed as soon as the sign-out is asked for. */
    @Test
    fun p331_chatIsClosedBeforeTheReportsAreSent() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports(limitMs = { 30_000 }) {
            val latch = java.util.concurrent.CountDownLatch(1)
            val closed = java.util.concurrent.atomic.AtomicInteger()
            ChatStore.hold(java.lang.reflect.Proxy.newProxyInstance(ChatClient::class.java.classLoader, arrayOf(ChatClient::class.java)) { _, m, _ ->
                if (m.name == "close") closed.incrementAndGet()
                if (m.name == "pusher") false else null
            } as ChatClient)
            server.gate = PhoneReports.METHOD to latch
            val out = thread { account.signOut() }
            until("the first report is on its way") { server.gateWaits.get() == 1 }
            assertEquals("chat is closed already", 1, closed.get())
            latch.countDown()
            out.join(40_000)
            assertNull(ChatStore.client())
        }
    }

    /** P331 (the same review): a build that names nobody to ask sends no report, whatever was read. */
    @Test
    fun p331_withoutAContactNoReportIsTakenOrSent() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        noticeRead()
        assertEquals(account.signInNumber, PhoneReports.signedIn(app, account)?.made)
        Account.reportsContact = ""
        assertNull(PhoneReports.signedIn(app, account))
    }

    /** P336: from the tap on "Sign out" on no speed row is kept and no batch goes, also one already handed to the connection. */
    @Test
    fun p336_onceASignOutIsAskedForNoSpeedRecordIsKeptOrSent() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        noticeRead()
        SpeedCatcher(app).use { speed ->
            fun record() { Speed.ended(Speed.begin("frappe.ping", java.util.UUID.randomUUID().toString())); Speed.flush(waitMs = 5_000) }
            fun upload(kind: String) = PhoneReports.signedIn(app, account)!!.transport.call(PhoneReports.METHOD, mapOf("kind" to kind), java.util.UUID.randomUUID().toString())
            record()
            val kept = speed.files().map { it.name }
            assertEquals(1, kept.size)
            signOutAsked(true)
            record()
            Speed.stopped()
            Speed.install(app) // a new process before the wipe is done
            record()
            speed.day++
            speed.start()
            assertEquals("nothing new, and no batch made", kept, speed.files().map { it.name })
            assertTrue(speed.uploads.isEmpty())
            assertEquals(Reply.Answer(401), upload(Speed.KIND))
            assertTrue("no batch reached the server", sentReports(server).isEmpty())
            upload("crash")
            signOutAsked(false)
            assertEquals("the reports' last try still goes", 1, sentReports(server).size)
        }
    }

    /** P331 (the same review): the face work of a sign-in stops once its sign-out is asked for. */
    @Test
    fun p331_theFaceWorkStopsOnceASignOutIsAskedFor() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        val line = com.example.erp.face.FaceLine.of(account)
        assertTrue(line.sameSignIn())
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putBoolean(Account.SIGN_OUT_DUE, true).commit()
        assertFalse(line.sameSignIn())
    }

    /**
     * P331 (the review of 53682cd03): read first, then send. Before the person's OK on the notice a start and a push take
     * no report, draw no picture and call no server; what is kept stays. The OK itself sends it, not only the next start.
     */
    @Test
    fun p331_nothingIsTakenOrSentBeforeTheNoticeIsRead() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val one = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
        val before = one.get(null)
        val screens = PhoneReports.screenNow
        val logs = PhoneReports.logOf
        val pictures = java.util.concurrent.atomic.AtomicInteger()
        val working = { Thread.getAllStackTraces().keys.any { it.name == "phone-report" || it.name == "phone-report-start" } }
        val push = mapOf("kind" to PhoneReports.KIND)
        until("the start's own look ends") { !working() }
        withReports(read = false) {
            try {
                one.set(null, account)
                Account.reportsContact = "A Person, 00000 00000"
                PhoneReports.screenNow = { pictures.incrementAndGet(); PhoneReports.Shot(null, null, PhoneReports.NOT_OPEN) }
                PhoneReports.logOf = { _, _ -> "" }
                PhoneReports.afterStart(app)
                assertTrue(PhoneReports.onPush(app, push))
                until("the start and the push end") { !working() }
                assertEquals("no picture", 0, pictures.get())
                assertTrue("no call", sentReports(server).isEmpty())
                assertEquals("no new report, and the kept ones stay", 2, PhoneReports.kept(app).size)
                account.reportsNoticeRead()
                until("the kept reports go at the OK") { !working() && sentReports(server).size == 2 }
                assertTrue(PhoneReports.kept(app).isEmpty())
                assertTrue(PhoneReports.onPush(app, push))
                until("a push takes one now") { !working() && sentReports(server).size == 3 }
                assertEquals(1, pictures.get())
            } finally {
                until("nothing runs on") { !working() }
                PhoneReports.screenNow = screens
                PhoneReports.logOf = logs
                one.set(null, before)
            }
        }
    }

    /** P331 (the same review): one sign-out at a time in the process, and the screen in use is told of its end. */
    @Test
    fun p331_theSignOutStateIsTheProcessesAndItsEndIsTold() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        val main = org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper())
        main.idle()
        assertTrue(account.beginSignOut())
        assertFalse("a second tap, from any screen", account.beginSignOut())
        account.signOut(null)
        account.signOutEnded()
        assertTrue("until the screen's own step", account.signingOut)
        var told: Boolean? = null
        account.onChange = { told = account.signingOut }
        main.idle()
        assertEquals("the screen is told once it has ended", false, told)
        assertTrue("the next one can begin", account.beginSignOut())
    }

    /** P331: nothing kept: a sign-out makes no call for the reports and never begins to wait. */
    @Test
    fun p331_aSignOutWithNoReportsDoesNotWait() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        var waited = false
        withReports(n = 0, limitMs = { waited = true; 1L }) { lock ->
            account.signOut(null)
            assertFalse("no wait", waited)
            assertTrue(sentReports(server).isEmpty())
            noReportLeft(lock)
        }
    }

    /** P331: the pair the sending renewed is the one ended at the server, never the one before it. */
    @Test
    fun p331_aPairRenewedByTheSendingIsTheOneEnded() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports { _ ->
            server.valid.clear() // the first report's call is refused once and renews the pair
            account.signOut(null)()
            assertEquals("both went after the renewal", setOf(reportId(0), reportId(1)), sentReports(server).filter { it.bearer == "access-2" }.map { org.json.JSONObject(it.body).getString("report_id") }.toSet())
            assertEquals("one renewal, by the sending", 2, server.issued)
            assertEquals("access-2", server.requests.last { it.path.endsWith(SignIn.REVOKE) }.form["token"])
        }
    }

    /** P331: another person signs in: the earlier person's reports go, never sent under the new sign-in. */
    @Test
    fun p331_anotherPersonsSignInDeletesTheEarlierPersonsReportsUnsent() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports { lock ->
            server.user = "b@example.com"
            signIn(account, server)
            assertEquals("b@example.com", account.user)
            assertTrue(sentReports(server).isEmpty())
            noReportLeft(lock)
        }
    }

    /** P331: the sign-in ended elsewhere (a refused renewal, no code): no session is left to send with; the reports go. */
    @Test
    fun p331_aSignInEndedByTheServerDeletesTheReports() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports { lock ->
            serverEndsIt(server, account)
            assertEquals(Door.Out(SignInFailure.ENDED.sentence), account.door)
            noReportLeft(lock)
        }
    }

    /** P331 (the Opus recheck of 20b86538e): a wipe while the person is being read: no name key is written after it. */
    @Test
    fun p331_noNameKeyIsWrittenAfterAForget() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        until("A is in") { account.door is Door.In }
        withReports { lock ->
            val reading = synchronized(account) {
                thread { PhoneReports.signedIn(app, account) }.also { waiting ->
                    until("it waits for the account") { waiting.state == Thread.State.BLOCKED }
                    PhoneReports.forget(app)
                }
            }
            reading.join(5_000)
            noReportLeft(lock)
        }
    }

    // P396: a new role shows while the app is open (core `AccessWatch`).

    /** A start answer with this number: with [hr], the person is HR as well. */
    private fun bootWith(number: Int?, hr: Boolean) = serverBoot("a@example.com", hr = hr, sites = supervisorSite).dropLast(1) + number?.let { ", \"access_number\": $it" }.orEmpty() + ", \"decision_windows\": ${TestWindows.JSON}}"

    private fun hrNow(account: Account) = (account.door as Door.In).facts!!.hr

    /** The app's open screen, its access as number 7 without HR; [shown]: what the frame was last given. */
    private fun onTheOpenScreenWithAccess(test: OpenScreen.(shown: () -> Door.In) -> Unit) = onTheOpenScreen {
        server.boot = bootWith(7, hr = false)
        account.start()
        Recover.network(true)
        later(10_000)
        ended("the app's own question at the network's return")
        later(3_000)
        test { MainActivity::class.java.getDeclaredMethod("getDoor").apply { isAccessible = true }.invoke(screen.get()) as Door.In }
    }

    /** No question is on its way any more; the phone's time goes on meanwhile, as the waits of [OPEN_WORK] need it. */
    private fun OpenScreen.ended(what: String) = until(what) { later(100); !onItsWay() }

    /** [count] questions went and their end reached the screen. */
    private fun OpenScreen.went(count: Int, what: String) {
        val end = System.currentTimeMillis() + 10_000
        while (asked() < count || onItsWay()) {
            assertTrue("waited for: $what; asked ${asked()} of $count, owed ${account.accessOwed}, open ${Session.isOpen}, network ${Recover.online}, busy ${OPEN_WORK.busy}, on its way ${onItsWay()}, " +
                "front ${screen.get().lifecycle.currentState}, door ${account.door::class.simpleName}", System.currentTimeMillis() < end)
            Thread.sleep(10)
            later(100)
        }
        Thread.sleep(200)
        later(1)
        assertEquals(what, count, asked())
    }

    private fun accessPush(vararg more: Pair<String, String>) = org.robolectric.Robolectric.setupService(AlertService::class.java).onMessageReceived(
        com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").setData(mapOf("v" to "2", "kind" to "access_changed", *more)).build(),
    )

    private fun rounds(open: OpenScreen) = MainActivity::class.java.getDeclaredField("accessRounds").apply { isAccessible = true }.getInt(open.screen.get())

    /** Point 2: the alert reads the start answer again at once and the open screen follows it; the alert itself gives nothing. */
    @Test
    fun p396_theAlertMakesTheOpenAppFollowTheServer() = onTheOpenScreenWithAccess { shown ->
        val first = asked()
        assertFalse(shown().facts!!.hr)
        accessPush("role" to "HR Manager", "hr" to "true", "access_number" to "8")
        went(first + 1, "the start answer is read again")
        later(5_000)
        assertFalse("the server says as before: nothing changes, whatever the alert carries", shown().facts!!.hr)
        assertEquals("and nothing is said", 0, rounds(this))
        server.boot = bootWith(8, hr = true)
        accessPush()
        went(first + 2, "read again")
        later(5_000)
        assertTrue("the pages follow", shown().facts!!.hr)
        assertEquals("said once", 1, rounds(this))
        later(5 * minute)
        assertEquals(first + 2, asked())
    }

    /** Two changes in a row that look the same on the screen: each is said once, whatever else tells the screen meanwhile. */
    @Test
    fun p396_twoChangesThatLookTheSameAreSaidOnceEach() = onTheOpenScreenWithAccess { shown ->
        for ((round, number) in listOf(8, 9).withIndex()) {
            val before = asked()
            server.boot = bootWith(number, hr = true)
            accessPush()
            went(before + 1, "change ${round + 1}")
            later(5_000)
            assertTrue(shown().facts!!.hr)
            assertEquals(round + 1, rounds(this))
            repeat(3) {
                account.onChange()
                later(3_000)
            }
            assertEquals("nothing new: not said again", round + 1, rounds(this))
        }
    }

    /** The return to the front has no answer yet (core `AccessWatch.front`). */
    private fun OpenScreen.stillToAsk(): Boolean {
        val watch = account.javaClass.getDeclaredField("access").apply { isAccessible = true }.get(account)
        return watch.javaClass.getDeclaredField("front").apply { isAccessible = true }.getBoolean(watch)
    }

    /** The calls at the server that asked for the number, whoever made them. */
    private fun OpenScreen.asks() = server.requests.count { "X-Unformat-Access: 1" in it.head }

    /** Point 3: the alert was lost: at the return to the front the next call asks for the number; no call is added for it. */
    @Test
    fun p396_aLostAlertIsFoundByTheNumberAtTheFront() = aLostAlertIsFound(screenFirst = false)

    /** The same when a reading of the open screen leaves before the test's own call: that one asks, and no other while its answer is late. */
    @Test
    fun p396_aLostAlertIsFoundAlsoWhenAReadingOfTheScreenLeavesFirst() = aLostAlertIsFound(screenFirst = true)

    private fun aLostAlertIsFound(screenFirst: Boolean) = onTheOpenScreenWithAccess { shown ->
        val first = asked()
        server.boot = bootWith(8, hr = true)
        server.access = "8"
        account.transport.call(ping, emptyMap(), callId)
        assertFalse("not asked for within the few minutes", "X-Unformat-Access" in server.requests.last { it.path.endsWith(ping) }.head)
        assertFalse(account.accessOwed)
        val before = asks()
        account.accessFront()
        val late = java.util.concurrent.CountDownLatch(1)
        val reading = if (!screenFirst) null else {
            val waited = server.gateWaits.get()
            server.gate = "frappe.screen_reading" to late
            thread { account.reader.call("frappe.screen_reading", emptyMap(), callId) }.also { until("the screen's reading is at the server") { server.gateWaits.get() > waited } }
        }
        repeat(2) { account.transport.call(ping, emptyMap(), callId) }
        // Whichever signed-in call left first has it: the screen reads by itself too, so it need not be the test's own.
        until("the question went after the return to the front") { asks() > before }
        assertEquals("with one call only", before + 1, asks())
        late.countDown()
        reading?.join()
        went(first + 1, "another number: the start answer is read again")
        later(5_000)
        assertTrue(shown().facts!!.hr)
        assertEquals(1, rounds(this))
        assertFalse(account.accessOwed)
        assertEquals("and not asked again", before + 1, asks())
    }

    /** Point 3: every few minutes while the app is open, with a call it makes anyway; the same number is nothing. */
    @Test
    fun p396_everyFewMinutesACallAsksForTheNumber() = onTheOpenScreenWithAccess { _ ->
        server.access = "7"
        val earlier = asks()
        account.accessFront()
        account.transport.call(ping, emptyMap(), callId)
        until("asked at the front, by this call or one of the screen's") { asks() > earlier }
        // A call of the screen may have asked: its answer must be in before the time goes on, or the few minutes begin only then.
        until("and answered") { !stillToAsk() }
        val before = asks()
        val first = asked()
        repeat(3) { account.transport.call(ping, emptyMap(), callId) }
        assertEquals(before, asks())
        running += 5 * minute
        repeat(3) { account.transport.call(ping, emptyMap(), callId) }
        until("asked again") { asks() > before }
        assertEquals("one of the calls", before + 1, asks())
        later(3_000)
        assertEquals("the same access: nothing is read again", first, asked())
    }

    /** No signal when the alert came (or the server could not answer): it stays owed and goes by itself at the passes. */
    @Test
    fun p396_withoutAnAnswerItStaysOwedAndGoesByItself() = onTheOpenScreenWithAccess { shown ->
        val first = asked()
        Recover.network(false)
        accessPush()
        later(3_000)
        assertEquals("no network: nothing is asked", first, asked())
        assertTrue(account.accessOwed)
        server.boot = null
        server.bootstrapStatus = 503
        Recover.network(true)
        later(3_000)
        went(first + 1, "the network is back")
        assertTrue("no answer: the same screen, still owed", account.accessOwed && !shown().facts!!.hr)
        server.boot = bootWith(8, hr = true)
        later(8_000)
        went(first + 2, "again by itself")
        later(5_000)
        assertTrue(shown().facts!!.hr)
        assertFalse(account.accessOwed)
    }

    /** Point 4: what is open is finished first: nothing is read for the alert, and an answer that comes meanwhile waits. */
    @Test
    fun p396_whatIsOpenIsFinishedFirst() = onTheOpenScreenWithAccess { shown ->
        val first = asked()
        fun question(open: Boolean) = MainActivity::class.java.getDeclaredMethod("setAsking", Boolean::class.java).apply { isAccessible = true }.invoke(screen.get(), open)
        server.boot = bootWith(8, hr = true)
        question(true)
        accessPush()
        later(minute)
        assertEquals("a fingerprint question is open", first, asked())
        account.start(byItself = true) // the app's own question, on its way before the fingerprint's opened
        later(5_000)
        assertTrue(hrNow(account))
        assertFalse("the page under the question stays", shown().facts!!.hr)
        assertEquals(0, rounds(this))
        question(false)
        later(1_000)
        assertFalse("nor right after it: its save follows", shown().facts!!.hr)
        later(3_000)
        assertTrue(shown().facts!!.hr)
        assertEquals(1, rounds(this))
    }

    /**
     * P384 with P396: the changed access comes with a minimum version this app does not have. "Update the app" is shown at once,
     * also over an open question, and nothing is said of the access; it is said once, when the app may go on.
     */
    @Test
    fun p396_aRequiredUpdateGoesBeforeTheChangedAccess() = onTheOpenScreenWithAccess { shown ->
        fun door() = MainActivity::class.java.getDeclaredMethod("getDoor").apply { isAccessible = true }.invoke(screen.get())
        fun question(open: Boolean) = MainActivity::class.java.getDeclaredMethod("setAsking", Boolean::class.java).apply { isAccessible = true }.invoke(screen.get(), open)
        val first = asked()
        val none = "\"minimum_app_version\": \"0.0.0\""
        server.boot = bootWith(8, hr = true).also { assertTrue(none in it) }.replace(none, "\"minimum_app_version\": \"0.2.0\"")
        question(true)
        accessPush()
        account.start(byItself = true) // on its way before the question opened
        later(1)
        assertEquals("not held back", Door.Update("0.1.0", "0.2.0"), door())
        question(false)
        later(minute)
        assertEquals("the page asks at its own times, not for the access", first + 1, asked())
        assertEquals(Door.Update("0.1.0", "0.2.0"), door())
        assertEquals(0, rounds(this))
        assertTrue("still owed", account.accessOwed)
        server.boot = bootWith(8, hr = true)
        account.start(byItself = true)
        later(5_000)
        assertTrue(shown().facts!!.hr)
        assertEquals("said once", 1, rounds(this))
        assertFalse(account.accessOwed)
        assertEquals(first + 2, asked())
    }

    /** Point 4: a decision on its way ends before the pages follow. */
    @Test
    fun p396_aDecisionBeingSentIsFinishedFirst() = onTheOpenScreenWithAccess { _ ->
        later(3_000)
        assertFalse(OPEN_WORK.busy)
        val held = java.util.concurrent.CountDownLatch(1)
        server.gate = com.example.erp.core.OtherApprovals.DECIDE to held
        val sending = thread { account.transport.call(com.example.erp.core.OtherApprovals.DECIDE, mapOf("name" to "PO-1", "action" to "Approve", "request_id" to callId), callId) }
        until("it is on its way") { server.gateWaits.get() == 1 }
        val first = asked()
        accessPush()
        later(10_000)
        assertTrue(OPEN_WORK.busy)
        assertEquals(first, asked())
        held.countDown()
        sending.join(5_000)
        later(3_000)
        went(first + 1, "after it")
    }

    /** Point 4 with P370: a drawn fence its page sends is bound to the sign-in and is still finished first; the recovery pass holds nothing back. */
    @Test
    fun p396_aDrawnFenceItsPageSendsIsFinishedFirst() = onTheOpenScreenWithAccess { _ ->
        val propose = com.example.erp.core.DrawnFence.PROPOSE
        server.gateS = 30 // a slow computer: the held send never goes by itself
        for (page in listOf(false, true)) {
            later(3_000)
            assertFalse(OPEN_WORK.busy)
            val held = java.util.concurrent.CountDownLatch(1)
            val waited = server.gateWaits.get()
            server.gate = propose to held // before the fence is kept: the open screen's own pass may send it too
            if (!page) assertTrue(kept(account, ServerWalk.DRAWN, """{"draw-request-Yard":${fence("Yard")}}"""))
            val sending = thread { if (page) fences(account).proposeDrawn(mapOf("request_id" to "draw-request-Yard", "label" to "Yard")) else fences(account).sendDrawn() }
            until("it is on its way") { server.gateWaits.get() > waited }
            assertEquals("sent by its page: $page", page, OPEN_WORK.busy)
            val first = asked()
            if (page) {
                accessPush()
                later(10_000)
                assertEquals(first, asked())
            }
            held.countDown()
            sending.join(30_000)
            assertFalse(sending.isAlive)
            if (page) {
                later(3_000)
                went(first + 1, "after it")
            } else until("sent, so nothing of it is left for the next round") { drawn() == null }
        }
    }

    /**
     * The access is taken away while nobody touches the open app: the alert alone makes the phone erase everything unsent as P370
     * says (the outbox, the walk, the leave request, the signed drawn fences, the site times, the chat messages), counted in one
     * sentence, and the pages go at once.
     */
    @Test
    fun p396_anAccessTakenAwayErasesAndCountsAllUnsentWork() {
        for (code in listOf("account_disabled", "no_access")) {
            OutboxStoreTest.newStore() // of this test's app: an earlier test's store would empty that one's files
            onTheOpenScreenWithAccess { _ ->
                later(3_000)
                val first = asked()
                // The open screen's own pass never sends a fence away before the refusal: it would wait at the server.
                val held = java.util.concurrent.CountDownLatch(1)
                server.gateS = 30
                server.gate = com.example.erp.core.DrawnFence.PROPOSE to held
                timesAndChat(twoTimes, 3) {
                    assertTrue(OutboxStore.of(app).keep(waitingCheckIn()))
                    keepWalkAndLeave(account)
                    assertTrue(kept(account, ServerWalk.DRAWN, twoFences))
                    if (code == "no_access") {
                        server.boot = null
                        server.bootstrapStatus = 403
                        server.bootstrapCode = code
                    } else {
                        server.valid.clear()
                        server.tokenCode = code
                    }
                    accessPush()
                    went(first + 1, "the alert asks the server")
                    later(1)
                    assertEquals(code, refusedDoor(code, erased(10)), account.door)
                    assertEquals("$code: the screen too", account.door, MainActivity::class.java.getDeclaredMethod("getDoor").apply { isAccessible = true }.invoke(screen.get()))
                    assertNull(Safe(app).sealed(OutboxStore.NAME))
                    assertEquals(listOf(false, false), walkAndLeave())
                    assertNull(drawn())
                    assertFalse(SendSafe.has(app, SendSafe.FENCE_EVENTS))
                    assertFalse(ChatStore.dir(app).exists())
                    assertFalse(eraseDue())
                    assertEquals(0, unsaid())
                }
                held.countDown()
            }
        }
    }

    /** A role taken away takes nothing that waits on the phone: a kept decision stays in the outbox and goes; the server decides it. */
    @Test
    fun p396_unsentWorkStaysWhenARoleIsTakenAway() = Pretend().use { server ->
        OutboxStoreTest.newStore()
        server.boot = bootWith(8, hr = true)
        val account = signedInAndOpen(server)
        until("in") { account.door is Door.In }
        armedNow()
        val method = com.example.erp.core.OtherApprovals.DECIDE
        server.scripted[method] = ArrayDeque(listOf(503 to "{}", 403 to """{"exc_type": "PermissionError", "code": "not_allowed"}"""))
        assertTrue(Saver(Tracer(), account.transport).save(callId, "Decide approval", method, mapOf("name" to "PO-1", "action" to "Approve", "request_id" to callId)).kept)
        server.boot = bootWith(7, hr = false)
        account.accessAlert()
        account.start(byItself = true)
        assertTrue((account.door as Door.In).accessChanged && !hrNow(account))
        val box = OutboxStore.of(app)
        assertNotNull("still there", box.keptDecision(callId))
        server.scripted[com.example.erp.core.Requests.STATUS] = ArrayDeque(listOf(200 to """{"message": {"received": false, "state": "not_received", "keep_days": 90}}"""))
        box.flush(account.transportFor(account.signInNumber), account.readerFor(account.signInNumber), Tracer(), pause = {})
        assertEquals("sent to the server, which refused it", 2, server.requests.count { it.path.endsWith(method) })
        assertEquals("and the person is told: ${box.told}", 1, box.told.size)
        box.forget()
        Unit
    }

    /** Locked: nothing is asked for the alert; the start answer of the unlock does it, and it is said then. Signed out: nothing at all. */
    @Test
    fun p396_aLockedAppAndASignedOutOneAskNothing() = Pretend().use { server ->
        server.boot = bootWith(7, hr = false)
        val account = signedInAndOpen(server)
        until("in") { account.door is Door.In }
        faceReadsDone(server) // begun by the sign-in, while the app was not locked
        Session.lock()
        val before = server.requests.size
        account.accessAlert()
        account.transport.call(ping, emptyMap(), callId)
        assertEquals("a locked app sends nothing", emptyList<String>(), server.asked.drop(before)) // names what came late
        server.boot = bootWith(8, hr = true)
        Session.open(ByteArray(32) { 7 })
        assertTrue(account.opened())
        account.start()
        assertTrue((account.door as Door.In).accessChanged)
        assertFalse(account.accessOwed)
        account.start()
        assertFalse("said once", (account.door as Door.In).accessChanged)
        account.accessAlert()
        account.signOut(null)()
        assertFalse(account.accessOwed)
    }

    /** A server without the number (before this release) is compared with nothing: no header, nothing said. */
    @Test
    fun p396_aServerWithoutTheNumberIsAskedNothing() = Pretend().use { server ->
        server.boot = bootWith(null, hr = false)
        val account = signedInAndOpen(server)
        until("in") { account.door is Door.In }
        account.accessFront()
        account.transport.call(ping, emptyMap(), callId)
        assertTrue(server.requests.none { "X-Unformat-Access" in it.head })
        server.boot = bootWith(null, hr = true)
        account.start()
        assertFalse((account.door as Door.In).accessChanged)
    }
}
