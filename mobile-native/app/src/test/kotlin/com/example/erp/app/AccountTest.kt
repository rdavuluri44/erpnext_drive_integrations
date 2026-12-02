package com.example.erp.app

import android.content.Context
import com.example.erp.core.AppSettings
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
    private var wall = 1_000_000L
    private var running = 50_000L
    private val ping = "frappe.ping"
    private val callId = "req_0123456789abcdef"

    private class Request(val path: String, val head: String, val body: String) {
        val bearer: String? get() = head.lineSequence().firstOrNull { it.startsWith("Authorization:", ignoreCase = true) }?.substringAfter("Bearer ")?.trim()
        val form: Map<String, String> get() = body.split("&").filter { "=" in it }.associate { URLDecoder.decode(it.substringBefore("="), "UTF-8") to URLDecoder.decode(it.substringAfter("="), "UTF-8") }
    }

    /** A server that answers every request by its script and keeps what it was sent. */
    private class Pretend : AutoCloseable {
        private val socket = ServerSocket(0, 20, InetAddress.getByName("127.0.0.1"))
        val requests = CopyOnWriteArrayList<Request>()
        val base: String = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
        val config = SignInConfig(base, "client-1", "erp.example.com", "/app/signed-in")

        // The script: what this server says. Changed by a test to play a path.
        @Volatile var user = "a@example.com"
        @Volatile var minimum = "0.0.0"
        @Volatile var contract: String? = SignIn.KNOWN_CONTRACTS.first()
        @Volatile var settings: String? = null
        @Volatile var bootstrapStatus = 200
        @Volatile var codeStatus = 200
        @Volatile var renewStatus = 200
        @Volatile var challenge: String? = null

        /** Holds a renewal's answer until opened, to play a renewal that is still on its way. */
        @Volatile var renewGate: java.util.concurrent.CountDownLatch? = null

        /** Holds the answer to a ping until opened, to play a call that is still on its way. */
        @Volatile var pingGate: java.util.concurrent.CountDownLatch? = null

        /** False: the server hands out tokens and then accepts none of them (an account switched off). */
        @Volatile var acceptsWhatItIssues = true

        /** The access tokens the server accepts; a renewal ends the one before. */
        val valid: MutableSet<String> = java.util.Collections.synchronizedSet(mutableSetOf())

        @Volatile var issued = 0

        @Volatile var revoked = 0

        private fun issue(): String {
            issued++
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
                        renewStatus != 200 -> renewStatus to refused
                        form["refresh_token"] == "refresh-$issued" -> 200 to issue()
                        else -> 400 to refused
                    }
                    else -> 400 to """{"error": "unsupported_grant_type"}"""
                }
            }
            if (method == "frappe.ping") pingGate?.await(5, java.util.concurrent.TimeUnit.SECONDS)
            // Everything else needs a token the server still accepts.
            if (request.bearer !in valid) return 401 to """{"exc_type": "AuthenticationError"}"""
            return when (method) {
                SignIn.BOOTSTRAP -> if (bootstrapStatus != 200) bootstrapStatus to """{"exc_type": "PermissionError"}""" else 200 to """{"message": {"user": "$user", "full_name": "Person of $user", "manager": false,
                    "sites": [{"name": "SITE-1", "label": "Site A"}], "check_in_sites": [], "employee": null, "version": "0.2.0",
                    "contract": ${contract?.let { "\"$it\"" }}, "minimum_app_version": "$minimum"${settings?.let { ", \"settings\": $it" }.orEmpty()}}}"""
                SignIn.REVOKE -> {
                    revoked++
                    valid.clear()
                    200 to "{}"
                }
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
                    client.getOutputStream().apply { write("HTTP/1.1 $status Answer\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray() + bytes); flush() }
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

    private fun account(server: Pretend, version: String = "0.1.0", config: SignInConfig = server.config, tracer: Tracer = Tracer()) =
        Account(app, config, version, PhoneLock(app), tracer, wall = { wall }, running = { running })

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
        Session.lock()
        SettingsInUse.now = settingsBefore
        forgetHrDraft()
        forgetTaskDraft()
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
        assertEquals(setOf("user", "lock-away-minutes", "lock-misses", "lock-offline-hours"), plain(Account.FILE).keys)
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
        assertEquals(listOf(ping, SignIn.TOKEN, ping), server.asked)
        assertEquals(listOf("access-1", null, "access-2"), server.requests.map { it.bearer })
        assertEquals("the same call again", server.requests[0].body, server.requests[2].body)
        assertTrue("with the same tracking number", server.requests[2].head.contains("X-Request-ID: $callId"))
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
        assertEquals(listOf(ping, SignIn.TOKEN), server.asked)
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
        assertEquals(2, server.asked.size)
    }

    @Test
    fun s14ARenewalWithoutAnAnswerKeepsTheSignIn() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.valid.clear()
        server.renewStatus = 503
        // Still signed in, so the call is "no connection", never "signed out" (review, 30 Nov).
        assertTrue(account.transport.call(ping, emptyMap(), callId) is Reply.NoConnection)
        assertEquals("a@example.com", person(account.door))
        assertEquals("access-1", Tokens.parse(stored(Account.TOKENS))?.access)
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
    fun s15ARefusalRightAfterAGoodRenewalSignsOutAndNeverLoops() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.requests.clear()
        // The account was switched off: whatever the server still hands out, it accepts none of it.
        server.valid.clear()
        server.acceptsWhatItIssues = false
        assertEquals(401, (account.transport.call(ping, emptyMap(), callId) as Reply.Answer).status)
        assertEquals("one renewal, the call once more, and no further", listOf(ping, SignIn.TOKEN, ping), server.asked)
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
        val photo = java.io.File(java.io.File(app.cacheDir, "photos"), "attendance.jpg").apply { parentFile!!.mkdirs(); writeText("a face") }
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
        assertFalse("a photo the camera left behind", photo.exists())
        assertEquals("the settings in use", AppSettings.DEFAULTS.remindHours, SettingsInUse.now.remindHours)
        assertFalse(account.waiting)
        assertEquals("the phone's own Outdoor switch stays", mapOf("outdoor-forced" to true), plain("display"))
        assertEquals(Welcome.NeedsSignIn(Account.SIGNED_OUT), screen(KeyState.NONE, false, account))

        tellServer()
        assertEquals(listOf(SignIn.FORGET_PHONE, SignIn.REVOKE), server.asked)
        assertEquals("access-1", server.requests[0].bearer)
        assertEquals("""{"token":"delivery-address-1"}""", server.requests[0].body)
        assertEquals("the gateway lets the revoke through only with the token as a header", "access-1", server.requests[1].bearer)
        assertEquals(mapOf("token" to "access-1", "client_id" to "client-1"), server.requests[1].form)
        assertEquals(1, server.revoked)
        assertEquals("told: the sentence stays", Door.Out(Account.SIGNED_OUT), account.door)
        // Nothing can be called any more.
        assertEquals(Reply.Answer(401), account.transport.call(ping, emptyMap(), callId))
        assertEquals(2, server.asked.size)
    }

    @Test
    fun s17SignOutWithoutAConnectionWipesTheSameAndSaysTheServerWasNotTold() = Pretend().use { server ->
        val account = signedInAndOpen(server)
        server.close()
        val tellServer = account.signOut(null)
        assertEquals(nothing, storedRaw())
        assertFalse(PhoneLock.hasKey(app))
        assertFalse(Session.isOpen)
        assertNull(account.user)
        assertEquals(Door.Out(Account.SIGNED_OUT), account.door)
        tellServer()
        assertEquals(Door.Out(Account.SIGNED_OUT + " " + Account.NOT_TOLD), account.door)
        // A phone that was never signed in has nothing to tell and nothing more to say.
        val nobody = account(server)
        nobody.signOut(null)()
        assertEquals(Door.Out(Account.SIGNED_OUT), nobody.door)
    }

    @Test
    fun s19ASignedInPersonTheServerDoesNotAllowIsToldSoAndNothingIsKept() = Pretend().use { server ->
        val account = account(server)
        server.bootstrapStatus = 403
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
        assertEquals("an empty field is the default", true, SettingsInUse.now.leaveApply)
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
        assertEquals(Welcome.Stuck(SignInFailure.WHO_UNKNOWN.sentence, retry = true), screen(KeyState.NONE, false, account))
        // Even an open safe takes nothing while nobody is named.
        Session.open(ByteArray(32) { 7 })
        account.opened()
        assertEquals(nothing, storedRaw())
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
        // What cannot be read is handed on as it is (the rules then say so); a text that is no answer is nothing.
        assertEquals("oops", Account.startMap(Account.startText(mapOf("settings" to "oops")))["settings"])
        assertEquals(nothing, Account.startMap("not json"))
    }
}
