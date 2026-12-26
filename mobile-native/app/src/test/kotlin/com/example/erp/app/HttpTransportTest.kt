package com.example.erp.app

import com.example.erp.core.MailReply
import com.example.erp.core.Outcome
import com.example.erp.core.Point
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URI
import kotlin.concurrent.thread
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The real connection against a pretend server on this computer: what is sent, and how every answer is read. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HttpTransportTest {
    private val id = "req_0123456789abcdef"

    /** Answers one request with a fixed answer and keeps what it was sent. */
    private class Pretend(status: Int, body: String, extraHeaders: String = "") : AutoCloseable {
        private val socket = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))

        @Volatile
        var request = ""
        private val worker = thread {
            runCatching {
                socket.accept().use { client ->
                    val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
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
                    request = head.toString() + "\n" + String(chars, 0, read)
                    val bytes = body.toByteArray()
                    val headers = "HTTP/1.1 $status Answer\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n$extraHeaders\r\n"
                    client.getOutputStream().apply { write(headers.toByteArray() + bytes); flush() }
                }
            }
        }
        val base: String get() = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()

        override fun close() {
            if (request.isEmpty()) socket.close() // nobody called: stop waiting
            worker.join(3000)
            socket.close()
        }
    }

    private fun address(scheme: String, rest: String) = "$scheme://$rest"

    /** b110 (Opus): only a refusal in Frappe's own frame is marked; a gateway's page or bare JSON never is. */
    @Test
    fun aFrappeRefusalIsMarkedAndAGatewayPageIsNot() {
        fun answer(status: Int, body: String) = Pretend(status, body).use { server -> HttpTransport(server.base).call("frappe.ping", emptyMap(), id) as Reply.Answer }
        assertTrue(answer(417, """{"exc_type": "ValidationError", "exception": "No."}""").frappe)
        assertFalse("a gateway's page", answer(404, "404 page not found").frappe)
        assertTrue("Frappe's own 404", answer(404, """{"exc_type": "DoesNotExistError", "exception": "Not found."}""").frappe)
        assertFalse("bare JSON", answer(409, """{"message": "Conflict"}""").frappe)
    }

    /** P321: the server's own time comes from the answer's `Date` header; without one, or a damaged one, there is none. */
    @Test
    fun anAnswersDateHeaderIsTheServersTime() {
        fun answer(header: String) = Pretend(200, "{\"message\": {\"count\": 0}}", header).use { server ->
            HttpTransport(server.base).callWithSendToken("T".repeat(43), "frappe.ping", emptyMap(), id, read = true) as Reply.Answer
        }
        assertEquals(java.time.Instant.parse("2026-12-22T04:00:00Z").toEpochMilli(), answer("Date: Tue, 22 Dec 2026 04:00:00 GMT\r\n").serverMs)
        assertNull(answer("").serverMs)
        assertNull(answer("Date: soon\r\n").serverMs)
    }

    /** DA-1 (Opus M1): a refusal's code read from a header when the server sends it there; harmless without one. */
    @Test
    fun aRefusalsCodeIsReadFromItsHeaders() {
        assertEquals("account_disabled", headerCode("account_disabled", null))
        assertEquals("account_disabled", headerCode(null, """Bearer realm="api", error="account_disabled""""))
        assertEquals("the plain header first", "no_access", headerCode("no_access", """Bearer error="account_disabled""""))
        assertNull(headerCode(null, null))
        assertNull(headerCode(null, "Bearer realm=\"api\""))
        assertNull("only a plain code", headerCode("Account Disabled!", null))
    }

    /**
     * b56 (core `Spread` S6 to S11): a 429 or 503 with Retry-After holds that call: the next try of it (by itself or a
     * tap) is answered at once on the phone, nothing is sent; other calls go; without the header nothing is held.
     */
    @Test
    fun retryAfterHoldsThatCallAndATapIsAnsweredAtOnce() {
        var now = 0L
        val hold = com.example.erp.core.SlowDown { now }
        Pretend(429, "{}", "Retry-After: 120\r\n").use { server ->
            val http = HttpTransport(server.base, slowDown = hold)
            assertEquals(429, (http.call("frappe.ping", emptyMap(), id) as Reply.Answer).status)
            assertEquals(120_000L, hold.leftMs("frappe.ping"))
            val started = System.nanoTime()
            assertEquals(Reply.Answer(429), http.call("frappe.ping", emptyMap(), id))
            assertTrue("answered at once, never delayed", (System.nanoTime() - started) / 1_000_000 < 500)
            val saved = Saver(Tracer(), http).save(id, "Check-in", "frappe.ping", emptyMap())
            assertEquals("Please try again later.", saved.sentence)
            assertTrue(saved.slowDown)
        }
        Pretend(503, "{}", "Retry-After: Tue, 08 Dec 2099 10:00:00 GMT\r\n").use { server ->
            HttpTransport(server.base, slowDown = hold).call("custom_hr.api.other", emptyMap(), id)
            assertEquals("a date is followed, capped at 30 minutes", com.example.erp.core.SlowDown.CAP_MS, hold.leftMs("custom_hr.api.other"))
        }
        Pretend(429, "{}").use { server ->
            HttpTransport(server.base, slowDown = hold).call("custom_hr.api.third", emptyMap(), id)
            assertFalse("no header: nothing held", hold.held("custom_hr.api.third"))
        }
        now += 120_000
        Pretend(200, "{\"message\": {}}").use { server ->
            assertEquals("the wait is over: sent", 200, (HttpTransport(server.base, slowDown = hold).call("frappe.ping", emptyMap(), id) as Reply.Answer).status)
            assertTrue(server.request.startsWith("POST /api/method/frappe.ping"))
        }
    }

    /** b87 (P216): a sign-in form's 401 keeps its body, so the token endpoint's own code reaches the app. */
    @Test
    fun aSignInFormsRefusalKeepsItsCode() {
        Pretend(401, """{"exc_type": "AuthenticationError", "code": "refresh_reused"}""").use { server ->
            val reply = HttpTransport(server.base).form("frappe.integrations.oauth2.get_token", "grant_type=refresh_token&refresh_token=r", id) as Reply.Answer
            assertEquals(401, reply.status)
            assertEquals("refresh_reused", reply.fields["code"])
        }
    }

    /** Opus S-3, S-4: a 401 with `X-Error-Code: account_disabled` and a page for a body; only a 401 reads the header. */
    @Test
    fun a401sCodeComesFromItsHeaderEvenWithAPageForABody() {
        val header = "X-Error-Code: account_disabled\r\n"
        Pretend(401, "<html>Not allowed</html>", header).use { server ->
            assertEquals(Reply.Answer(401, null, mapOf("code" to "account_disabled")), (HttpTransport(server.base).callAs("t", "frappe.ping", emptyMap(), id, read = true) as Reply.Answer).copy(tookMs = 0))
        }
        Pretend(401, "<html>Not allowed</html>", header).use { server ->
            val part = java.io.File.createTempFile("s3-face", ".part").apply { delete() }
            assertEquals(Fetched.Refused(401, "account_disabled"), HttpTransport(server.base).fetch("t", "custom_hr.api.face_file", mapOf("name" to "a"), part, 10, id))
        }
        Pretend(503, "<html>Busy</html>", header).use { server ->
            assertEquals("not a 401: as before", Reply.Answer(503), (HttpTransport(server.base).callAs("t", "frappe.ping", emptyMap(), id, read = true) as Reply.Answer).copy(tookMs = 0))
        }
    }

    /** S2 / DA-2: `X-Unformat-Code: account_disabled` on a 401 is read as the body's code; on any other status never. */
    @Test
    fun da2_theServersOwnCodeHeaderIsReadOnlyOnA401() {
        val header = "X-Unformat-Code: account_disabled\r\n"
        Pretend(401, "", header).use { server ->
            assertEquals(Reply.Answer(401, null, mapOf("code" to "account_disabled")), (HttpTransport(server.base).callAs("t", "frappe.ping", emptyMap(), id) as Reply.Answer).copy(tookMs = 0))
        }
        Pretend(401, "", header).use { server ->
            val part = java.io.File.createTempFile("da2-face", ".part").apply { delete() }
            assertEquals(Fetched.Refused(401, "account_disabled"), HttpTransport(server.base).fetch("t", "custom_hr.api.face_file", mapOf("name" to "a"), part, 10, id))
        }
        Pretend(401, """{"code": "sign_in_expired"}""", header + "Content-Type: application/json\r\n").use { server ->
            assertEquals("the body's code wins", "sign_in_expired", (HttpTransport(server.base).callAs("t", "frappe.ping", emptyMap(), id, read = true) as Reply.Answer).fields["code"])
        }
        for (status in listOf(403, 409, 503)) Pretend(status, "", header).use { server ->
            assertNull("not a 401: never read ($status)", (HttpTransport(server.base).callAs("t", "frappe.ping", emptyMap(), id) as Reply.Answer).fields["code"])
        }
        Pretend(403, "", header).use { server ->
            val part = java.io.File.createTempFile("da2-face", ".part").apply { delete() }
            assertEquals(Fetched.Refused(403, null), HttpTransport(server.base).fetch("t", "custom_hr.api.face_file", mapOf("name" to "a"), part, 10, id))
        }
    }

    /** b82: an `X-Unformat-Code` that is not a plain code is read as missing: `X-Error-Code` counts, as without it. */
    @Test
    fun b82_aMalformedOwnCodeHeaderFallsBackToTheErrorCode() {
        assertEquals("account_disabled", ownCode("account_disabled", "no_access"))
        assertEquals("no_access", ownCode("Account Disabled!", "no_access"))
        assertEquals("no_access", ownCode("", "no_access"))
        assertEquals("no_access", ownCode(null, "no_access"))
        assertNull(ownCode("Account Disabled!", null))
        val header = "X-Unformat-Code: Account Disabled!\r\nX-Error-Code: account_disabled\r\n"
        Pretend(401, "", header).use { server ->
            assertEquals("account_disabled", (HttpTransport(server.base).callAs("t", "frappe.ping", emptyMap(), id) as Reply.Answer).fields["code"])
        }
        Pretend(401, "", header).use { server ->
            val part = java.io.File.createTempFile("b82-face", ".part").apply { delete() }
            assertEquals(Fetched.Refused(401, "account_disabled"), HttpTransport(server.base).fetch("t", "custom_hr.api.face_file", mapOf("name" to "a"), part, 10, id))
        }
    }

    /** Cleanup 2.40: `entry_photo` answers the picture itself: its bytes in memory; anything else is no picture. */
    @Test
    fun anEntrysPictureIsReadAsBytesAndOnlyAnImageIsAPicture() {
        Pretend(200, "JPEG-BYTES", "Content-Type: image/jpeg\r\n").use { server ->
            val got = HttpTransport(server.base).picture("token-abc", "custom_hr.api.entry_photo", mapOf("name" to "FAE-1"), id)
            assertEquals("JPEG-BYTES", got?.let { String(it) })
            val sent = server.request
            assertTrue(sent, sent.startsWith("GET /api/method/custom_hr.api.entry_photo?name=FAE-1 HTTP/1.1"))
            assertTrue(sent, sent.contains("Authorization: Bearer token-abc"))
            assertFalse("the token is never part of an address", sent.lineSequence().first().contains("token"))
        }
        // At most 8 MiB: one byte more is no picture.
        Pretend(200, "x".repeat(8 * 1_048_576 + 1), "Content-Type: image/jpeg\r\n").use { server ->
            assertNull(HttpTransport(server.base).picture("t", "custom_hr.api.entry_photo", mapOf("name" to "FAE-1"), id))
        }
        Pretend(200, "x".repeat(8 * 1_048_576), "Content-Type: image/jpeg\r\n").use { server ->
            assertEquals(8 * 1_048_576, HttpTransport(server.base).picture("t", "custom_hr.api.entry_photo", mapOf("name" to "FAE-1"), id)?.size)
        }
        // A JSON answer, a refusal and a redirect are no picture.
        Pretend(200, """{"message": {}}""", "Content-Type: application/json\r\n").use { server ->
            assertNull(HttpTransport(server.base).picture("t", "custom_hr.api.entry_photo", mapOf("name" to "FAE-1"), id))
        }
        Pretend(404, """{"code": "not_found"}""", "Content-Type: application/json\r\n").use { server ->
            assertNull(HttpTransport(server.base).picture("t", "custom_hr.api.entry_photo", mapOf("name" to "FAE-1"), id))
        }
        Pretend(302, "", "Location: /elsewhere/x.jpg\r\nContent-Type: image/jpeg\r\n").use { server ->
            assertNull(HttpTransport(server.base).picture("t", "custom_hr.api.entry_photo", mapOf("name" to "FAE-1"), id))
        }
    }

    /** b99 (FaceQueue Q11): a refused picture hands its status and the server's code to `refused`; nothing else does. */
    @Test
    fun aRefusedPictureSaysItsStatusAndCode() {
        val method = "erpnext_drive_integrations.custom_hr.api.face_queue_photo"
        for (status in listOf(429, 403)) {
            Pretend(status, """{"code": "limit_reached", "exc_type": "RateLimitExceededError"}""", "Content-Type: application/json\r\n").use { server ->
                val got = mutableListOf<Reply.Answer>()
                assertNull(HttpTransport(server.base).picture("t", method, mapOf("name" to "FFC-1"), id) { got += it })
                assertEquals(status, got.single().status)
                assertEquals("limit_reached", got.single().fields["code"])
            }
        }
        // A 200 that is not an image is no picture, and no refusal either.
        Pretend(200, """{"message": {}}""", "Content-Type: application/json\r\n").use { server ->
            val got = mutableListOf<Reply.Answer>()
            assertNull(HttpTransport(server.base).picture("t", method, mapOf("name" to "FFC-1"), id) { got += it })
            assertTrue(got.isEmpty())
        }
        // A refusal far larger than any answer is read only up to the cap: the status still comes, no code is guessed.
        Pretend(429, """{"code": "limit_reached", "x": """" + "a".repeat(3 * 1_048_576) + "\"}", "Content-Type: application/json\r\n").use { server ->
            val got = mutableListOf<Reply.Answer>()
            assertNull(HttpTransport(server.base).picture("t", method, mapOf("name" to "FFC-1"), id) { got += it })
            assertEquals(429, got.single().status)
            assertNull("cut at the cap: not read as JSON", got.single().fields["code"])
        }
    }

    @Test
    fun aCallCarriesItsTrackingNumberAndTokenAndReadsTheRecordBack() {
        Pretend(200, """{"message": {"name": "FAE-1", "state": "Submitted", "remarks": null, "count": 3}}""").use { server ->
            val reply = HttpTransport(server.base) { "token-abc" }.call("custom_hr.api.self_check_in", mapOf("site" to "SITE-0001", "remarks" to null), id)
            assertEquals(Reply.Answer(200, null, mapOf("name" to "FAE-1", "state" to "Submitted", "remarks" to null, "count" to "3")), (reply as Reply.Answer).copy(tookMs = 0))
            val sent = server.request
            assertTrue(sent, sent.startsWith("POST /api/method/custom_hr.api.self_check_in HTTP/1.1"))
            assertTrue(sent, sent.contains("X-Request-ID: $id"))
            assertTrue("the app's own client names its version (P158)", sent.contains("X-App-Version: ${BuildConfig.VERSION_NAME}"))
            assertTrue(sent, sent.contains("Authorization: Bearer token-abc"))
            assertTrue(sent, sent.endsWith("""{"site":"SITE-0001","remarks":null}"""))
            assertFalse("the token is never part of an address", sent.lineSequence().first().contains("token"))
        }
    }

    /** P331: a call that may no longer go when its turn comes sends no request at all, whatever its kind. */
    @Test
    fun p331_aCallThatMayNoLongerGoSendsNothing() {
        val no = { false }
        fun quiet(what: String, call: (HttpTransport) -> Any?): Any? = Pretend(200, "{}").use { server ->
            call(HttpTransport(server.base)).also { Thread.sleep(50); assertTrue("$what: ${server.request}", server.request.isBlank()) }
        }
        fun held(reply: Any?) = assertTrue("$reply", (reply as Reply.NoConnection).let { !it.sent })
        held(quiet("a read") { it.callAs("t", "frappe.ping", emptyMap(), id, read = true, go = no) })
        held(quiet("a save") { it.callAs("t", "frappe.ping", emptyMap(), id, go = no) })
        held(quiet("a decision") { it.callAs("t", com.example.erp.core.OtherApprovals.DECIDE, mapOf("name" to "PE-1"), id, go = no) })
        held(quiet("the send token") { it.callWithSendToken("send-token_123", "custom_hr.api.self_check_in", emptyMap(), id, go = no) })
        val part = java.io.File.createTempFile("p331", ".part")
        assertTrue(quiet("a file") { it.fetch("t", "custom_hr.api.file", emptyMap(), part, 10, id, go = no) } is Fetched.Lost)
        assertNull(quiet("a picture") { it.picture("t", "custom_hr.api.photo", emptyMap(), id, go = no) })
        part.delete()
    }

    /** BG-1 (J15): the send-only token goes in its own header, alone: no `Authorization`, no waiting check-in's header. */
    @Test
    fun theSendTokenGoesAloneInItsOwnHeader() {
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base) { "token-abc" }.apply { pendingCheckIn = { "eyJ1Ijoi.MEUCIQ" } }
                .callWithSendToken("send-token_123", "custom_hr.api.self_check_in", mapOf("payload" to "{}"), id)
            val sent = server.request
            assertTrue(sent, sent.contains("X-Unformat-Send-Token: send-token_123"))
            assertFalse("never with Authorization", sent.contains("Authorization"))
            assertFalse("never with the sign-in's waiting check-in", sent.contains("Pending-Check-In"))
            assertFalse("no cookie", sent.contains("Cookie"))
            assertTrue(sent.contains("X-App-Version: ${BuildConfig.VERSION_NAME}"))
        }
        Pretend(200, "{}").use { server ->
            // SD10: even a decision's method, with a signer at hand, goes unsigned with the send token (the server refuses it).
            HttpTransport(server.base) { "token-abc" }.apply { signDecision = { _, _, _ -> "eyJ1Ijoi.MEUCIQ" } }
                .callWithSendToken("send-token_123", com.example.erp.core.OtherApprovals.DECIDE, mapOf("name" to "PE-1"), id)
            assertTrue(server.request, server.request.contains("X-Unformat-Send-Token: send-token_123"))
            assertFalse("never a decision's signature", server.request.contains("X-Signed-Decision"))
        }
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base).callWithSendToken("send-token_123", com.example.erp.core.Requests.STATUS, mapOf("request_id" to "req-1"), id, read = true)
            assertTrue(server.request, server.request.startsWith("GET /api/method/${com.example.erp.core.Requests.STATUS}?request_id=req-1 HTTP/1.1"))
        }
        Pretend(200, "{}").use { server ->
            assertTrue("only plain text goes into the header", runCatching { HttpTransport(server.base).callWithSendToken("a\r\nX-Evil: 1", "frappe.ping", emptyMap(), id) }.isFailure)
        }
    }

    /** S10, SD2 and SD3: a decision carries `X-Signed-Decision`, signed over the exact body that is sent; nothing else does. */
    @Test
    fun sd2_aDecisionCarriesItsSignatureOverTheExactBodySent() {
        val method = com.example.erp.core.OtherApprovals.DECIDE
        val args = linkedMapOf("request_id" to id, "name" to "PE-1", "action" to "Approve")
        var asked: Triple<String, String, String>? = null
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base) { "token-abc" }.apply { signDecision = { m, i, b -> asked = Triple(m, i, b); "eyJ1Ijoi.MEUCIQ" } }.call(method, args, id)
            assertTrue(server.request, server.request.contains("X-Signed-Decision: eyJ1Ijoi.MEUCIQ"))
            assertEquals(Triple(method, id, com.example.erp.core.SignedDecision.body(args)), asked)
            assertTrue("the body signed is the body sent", server.request.endsWith(asked!!.third))
        }
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base) { "token-abc" }.apply { signDecision = { _, _, _ -> "eyJ1Ijoi.MEUCIQ" } }.call("frappe.ping", emptyMap(), id)
            assertFalse("not a decision: no signature", server.request.contains("X-Signed-Decision"))
        }
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base) { "token-abc" }.apply { signDecision = { _, _, _ -> "eyJ1\r\nX-Evil: 1" } }.call(method, args, id)
            assertFalse("a line break never goes into a header", server.request.contains("X-Signed-Decision") || server.request.contains("X-Evil"))
        }
        Pretend(200, "{}").use { server ->
            val reply = HttpTransport(server.base) { "token-abc" }.apply { signDecision = { _, _, _ -> Decisions.NOT_SIGNED } }.call(method, args, id)
            assertEquals("the key could not sign: nothing leaves the phone", "", server.request)
            assertEquals(com.example.erp.core.SignedDecision.NOT_SIGNED_CODE, (reply as com.example.erp.core.Reply.Answer).fields["code"])
            assertEquals(com.example.erp.core.SignedDecision.NOT_SIGNED, com.example.erp.core.Saver(com.example.erp.core.Tracer()) { _, _, _ -> reply }.save(id, "a", method, args).sentence)
        }
    }

    /** OB7: while an own check-in waits on the phone, every call of the sign-in says so (`no_check_in`, API.md). */
    @Test
    fun aWaitingCheckInGoesInItsHeaderOnlyWithASignInAndOnlyAsPlainText() {
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base) { "token-abc" }.apply { pendingCheckIn = { "eyJ1Ijoi.MEUCIQ" } }.callAs("token-abc", "frappe.ping", emptyMap(), id, read = true)
            assertTrue(server.request, server.request.contains("X-Unformat-Pending-Check-In: eyJ1Ijoi.MEUCIQ"))
        }
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base).apply { pendingCheckIn = { "eyJ1Ijoi.MEUCIQ" } }.call("frappe.ping", emptyMap(), id)
            assertFalse("without a sign-in, never", server.request.contains("Pending-Check-In"))
        }
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base) { "token-abc" }.apply { pendingCheckIn = { "eyJ1\r\nX-Evil: 1" } }.call("frappe.ping", emptyMap(), id)
            assertFalse("a line break never goes into a header", server.request.contains("Pending-Check-In") || server.request.contains("X-Evil"))
        }
        Pretend(200, "{}").use { server ->
            HttpTransport(server.base) { "token-abc" }.call("frappe.ping", emptyMap(), id)
            assertFalse("nothing waits: no header", server.request.contains("Pending-Check-In"))
        }
    }

    @Test
    fun amountsComeBackWrittenOutInFullNeverAsPowersOfTen() {
        Pretend(200, """{"message": {"grand_total": 12500000.50, "qty": 0.0005, "rate": 150000.0, "count": 12500000, "done": true}}""").use { server ->
            val fields = (HttpTransport(server.base).call("frappe.ping", emptyMap(), id) as Reply.Answer).fields
            assertEquals(mapOf("grand_total" to "12500000.5", "qty" to "0.0005", "rate" to "150000", "count" to "12500000", "done" to "true"), fields)
        }
    }

    @Test
    fun anAnswerWithoutARecordOrWithoutABodyIsRead() {
        Pretend(200, "{}").use { server ->
            assertEquals(Reply.Answer(200), (HttpTransport(server.base).call("frappe.ping", emptyMap(), id) as Reply.Answer).copy(tookMs = 0))
        }
        Pretend(403, "").use { server ->
            assertEquals(Reply.Answer(403), (HttpTransport(server.base).call("frappe.ping", emptyMap(), id) as Reply.Answer).copy(tookMs = 0))
        }
    }

    @Test
    fun withoutASignInNoTokenHeaderIsSent() {
        Pretend(200, """{"message": "pong"}""").use { server ->
            val reply = HttpTransport(server.base).call("frappe.ping", emptyMap(), id) as Reply.Answer
            assertEquals(mapOf("value" to "pong"), reply.fields)
            assertFalse(server.request.contains("Authorization"))
        }
    }

    @Test
    fun aRefusalBringsTheServersOwnSentence() {
        val body = """{"exc_type": "ValidationError", "_server_messages": "[\"{\\\"message\\\": \\\"You are 180 m outside the site.\\\"}\"]"}"""
        Pretend(417, body).use { server ->
            val result = Saver(Tracer(), HttpTransport(server.base)).save(id, "Check-in", "custom_hr.api.self_check_in", mapOf("site" to "SITE-0001"))
            assertEquals(Outcome.REFUSED, result.outcome)
            assertEquals("You are 180 m outside the site.", result.sentence)
            assertEquals(Point.SERVER, result.trace.fault?.point)
        }
    }

    /** The refusal's code stands at the top of the answer; the attendance screens read it (RefusalCodes). */
    @Test
    fun aRefusalsCodeReachesTheScreens() {
        val body = """{"exc_type": "ValidationError", "code": "outside_fence", "_server_messages": "[\"{\\\"message\\\": \\\"You are 180 m outside the site.\\\"}\"]"}"""
        Pretend(417, body).use { server ->
            val codes = com.example.erp.core.RefusalCodes(HttpTransport(server.base))
            val result = Saver(Tracer(), codes).save(id, "Check-in", "custom_hr.api.self_check_in", mapOf("site" to "SITE-0001"))
            assertEquals(Outcome.REFUSED, result.outcome)
            assertEquals("outside_fence", codes.take(id))
        }
        // P183 (5 Dec): `sent_to_phone` may carry `phone_request` (for the Desk's panel): ignored, the code is read all the same.
        for (extra in listOf("", """, "phone_request": {"doctype": "Payment Entry", "name": "ACC-PAY-0001"}""")) {
            Pretend(409, """{"exc_type": "ValidationError", "code": "sent_to_phone"$extra, "_server_messages": "[\"{\\\"message\\\": \\\"Sent to your phone.\\\"}\"]"}""").use { server ->
                val codes = com.example.erp.core.RefusalCodes(HttpTransport(server.base))
                val result = Saver(Tracer(), codes).save(id, "Approve", "custom_hr.api.review", mapOf("name" to "FAE-1"))
                assertEquals(Outcome.REFUSED, result.outcome)
                assertEquals("sent_to_phone", codes.take(id))
                assertEquals(null, result.fields["phone_request"])
            }
        }
        // A decision on an entry that changed since it was opened (Inbox, A4) carries only its kind: read as "changed".
        Pretend(417, """{"exc_type": "TimestampMismatchError", "_server_messages": "[\"{\\\"message\\\": \\\"This record changed after you opened it.\\\"}\"]"}""").use { server ->
            val codes = com.example.erp.core.RefusalCodes(HttpTransport(server.base))
            Saver(Tracer(), codes).save(id, "Approve", "custom_hr.api.review", mapOf("name" to "FAE-1"))
            assertEquals("changed", codes.take(id))
        }
        // A successful answer with a field named code is not a refusal's code.
        Pretend(200, """{"message": {"name": "FAE-1"}, "code": "x"}""").use { server ->
            val reply = HttpTransport(server.base).call("custom_hr.api.self_check_in", emptyMap(), id) as com.example.erp.core.Reply.Answer
            assertEquals(null, reply.fields["code"])
        }
    }

    /** P118: `approval_decide`'s `decided` carries `now` beside its code; it reaches the rules as an object. */
    @Test
    fun aDecidedRefusalHandsOnItsNow() {
        val body = """{"exc_type": "TimestampMismatchError", "code": "decided", "now": {"state": "Approved", "version": "2026-12-02 09:30:00.000000",
            "decided_by": {"user": "md@example.com", "name": "C. Example"}, "decided_at": "2026-12-02 09:30:00.000000"},
            "_server_messages": "[\"{\\\"message\\\": \\\"Someone else decided this first.\\\"}\"]"}"""
        Pretend(417, body).use { server ->
            val reply = HttpTransport(server.base).call("notifications.api.approval_decide", mapOf("name" to "ACC-PAY-0001"), id) as com.example.erp.core.Reply.Answer
            assertEquals(417, reply.status)
            assertEquals("decided", reply.fields["code"])
            val now = ServerAttendance.nested(reply.fields["now"]) as Map<*, *>
            assertEquals("Approved", now["state"])
            assertEquals("C. Example", (now["decided_by"] as Map<*, *>)["name"])
            assertEquals("Someone else decided this first (C. Example, today, 09:30). It is now “Approved”. Nothing was decided by you.",
                com.example.erp.core.OtherApprovals.decidedLine(now, java.time.LocalDateTime.of(2026, 12, 2, 10, 0)))
        }
        // A success carries no `now` from the top of its answer.
        Pretend(200, """{"message": {"code": "done"}, "now": {"state": "x"}}""").use { server ->
            val reply = HttpTransport(server.base).call("notifications.api.approval_decide", emptyMap(), id) as com.example.erp.core.Reply.Answer
            assertEquals(null, reply.fields["now"])
        }
    }

    /** S7 (TM-W1, X32): a refusal of the phone hands on `marks_final` beside its code; a success never does. */
    @Test
    fun aFinalRefusalHandsOnMarksFinal() {
        Pretend(403, """{"exc_type": "PermissionError", "code": "phone_not_attested", "marks_final": true}""").use { server ->
            val reply = HttpTransport(server.base).call("custom_hr.face_api.face_sync", emptyMap(), id) as com.example.erp.core.Reply.Answer
            assertEquals("phone_not_attested", reply.fields["code"])
            assertEquals("true", reply.fields["marks_final"])
        }
        Pretend(200, """{"message": {"code": "done"}, "marks_final": true}""").use { server ->
            assertEquals(null, (HttpTransport(server.base).call("custom_hr.face_api.face_sync", emptyMap(), id) as com.example.erp.core.Reply.Answer).fields["marks_final"])
        }
    }

    /** P311: `reason` beside a refusal's code reaches the app (`clock_ahead` beside `signature_expired`). */
    @Test
    fun aRefusalHandsOnItsReason() {
        Pretend(417, """{"exc_type": "ValidationError", "code": "signature_expired", "reason": "clock_ahead"}""").use { server ->
            val reply = HttpTransport(server.base).call("custom_hr.api.verify", emptyMap(), id) as com.example.erp.core.Reply.Answer
            assertEquals("signature_expired", reply.fields["code"])
            assertEquals("clock_ahead", reply.fields["reason"])
        }
    }

    @Test
    fun signedOutAndNotAllowedAreToldApart() {
        Pretend(401, """{"message": "Not signed in"}""").use { server ->
            val result = Saver(Tracer(), HttpTransport(server.base)).save(id, "Check-in", "custom_hr.api.self_check_in", emptyMap())
            assertEquals(Outcome.NOT_SIGNED_IN, result.outcome)
            assertEquals(Point.GATEWAY, result.trace.fault?.point)
        }
        Pretend(403, """{"exc_type": "PermissionError", "_server_messages": "[\"{\\\"message\\\": \\\"You cannot record attendance at this site.\\\"}\"]"}""").use { server ->
            val result = Saver(Tracer(), HttpTransport(server.base)).save(id, "Check-in", "custom_hr.api.self_check_in", emptyMap())
            assertEquals(Outcome.NOT_ALLOWED, result.outcome)
            assertEquals("You cannot record attendance at this site.", result.sentence)
            assertEquals(Point.SERVER, result.trace.fault?.point)
        }
    }

    @Test
    fun aRedirectIsNeverFollowedAndMeansSignedOut() {
        // The redirect points at a second server that would answer "saved". It must never be asked, and so never
        // sees the sign-in token.
        Pretend(200, """{"message": {"name": "FAE-1"}}""").use { other ->
            Pretend(307, "", "Location: ${other.base}/api/method/custom_hr.api.self_check_in\r\n").use { server ->
                val result = Saver(Tracer(), HttpTransport(server.base) { "token-abc" }).save(id, "Check-in", "custom_hr.api.self_check_in", emptyMap())
                assertEquals(Outcome.NOT_SIGNED_IN, result.outcome)
            }
            assertEquals("the other server was not called", "", other.request)
        }
    }

    @Test
    fun aPageInsteadOfAnAnswerIsNeverSaved() {
        Pretend(200, "<html><body>Sign in to this network</body></html>").use { server ->
            val result = Saver(Tracer(), HttpTransport(server.base)).save(id, "Check-in", "custom_hr.api.self_check_in", emptyMap())
            assertEquals(Outcome.SERVER_FAILED, result.outcome)
        }
        Pretend(500, "<html>Internal Server Error</html>").use { server ->
            val reply = HttpTransport(server.base).call("frappe.ping", emptyMap(), id) as Reply.Answer
            assertEquals(500, reply.status)
            assertNull(reply.message)
        }
    }

    @Test
    fun nothingListeningIsNoConnection() {
        val port = ServerSocket(0).use { it.localPort }
        val base = URI("http", null, "127.0.0.1", port, null, null, null).toString()
        val result = Saver(Tracer(), HttpTransport(base)).save(id, "Check-in", "custom_hr.api.self_check_in", emptyMap())
        assertEquals(Outcome.NO_CONNECTION, result.outcome)
        assertEquals(Point.NETWORK, result.trace.fault?.point)
        // Nothing left the phone: that may be said.
        assertEquals("No connection. Nothing was sent. Try again when you have signal.", result.sentence)
    }

    /** The request went out whole and the answer was lost (review, 1 Dec): "nothing was sent" would be untrue. */
    @Test
    fun anAnswerLostAfterTheRequestWentOutSaysItMayHaveBeenDone() {
        val socket = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))
        val worker = thread {
            runCatching {
                socket.accept().use { client ->
                    val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                    var length = 0
                    while (true) {
                        val line = input.readLine() ?: break
                        if (line.isEmpty()) break
                        if (line.startsWith("Content-Length:", ignoreCase = true)) length = line.substringAfter(":").trim().toInt()
                    }
                    repeat(length) { input.read() }
                    // The whole request arrived; the connection drops before any answer.
                }
            }
        }
        val base = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
        val reply = HttpTransport(base).call("custom_hr.api.review", mapOf("name" to "FAE-1"), id)
        worker.join(3000)
        socket.close()
        assertTrue(reply is Reply.NoConnection && reply.sent)
        val result = Saver(Tracer(), { _, _, _ -> reply }).save(id, "Approve", "custom_hr.api.review", mapOf("name" to "FAE-1"))
        assertEquals(Outcome.NO_CONNECTION, result.outcome)
        assertEquals(com.example.erp.core.NO_ANSWER, result.sentence)
    }

    @Test
    fun onlyAnEncryptedPlainHostIsAcceptedAsTheServer() {
        HttpTransport(address("https", "erp.example.com"))
        HttpTransport(address("https", "erp.example.com:8443/"))
        for (bad in listOf(
            address("http", "erp.example.com"), // not encrypted
            address("http", "localhost"), // only the loopback number itself, never a name that can be pointed elsewhere
            address("https", "erp.example.com/app"), // a path
            address("https", "user:secret@erp.example.com"), // a password in the address
            address("https", "erp.example.com?next=x"),
            address("ftp", "erp.example.com"),
            "erp.example.com",
            "",
        )) {
            assertThrows(bad, IllegalArgumentException::class.java) { HttpTransport(bad) }
        }
    }

    @Test
    fun aMethodNameCannotLeaveTheServersFunctionPath() {
        val transport = HttpTransport(address("https", "erp.example.com"))
        for (bad in listOf("../../login", "a/b", "ping?x=1", "ping#x", "", "a..b", " ping")) {
            assertThrows(bad, IllegalArgumentException::class.java) { transport.call(bad, emptyMap(), id) }
        }
        assertThrows(IllegalArgumentException::class.java) { transport.call("frappe.ping", emptyMap(), "short") }
    }

    /** The trap of org.json: a null is JSONObject.NULL and a list a JSONArray; both must arrive as plain values. */
    @Test
    fun bootstrapSettingsFromJsonReachTheRulesAsPlainValues() {
        val json = org.json.JSONObject(
            """{"chat_one_to_one": 1, "remind_hours": 4, "lock_misses": null, "modules": ["inbox", "chat"],
               "mail_company_domains": ["Example.com"], "chat_archive_hours": 24.0, "lock_away_minutes": 60}""",
        )
        val map = settingsMap(json)
        assertEquals(null, map["lock_misses"])
        assertEquals(listOf("inbox", "chat"), map["modules"])
        val parsed = com.example.erp.core.AppSettings.parse(map)
        val settings = parsed.settings
        assertEquals(true, settings.chatOneToOne)
        assertEquals(4, settings.remindHours)
        assertEquals("an empty field is the default, not a problem", 5, settings.lockMisses)
        assertEquals(listOf("inbox", "chat"), settings.modules)
        assertEquals(listOf("example.com"), settings.mailCompanyDomains)
        assertEquals(24, settings.chatArchiveHours)
        assertEquals(30, settings.lockAwayMinutes)
        assertEquals(1, parsed.problems.size)
        // Without the conversion the same JSON would be read wrongly: the list as the wrong type.
        val raw = json.keys().asSequence().associateWith { json.opt(it) }
        assertEquals(com.example.erp.core.AppSettings.MODULES.default, com.example.erp.core.AppSettings.parse(raw).settings.modules)
    }

    /** A reading call goes as GET: its arguments in the address, the token in the header, no body. */
    @Test
    fun aReadingCallIsAGetWithItsArgumentsInTheAddress() {
        Pretend(200, """{"message": {"total": 1}}""").use { server ->
            val reply = HttpTransport(server.base).callAs("token-1", "custom_hr.api.team", mapOf("site" to "Site A", "shift" to "Day & Night", "search" to null), id, read = true)
            assertEquals(200, (reply as Reply.Answer).status)
            val first = server.request.lineSequence().first()
            assertEquals("GET /api/method/custom_hr.api.team?site=Site+A&shift=Day+%26+Night HTTP/1.1", first)
            assertTrue(server.request.contains("Authorization: Bearer token-1"))
            assertFalse("the token is never in the address", first.contains("token-1"))
            assertFalse("a GET has no body", server.request.contains("Content-Length:"))
            assertTrue("a read names the app's version too", server.request.contains("X-App-Version: ${BuildConfig.VERSION_NAME}"))
        }
    }

    /** P158: `X-App-Version` on every call of the app's own client: a save, a read and the sign-in's own calls. */
    @Test
    fun everyCallNamesTheAppVersionAndOnlyAValidOne() {
        Pretend(200, """{"access_token": "a"}""").use { server ->
            HttpTransport(server.base, "1.4.0+ab12-x_y").form("frappe.integrations.oauth2.get_token", "grant_type=refresh_token", id)
            assertTrue(server.request, server.request.contains("X-App-Version: 1.4.0+ab12-x_y"))
        }
        // API.md: at most 40 of A-Z a-z 0-9 . _ + -. Anything else is a fault of the build, refused at once.
        for (bad in listOf("", "1.0 beta", "1.0/2", "x".repeat(41), "1.0\r\nX-Other: y")) {
            assertThrows(bad, IllegalArgumentException::class.java) { HttpTransport(address("https", "erp.example.com"), bad) }
        }
        HttpTransport(address("https", "erp.example.com"), "x".repeat(40))
    }

    /** Each reading call answered by its own pretend server, through the real connection (GET), as the server answers. */
    private fun served(bodies: Map<String, String>, asked: MutableList<String> = mutableListOf()) = com.example.erp.core.Transport { method, args, trackingId ->
        asked += method.substringAfterLast('.') + args.entries.filter { it.value != null }.joinToString("") { " ${it.key}=${it.value}" }
        val body = bodies[method.substringAfterLast('.')] ?: return@Transport Reply.NoConnection("not served")
        Pretend(200, body).use { HttpTransport(it.base).callAs(null, method, args, trackingId, read = true) }
    }

    private val shifts = """[{"name": "Day Shift", "label": "Day", "start": "08:00", "end": "18:00", "attendance_date": "2026-11-30"}]"""
    private val boot = """{"message": {"user": "a@example.com", "full_name": "Person A", "manager": false, "employee": "EMP-1", "server_now": "2026-11-30 09:00:30.123456",
        "check_in_sites": [{"name": "SITE-A", "label": "Site A", "project": "P-1", "latitude": 17.385, "longitude": 78.4867, "radius_m": 150, "maximum_accuracy_m": 50,
            "shift_now": "Day Shift", "self_photo_required": true, "shifts": $shifts}],
        "sites": [{"name": "SITE-A", "label": "Site A", "supervisor": true, "approver": false, "verifier": false, "shift_now": "Day Shift", "face_on": false,
            "shifts": $shifts, "supervisors": [], "assets": [{"name": "AST-1", "label": "Excavator 1"}]}]}}"""

    /** Real answers, as the server sends them, reach the screens' facts through the readers of core (data path). */
    @Test
    fun theServersAnswersBecomeTheAttendanceFacts() {
        val days = """{"message": [{"name": "FAE-1", "site": "SITE-A", "shift": "Day Shift", "attendance_date": "2026-11-29", "state": "Approved",
            "check_in_time": "2026-11-29 08:52:00", "check_out_time": null, "checkout_method": null, "captured_offline": 0, "location_missing": 0, "revision": 2, "review_remarks": null}]}"""
        val team = """{"message": {"workers": [{"employee": "EMP-W1", "machine_required": 1, "employee_name": "Worker A", "designation": "Operator", "supervisor": "a@example.com",
            "entry": null, "state": "Not recorded", "revision": null, "locked": false, "assignment_source": "Supervisor", "can_capture": true, "can_edit": false, "can_transfer": true}],
            "total": 1, "truncated": false, "attendance_date": "2026-11-30", "missing": 1}}"""
        val asked = mutableListOf<String>()
        val phoneNow = java.time.LocalDateTime.of(2026, 11, 30, 9, 0, 0)
        val server = ServerAttendance(served(mapOf("bootstrap" to boot, "my_attendance" to days, "team" to team, "my_records" to """{"message": []}"""), asked), com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("no saving here") }, Tracer(), now = { phoneNow })

        val own = server.own()
        assertTrue(own.online)
        assertEquals("EMP-1", own.employee)
        val site = own.sites!!.single()
        assertEquals("Site A", site.label)
        assertEquals(17.385, site.fence.latitude!!, 0.0)
        assertEquals(150.0, site.fence.radiusM!!, 0.0)
        assertEquals("Day Shift", site.shiftNow)
        assertEquals("FAE-1", own.days!!.single().name)
        assertEquals(30L, own.clockOffsetS)

        val mine = server.team()
        assertTrue(mine.online)
        assertEquals("Excavator 1", mine.sites!!.single().assets.single().label)
        val sheet = mine.teams["SITE-A"]!!
        assertEquals("Worker A", sheet.workers.single().employeeName)
        assertTrue(sheet.workers.single().canCapture)
        assertEquals(1, sheet.missing)
        assertEquals(emptyList<Any>(), mine.records)
        assertEquals(listOf("bootstrap", "my_attendance", "bootstrap", "team site=SITE-A shift=Day Shift", "my_records"), asked)
    }

    /** No answer is never "no entries" or "nobody on the team": the facts say so, and the screen says there is no connection. */
    @Test
    fun noAnswerIsNeverAnEmptyList() {
        val asked = mutableListOf<String>()
        val nothing = ServerAttendance(served(emptyMap(), asked), com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("x") }, Tracer())
        val own = nothing.own()
        assertFalse(own.online)
        assertNull(own.sites)
        assertNull(own.days)
        assertEquals("nothing more is asked without a start answer", listOf("bootstrap"), asked)
        // The start answer came, the days did not: the days are unknown, not none.
        val half = ServerAttendance(served(mapOf("bootstrap" to boot)), com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("x") }, Tracer())
        assertNull(half.own().days)
        assertNull(half.team().teams["SITE-A"])
        // A remark that starts like a list stays text; only the known lists are read as lists.
        val entry = ServerAttendance(served(mapOf("entry" to """{"message": {"name": "FAE-1", "remarks": "[Late] traffic", "employee_name": "{Worker} A"}}""")), com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("x") }, Tracer())
        val fields = entry.read(ServerAttendance.ENTRY, mapOf("name" to "FAE-1"))!!
        assertEquals("[Late] traffic", fields["remarks"])
        assertEquals("{Worker} A", fields["employee_name"])
        // A damaged list is unreadable, not empty.
        assertNull(ServerAttendance.nested("[{\"name\": ").let { it as? List<*> })
    }

    /** P157: `request_status` through the real connection, as GET, read as the server answers it (fields as text). */
    @Test
    fun requestStatusIsAGetOfTheKeyAndItsAnswerIsRead() {
        Pretend(200, """{"message": {"request_id": "$id:pick", "received": true, "state": "done", "keep_days": 120, "found": [{"what": "call", "method": "face_identify"}]}}""").use { pretend ->
            val reader = com.example.erp.core.Transport { method, args, tracking -> HttpTransport(pretend.base).callAs("token-1", method, args, tracking, read = true) }
            val server = ServerAttendance(reader, com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("x") }, Tracer())
            assertEquals(com.example.erp.core.RequestStatus(true, com.example.erp.core.RequestProgress.DONE, 120), server.requestStatus(com.example.erp.core.Requests.pickKey(id)))
            val first = pretend.request.lineSequence().first()
            assertEquals("GET /api/method/erpnext_drive_integrations.custom_hr.api.request_status?request_id=${id}%3Apick HTTP/1.1", first)
        }
    }

    /** P158 6(b): `face_capture_states` is a POST of the IDs as one JSON list; its `captures[]` arrive as JSON text. */
    @Test
    fun captureStatesIsAPostOfTheIdsAndEachStateIsRead() {
        val other = "capture-0123456789ab"
        val body = """{"message": {"captures": [{"capture_id": "$id", "name": "FAE-1", "result": "accepted", "state": "Checking", "entry": "FAE-1", "employee": "EMP-1", "reason": null},
            {"capture_id": "$other", "state": "unknown"}]}}"""
        Pretend(200, body).use { pretend ->
            val server = ServerAttendance(com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("x") }, HttpTransport(pretend.base) { "token-1" }, Tracer())
            assertEquals(mapOf(id to "Checking", other to "unknown"), server.captureStates(listOf(id, other)))
            assertTrue(pretend.request, pretend.request.startsWith("POST /api/method/erpnext_drive_integrations.custom_hr.face_api.face_capture_states HTTP/1.1"))
            assertTrue(pretend.request, pretend.request.endsWith("""{"capture_ids":"[\"$id\",\"$other\"]"}"""))
        }
        // Nothing valid to ask: nothing is sent.
        val nothing = ServerAttendance(com.example.erp.core.Transport { _, _, _ -> error("not called") }, com.example.erp.core.Transport { _, _, _ -> error("not called") }, Tracer())
        assertNull(nothing.captureStates(emptyList()))
        assertNull(nothing.captureStates(List(101) { "capture-0123456789-$it" }))
    }

    /** A save goes through the one Saver and hands on the refusal's code. */
    @Test
    fun aSaveHandsOnTheRefusalsCode() {
        val body = """{"exc_type": "ValidationError", "code": "outside_fence", "_server_messages": "[\"{\\\"message\\\": \\\"You are 180 m outside the site.\\\"}\"]"}"""
        Pretend(417, body).use { pretend ->
            val tracer = Tracer()
            val server = ServerAttendance(com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("x") }, HttpTransport(pretend.base), tracer)
            val (result, code) = server.save(id, "Check-in", "custom_hr.api.self_check_in", mapOf("payload" to "{}"))
            assertEquals(Outcome.REFUSED, result.outcome)
            assertEquals("outside_fence", code)
            assertEquals(1, tracer.all().size)
        }
    }

    @Test
    fun aCertificateRefusalIsNotSafeAndABrokenNetworkIsNoSignal() {
        // Android's "trust anchor not found": a handshake failure caused by the certificate path.
        val path = java.security.cert.CertPathValidatorException("Trust anchor for certification path not found.")
        assertTrue(unsafe(javax.net.ssl.SSLHandshakeException("handshake").apply { initCause(java.security.cert.CertificateException(path)) }))
        assertTrue(unsafe(javax.net.ssl.SSLHandshakeException("handshake").apply { initCause(path) }))
        assertTrue(unsafe(javax.net.ssl.SSLPeerUnverifiedException("Hostname not verified")))
        assertTrue(unsafe(RuntimeException(java.security.cert.CertificateException("expired"))))
        // A handshake cut by the network, a timeout, no route: no signal, as before.
        assertFalse(unsafe(javax.net.ssl.SSLHandshakeException("Connection closed by peer").apply { initCause(java.io.EOFException()) }))
        assertFalse(unsafe(javax.net.ssl.SSLHandshakeException("Read error")))
        assertFalse(unsafe(java.net.SocketTimeoutException()))
        assertFalse(unsafe(java.net.UnknownHostException()))
    }

    @Test
    fun onlyACertificateRefusedForItsDatesSaysThePhoneClockIsWrong() {
        val expired = java.security.cert.CertificateExpiredException("NotAfter")
        assertTrue(clockWrong(javax.net.ssl.SSLHandshakeException("handshake").apply { initCause(expired) }))
        assertTrue(clockWrong(java.security.cert.CertificateNotYetValidException("NotBefore")))
        for (reason in listOf(java.security.cert.CertPathValidatorException.BasicReason.EXPIRED, java.security.cert.CertPathValidatorException.BasicReason.NOT_YET_VALID)) {
            assertTrue(clockWrong(javax.net.ssl.SSLHandshakeException("handshake").apply { initCause(java.security.cert.CertPathValidatorException("dates", null, null, -1, reason)) }))
        }
        assertFalse(clockWrong(javax.net.ssl.SSLHandshakeException("handshake").apply { initCause(java.security.cert.CertPathValidatorException("Trust anchor for certification path not found.")) }))
        assertFalse(clockWrong(java.security.cert.CertPathValidatorException("revoked", null, null, -1, java.security.cert.CertPathValidatorException.BasicReason.REVOKED)))
        assertFalse(clockWrong(javax.net.ssl.SSLPeerUnverifiedException("Hostname not verified")))
        assertEquals(com.example.erp.core.CLOCK_WRONG, Reply.Unsafe("x", clock = true).sentence)
        assertEquals(com.example.erp.core.CLOCK_WRONG, Fetched.Unsafe(clock = true).sentence)
        assertEquals(com.example.erp.core.UNSAFE, Fetched.Unsafe().sentence)
    }

    /** A TLS server on this computer whose certificate (made for this test only) nobody trusts: every handshake fails. */
    private class Untrusted : AutoCloseable {
        private val dir = java.nio.file.Files.createTempDirectory("tls").toFile()
        private val pass = java.util.UUID.randomUUID().toString()
        private lateinit var socket: javax.net.ssl.SSLServerSocket

        init {
            try {
                start()
            } catch (e: Throwable) {
                dir.deleteRecursively() // also when keytool fails: no key left behind
                throw e
            }
        }

        private fun start() {
            val store = java.io.File(dir, "k.p12")
            val keytool = java.io.File(System.getProperty("java.home"), "bin/keytool").path
            val made = ProcessBuilder(
                keytool, "-genkeypair", "-alias", "t", "-keyalg", "EC", "-groupname", "secp256r1", "-dname", "CN=127.0.0.1",
                "-ext", "SAN=ip:127.0.0.1", "-validity", "2", "-storetype", "PKCS12", "-keystore", store.path, "-storepass", pass, "-keypass", pass,
            ).redirectErrorStream(true).start()
            made.inputStream.readBytes()
            check(made.waitFor() == 0) { "keytool failed" }
            val keys = java.security.KeyStore.getInstance("PKCS12").apply { store.inputStream().use { load(it, pass.toCharArray()) } }
            val factory = javax.net.ssl.KeyManagerFactory.getInstance(javax.net.ssl.KeyManagerFactory.getDefaultAlgorithm()).apply { init(keys, pass.toCharArray()) }
            val context = javax.net.ssl.SSLContext.getInstance("TLS").apply { init(factory.keyManagers, null, null) }
            socket = context.serverSocketFactory.createServerSocket(0, 4, InetAddress.getByName("127.0.0.1")) as javax.net.ssl.SSLServerSocket
            thread(isDaemon = true) {
                while (!socket.isClosed) runCatching { socket.accept().use { (it as javax.net.ssl.SSLSocket).startHandshake() } }
            }
        }

        val base: String get() = URI("https", null, "127.0.0.1", socket.localPort, null, null, null).toString()

        override fun close() {
            socket.close()
            dir.deleteRecursively()
        }
    }

    @Test
    fun aServerWithACertificateNobodyTrustsIsNotSafeForSavesAndDownloads() {
        Untrusted().use { server ->
            val transport = HttpTransport(server.base)
            val reply = transport.call("custom_hr.api.self_check_in", mapOf("site" to "SITE-0001"), id)
            assertTrue("$reply", reply is Reply.Unsafe)
            assertFalse((reply as Reply.Unsafe).clock)
            val part = java.io.File.createTempFile("part", ".bin")
            try {
                assertEquals(Fetched.Unsafe(clock = false), transport.fetch(null, "custom_hr.api.face_file", mapOf("name" to "a"), part, 10, id))
                assertEquals(0L, part.length())
            } finally {
                part.delete()
            }
        }
    }

    /** b61: a mail request goes only to the mail host, with the mail pair in its header and JMAP's explicit nulls. */
    @Test
    fun aMailRequestGoesToTheMailHostOnly() {
        Pretend(200, """{"methodResponses": [], "sessionState": "s1"}""").use { server ->
            val reply = HttpTransport(server.base).mail(server.base + "/jmap/", mapOf("using" to listOf("a"), "ids" to null), "mail-access")
            assertEquals(MailReply.Answer(200, mapOf("methodResponses" to emptyList<Any>(), "sessionState" to "s1")), reply)
            val sent = server.request
            assertTrue(sent, sent.startsWith("POST /jmap/ HTTP/1.1"))
            assertTrue(sent, sent.contains("Authorization: Bearer mail-access"))
            assertFalse("no app headers to the mail host", sent.contains("X-App-Version") || sent.contains("X-Request-ID"))
            assertTrue(sent, sent.endsWith("""{"using":["a"],"ids":null}"""))
        }
        Pretend(200, "<html>hotspot</html>").use { server ->
            assertEquals(MailReply.Answer(200, null), HttpTransport(server.base).mail(server.base + "/.well-known/jmap", null, "t"))
            assertTrue(server.request.startsWith("GET /.well-known/jmap HTTP/1.1"))
        }
        Pretend(200, "{}").use { server ->
            val other = address("http", "localhost:1/jmap")
            assertEquals(MailReply.NoConnection, HttpTransport(server.base).mail(other, null, "t"))
            assertEquals(MailReply.NoConnection, HttpTransport(server.base).mail(server.base.replace("//", "//x@") + "/jmap", null, "t"))
        }
    }

    /** b74 review 2: a mail attachment, streamed to its file from the mail host only, never more than the mail said. */
    @Test
    fun aMailAttachmentIsStreamedFromTheMailHostOnly() {
        fun part() = java.io.File.createTempFile("b74-mail", ".part").apply { delete() }
        Pretend(200, "%PDF-12345").use { server ->
            val file = part()
            assertEquals(Fetched.Whole, HttpTransport(server.base).mailFile(server.base + "/jmap/download/a/b/plan.pdf", "mail-access", file, 10))
            assertEquals("%PDF-12345", file.readText())
            val sent = server.request
            assertTrue(sent, sent.startsWith("GET /jmap/download/a/b/plan.pdf HTTP/1.1"))
            assertTrue(sent, sent.contains("Authorization: Bearer mail-access"))
            assertFalse("no app headers to the mail host", sent.contains("X-App-Version") || sent.contains("X-Request-ID"))
            file.delete()
        }
        // More bytes than the mail said: not this file, and nothing past the size is written.
        Pretend(200, "0123456789ABCDEF").use { server ->
            val file = part()
            assertEquals(Fetched.Damaged, HttpTransport(server.base).mailFile(server.base + "/f", "t", file, 5))
            assertTrue(file.length() <= 5)
            file.delete()
        }
        // Fewer: cut short.
        Pretend(200, "abc").use { server ->
            val file = part()
            assertEquals(Fetched.Lost("cut short"), HttpTransport(server.base).mailFile(server.base + "/f", "t", file, 5))
            file.delete()
        }
        // A redirect is never followed.
        Pretend(302, "", "Location: ${address("http", "localhost:1/elsewhere")}\r\n").use { server ->
            val file = part()
            assertEquals(Fetched.Refused(302, null), HttpTransport(server.base).mailFile(server.base + "/f", "t", file, 5))
            assertFalse(file.exists() && file.length() > 0)
        }
        // Another host, or a name before "@": nothing is sent.
        Pretend(200, "x").use { server ->
            val file = part()
            assertEquals(Fetched.Lost("another host"), HttpTransport(server.base).mailFile(address("http", "localhost:1/f"), "t", file, 1))
            assertEquals(Fetched.Lost("another host"), HttpTransport(server.base).mailFile(server.base.replace("//", "//x@") + "/f", "t", file, 1))
            assertEquals("", server.request)
            assertFalse(file.exists())
        }
    }

    /** b61 review (J28): an answer past the mail limit is TooBig ("open it on the web"), never half read. */
    @Test
    fun aMailAnswerPastTheLimitIsTooBig() {
        Pretend(200, "{\"v\": \"" + "x".repeat(2 * 1_048_576) /* the mail limit */ + "\"}").use { server ->
            assertEquals(MailReply.TooBig, HttpTransport(server.base).mail(server.base + "/jmap/", null, "t"))
        }
    }

    /** b61: a mail read is bounded in time, whatever the other end does. */
    @Test
    fun aMailReadThatDoesNotEndInTimeIsLate() {
        ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { socket ->
            val silent = thread { runCatching { socket.accept().use { Thread.sleep(5_000) } } }
            val base = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
            val started = System.nanoTime()
            assertEquals(MailReply.Late, HttpTransport(base, limit = short(300)).mail("$base/jmap", null, "t"))
            assertTrue((System.nanoTime() - started) / 1_000_000 < 4_000)
            silent.interrupt()
        }
    }

    /** b61: the mail sign-in's forms go to the sign-in service only, read as plain fields. */
    @Test
    fun aMailSignInFormGoesToTheSignInService() {
        Pretend(200, """{"access_token": "a", "token_type": "Bearer", "expires_in": 300}""").use { sso ->
            val reply = HttpTransport(address("https", "mail.example.com"), signIn = sso.base).signInForm("/application/o/token/", "grant_type=refresh_token&refresh_token=r")
            assertEquals("a", (reply as Reply.Answer).fields["access_token"])
            assertTrue(sso.request, sso.request.startsWith("POST /application/o/token/ HTTP/1.1"))
            assertTrue(sso.request.endsWith("grant_type=refresh_token&refresh_token=r"))
            assertFalse(sso.request.contains("Authorization"))
        }
        assertTrue(HttpTransport(address("https", "mail.example.com")).signInForm("/application/o/token/", "x") is Reply.NoConnection)
    }

    /**
     * b59: a server that takes the connection and never finishes an answer. [trickle]: it sends the start of an answer
     * and then one byte every 100 ms, so no single read ever waits 30 s. [read]: it reads what is sent (else it reads
     * nothing, so a large body's write blocks).
     */
    private class Hang(private val trickle: Boolean = false, private val read: Boolean = true, private val head: String = "") : AutoCloseable {
        private val socket = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
        private val clients = java.util.concurrent.CopyOnWriteArrayList<java.net.Socket>()

        /** P333: trickled answers that stopped because the phone ended the connection, and the connections taken. */
        val ended = java.util.concurrent.atomic.AtomicInteger()
        val taken: Int get() = clients.size

        private val got = StringBuffer()

        /** When the beginning of a request's body came (`System.nanoTime`), or null. */
        @Volatile var heardAt: Long? = null
            private set

        init {
            thread(isDaemon = true) {
                while (!socket.isClosed) {
                    val client = runCatching { socket.accept() }.getOrNull() ?: break
                    clients += client
                    thread(isDaemon = true) {
                        runCatching {
                            if (read) thread(isDaemon = true) { runCatching { val input = client.getInputStream(); val buffer = ByteArray(8192); while (true) { val n = input.read(buffer); if (n < 0) break; got.append(String(buffer, 0, n)); if (heardAt == null && got.toString().substringAfter("\r\n\r\n", "").isNotEmpty()) heardAt = System.nanoTime() } } }
                            if (trickle) {
                                val out = client.getOutputStream()
                                out.write("HTTP/1.1 200 Answer\r\nContent-Length: 1000000\r\n$head\r\n{".toByteArray())
                                try {
                                    while (!client.isClosed) { out.write(' '.code); out.flush(); Thread.sleep(100) }
                                } finally {
                                    ended.incrementAndGet()
                                }
                            }
                        }
                    }
                }
            }
        }

        val base: String get() = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()

        override fun close() {
            socket.close()
            clients.forEach { runCatching { it.close() } }
        }
    }

    /** P333: the ordinary calls' threads, as [HttpTransport.CALLS]. */
    private val poolSize = 4

    /** Every call's total limit [ms] instead of the real ones (none stays none: the face download's pages). */
    private fun short(ms: Long) = { method: String, save: Boolean -> com.example.erp.core.CallLimits.totalMs(method, save)?.let { ms } }

    /**
     * The limit of a test in which something must have gone out, or come back, before the limit passes. A busy machine
     * once needed more than 400 ms for that; the call then rightly says that it was not sent whole, and the test failed.
     */
    private val roomy = 3_000L

    private fun timed(block: () -> Reply): Pair<Reply, Long> {
        val started = System.nanoTime()
        val reply = block()
        return reply to (System.nanoTime() - started) / 1_000_000
    }

    /** b59, L1: a read from a server that trickles bytes (each read gets some, so no read ever times out) ends at its limit. */
    @Test
    fun aTricklingReadEndsAtItsTotalLimitAsNoAnswer() {
        Hang(trickle = true).use { server ->
            val (reply, took) = timed { HttpTransport(server.base, limit = short(400)).callAs("t", "frappe.ping", emptyMap(), id, read = true) }
            assertTrue("$reply", reply is Reply.NoConnection)
            assertFalse("a read sends no body", (reply as Reply.NoConnection).sent)
            assertTrue("ended at the limit, not after 30 s: $took ms", took in 350..5_000)
        }
    }

    /**
     * P333 (older fault): a trickling answer's connection is really ended soon after the limit. Before, only a disconnect
     * from another thread ended it, and that could wait behind the call's own reads for as long as the server trickled.
     */
    @Test
    fun aTricklingCallsConnectionIsEndedSoonAfterItsLimit() = ownPool { calls ->
        Hang(trickle = true).use { server ->
            HttpTransport(server.base, limit = short(roomy), calls = calls).callAs("t", "frappe.ping", emptyMap(), id, read = true)
            val until = System.nanoTime() + 3_000_000_000L
            while (server.ended.get() < 1 && System.nanoTime() < until) Thread.sleep(20)
            assertEquals(1, server.ended.get())
        }
    }

    /**
     * P333: the ordinary calls' pool has 4 threads. With 4 calls stuck on trickling answers, a 5th call still gets its
     * turn once their limits pass, because their disconnects run outside that pool; and all 4 stuck connections are ended.
     */
    @Test
    fun fourStuckCallsAreEndedAndAFifthStillFinishes() = ownPool { calls ->
        Hang(trickle = true).use { server ->
            val stuck = poolFull(server, 2_000, calls)
            val (reply, _) = nextCall(10_000, calls)
            assertTrue("$reply", reply is Reply.Answer)
            stuck.forEach { it.join(5_000) }
            val until = System.nanoTime() + 10_000_000_000L
            while (server.ended.get() < poolSize && System.nanoTime() < until) Thread.sleep(50)
            assertEquals(poolSize, server.ended.get())
        }
    }

    /**
     * P333 review: a pool of [poolSize] threads of the test's own, as [HttpTransport.CALLS], so these timing tests never
     * share the app's pool with other tests' calls.
     */
    private fun ownPool(block: (java.util.concurrent.ExecutorService) -> Unit) {
        val pool = java.util.concurrent.Executors.newFixedThreadPool(poolSize) { Thread(it).apply { isDaemon = true } }
        try {
            block(pool)
        } finally {
            pool.shutdownNow()
        }
    }

    /**
     * [poolSize] calls to [server] on their way at once in [calls] (it is full), each with the total limit [ms], each on
     * a thread of its own; [save]: a POST (a photo save's way), else a read.
     */
    private fun poolFull(server: Hang, ms: Long, calls: java.util.concurrent.ExecutorService, save: Boolean = false): List<Thread> {
        val stuck = (1..poolSize).map { thread { HttpTransport(server.base, limit = short(ms), calls = calls).callAs("t", "frappe.ping", emptyMap(), id, read = !save) } }
        val until = System.nanoTime() + 1_500_000_000L
        while (server.taken < poolSize && System.nanoTime() < until) Thread.sleep(20)
        assertEquals("all $poolSize calls on their way at once", poolSize, server.taken)
        return stuck
    }

    /** A call to a server that answers at once, with the total limit [ms]: the reply and how long it took. */
    private fun nextCall(ms: Long, calls: java.util.concurrent.ExecutorService): Pair<Reply, Long> = Pretend(200, "{\"message\": \"pong\"}").use { ok ->
        timed { HttpTransport(ok.base, limit = short(ms), calls = calls).callAs("t", "frappe.ping", emptyMap(), id, read = true) }
    }

    /**
     * P333: waiting for a turn does not eat a call's own limit. Four calls stay stuck for 5 s, of which at least 3.5 s
     * are left when a 5th begins to wait; its own limit is only 2.5 s, and it still goes out and is answered once a
     * thread frees, within its turn's allowance plus its own limit.
     */
    @Test
    fun aCallsLimitStartsWhenItsTurnComes() = ownPool { calls ->
        Hang(trickle = true).use { server ->
            val stuck = poolFull(server, 5_000, calls)
            val (reply, took) = nextCall(2_500, calls)
            assertTrue("$reply", reply is Reply.Answer)
            assertTrue("$took ms", took in 3_000..(com.example.erp.core.CallLimits.SAVE_MS + 2_500))
            stuck.forEach { it.join(5_000) }
        }
    }

    /**
     * P333: the disconnects need threads of their own (ENDS). Four calls to a server that never sends a byte would hold all
     * 4 call threads until each read's own 30 s timeout if their disconnects waited in the same queue; a 5th call with a
     * 2 s limit must finish long before that.
     */
    @Test
    fun silentCallsAreEndedAtTheirLimitSoTheNextCallIsNotHeldBack() = ownPool { calls ->
        Hang().use { server ->
            val stuck = poolFull(server, 1_000, calls)
            val (reply, took) = nextCall(2_000, calls)
            assertTrue("$reply", reply is Reply.Answer)
            assertTrue("$took ms, not the 30 s read timeout", took < 10_000)
            stuck.forEach { it.join(5_000) }
        }
    }

    /**
     * P333 review: with four saves (a photo save's way) stuck in all 4 ordinary threads, a decision and a sign-in's token renewal
     * still start at once in their own lane ([HttpTransport.FIRST]), never after the saves' minute; so does the start call as a
     * step of a sign-in. An ordinary read waits, a screen's own read of the same start call too. The saves last about 6 s.
     */
    @Test
    fun aDecisionAndASignInStepNeverWaitBehindFourSaves() = ownPool { calls ->
        val first = java.util.concurrent.Executors.newFixedThreadPool(2) { Thread(it).apply { isDaemon = true } }
        try {
            Hang(trickle = true).use { server ->
                val stuck = poolFull(server, 6_000, calls, save = true)
                // One answering server per call: a pretend server answers one connection.
                fun <T> answered(block: (HttpTransport) -> T): T = Pretend(200, "{\"message\": \"ok\"}").use { ok ->
                    block(HttpTransport(ok.base, limit = short(10_000), calls = calls, first = first) { "token-abc" }.apply { signDecision = { _, _, _ -> "eyJ1Ijoi.MEUCIQ" } })
                }
                val (decided, decidedMs) = answered { http -> timed { http.call(com.example.erp.core.OtherApprovals.DECIDE, mapOf("request_id" to id, "name" to "PE-1", "action" to "Approve"), id) } }
                assertTrue("$decided", decided is Reply.Answer)
                assertTrue("the decision started at once: $decidedMs ms", decidedMs < 1_000)
                val (renewed, renewedMs) = answered { http -> timed { http.form("frappe.integrations.oauth2.get_token", "grant_type=refresh_token", id) } }
                assertTrue("$renewed", renewed is Reply.Answer)
                assertTrue("the renewal started at once: $renewedMs ms", renewedMs < 1_000)
                val start = com.example.erp.core.SignIn.BOOTSTRAP
                val (begun, begunMs) = answered { http -> timed { http.callAs("t", start, emptyMap(), id, read = true, start = true) } }
                assertTrue("$begun", begun is Reply.Answer)
                assertTrue("the sign-in's start call started at once: $begunMs ms", begunMs < 1_000)
                val (_, readMs) = answered { http -> timed { http.callAs("t", start, emptyMap(), id, read = true) } }
                assertTrue("an ordinary read waits for a turn: $readMs ms", readMs >= 1_000)
                stuck.forEach { it.join(5_000) }
            }
        } finally {
            first.shutdownNow()
        }
    }

    /** b59, L2: a save whose server never answers ends at its limit; the body had gone out, so it may have been done. */
    @Test
    fun aSaveWithNoAnswerEndsAtItsLimitAndSaysItMayHaveArrived() {
        Hang().use { server ->
            val (reply, took) = timed { HttpTransport(server.base, limit = short(roomy)).call("custom_hr.api.self_check_in", mapOf("site" to "SITE-0001"), id) }
            assertEquals(Reply.NoConnection("past the call's time limit", sent = true), (reply as Reply.NoConnection).copy(tookMs = 0))
            assertTrue("$took ms", took in roomy - 50..roomy + 4_600)
            // The saving layer reads it as any lost answer: "may have been done", never "nothing was sent".
            val result = Saver(Tracer(), HttpTransport(server.base, limit = short(roomy))).save(id, "Check-in", "custom_hr.api.self_check_in", emptyMap())
            assertEquals(Outcome.NO_CONNECTION, result.outcome)
            assertFalse(result.sentence, result.sentence.contains("Nothing was sent"))
        }
    }

    /**
     * b59 review SF3 (a): the limit passes before the connection is made (here a handshake the other end never answers):
     * the gate is closed before the body write, so no body ever leaves the phone, and the reply says nothing was sent.
     */
    @Test
    fun aLimitPassedBeforeTheConnectionSendsNoBody() {
        val socket = ServerSocket(0, 4, InetAddress.getByName("127.0.0.1"))
        val received = java.util.concurrent.atomic.AtomicLong()
        thread(isDaemon = true) {
            while (!socket.isClosed) {
                val client = runCatching { socket.accept() }.getOrNull() ?: break
                thread(isDaemon = true) {
                    runCatching {
                        val input = client.getInputStream()
                        val buffer = ByteArray(8192)
                        while (true) {
                            val n = input.read(buffer)
                            if (n < 0) break
                            received.addAndGet(n.toLong())
                        }
                    }
                }
            }
        }
        try {
            val base = URI("https", null, "127.0.0.1", socket.localPort, null, null, null).toString()
            val photo = "A".repeat(256 * 1024)
            val (reply, took) = timed { HttpTransport(base, limit = short(400)).call("custom_hr.api.self_check_in", mapOf("photo" to photo), id) }
            assertEquals(Reply.NoConnection("past the call's time limit", sent = false), (reply as Reply.NoConnection).copy(tookMs = 0))
            assertTrue("$took ms", took in 350..5_000)
            Thread.sleep(500) // anything sent late would arrive by now
            assertTrue("only the handshake's first message arrived, never the body: ${received.get()} bytes", received.get() < 16 * 1024)
        } finally {
            socket.close()
        }
    }

    /** b59: a body the server never reads (the write blocks once the buffers are full) ends at the limit too. */
    @Test
    fun aBodyWriteThatBlocksEndsAtTheLimit() {
        Hang(read = false).use { server ->
            val photo = "A".repeat(16 * 1_048_576) // far more than the sockets' buffers
            val (reply, took) = timed { HttpTransport(server.base, limit = short(roomy)).call("custom_hr.api.self_check_in", mapOf("photo" to photo), id) }
            assertTrue("$reply", reply is Reply.NoConnection)
            assertTrue("the body had begun to go out", (reply as Reply.NoConnection).sent)
            assertTrue("$took ms", took in roomy - 50..roomy + 4_600)
        }
    }

    /** b59, L3: the face download's pages keep only the per-read limit: a slow but steady page is never cut at a total. */
    @Test
    fun theFaceDownloadsPagesHaveNoTotalLimit() {
        val socket = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))
        val worker = thread(isDaemon = true) {
            runCatching {
                socket.accept().use { client ->
                    val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                    var length = 0
                    while (true) {
                        val line = input.readLine() ?: break
                        if (line.isEmpty()) break
                        if (line.startsWith("Content-Length:", ignoreCase = true)) length = line.substringAfter(":").trim().toInt()
                    }
                    repeat(length) { input.read() }
                    Thread.sleep(800) // longer than the test's limit
                    val body = """{"message": {"ok": true}}""".toByteArray()
                    client.getOutputStream().apply { write("HTTP/1.1 200 Answer\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray() + body); flush() }
                }
            }
        }
        try {
            val base = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
            val reply = HttpTransport(base, limit = short(300)).call(com.example.erp.core.FacePhone.DOWNLOAD, emptyMap(), id)
            assertEquals(Reply.Answer(200, null, mapOf("ok" to "true")), (reply as Reply.Answer).copy(tookMs = 0))
        } finally {
            worker.join(3000)
            socket.close()
        }
    }

    /** b59: a sign-in step (P82) has the read limit too: no answer, as for a lost connection. */
    @Test
    fun aSignInStepEndsAtItsLimit() {
        Hang(trickle = true).use { server ->
            val started = System.nanoTime()
            assertNull(HttpTransport(server.base, limit = short(400)).hop(java.net.CookieManager(), server.base + "/api/method/frappe.ping"))
            assertTrue((System.nanoTime() - started) / 1_000_000 in 350..5_000)
        }
    }

    /**
     * b83 (CallLimits L6): a file whose server dribbles bytes ends at its total limit as "no answer". What arrived stays
     * in the part file, which never grows after the limit; the next try asks for the rest and the whole file's SHA-256
     * is the expected one.
     */
    @Test(timeout = 30_000)
    fun aDribbledFileEndsAtItsTotalLimitKeepsItsPartAndResumes() {
        val past = Fetched.Lost("past the call's time limit")
        fun part() = java.io.File.createTempFile("b83", ".part").apply { delete() }
        fun sha(bytes: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        val size = 2_000L
        val whole = ("{" + " ".repeat(size.toInt() - 1)).toByteArray() // what the dribbling server's file is
        val file = part()
        val mail = part()
        Hang(trickle = true).use { server ->
            val http = HttpTransport(server.base, fileLimit = { _, _ -> roomy })
            var started = System.nanoTime()
            assertEquals(past, http.fetch("t", "custom_hr.api.file", emptyMap(), file, size, id))
            assertTrue((System.nanoTime() - started) / 1_000_000 in roomy - 50..roomy + 4_600)
            val kept = file.length()
            started = System.nanoTime()
            assertEquals(past, http.mailFile(server.base + "/jmap/download/a", "t", mail, size))
            assertTrue((System.nanoTime() - started) / 1_000_000 in roomy - 50..roomy + 4_600)
            val mailKept = mail.length()
            Thread.sleep(600) // the dribble goes on: a write of an ended call would land by now
            assertEquals("the part file never grows after the limit", kept, file.length())
            assertEquals(mailKept, mail.length())
            assertTrue("what arrived is the file's start", whole.copyOf(kept.toInt()).contentEquals(file.readBytes()))
        }
        val from = file.length()
        val rest = String(whole, from.toInt(), (size - from).toInt(), Charsets.ISO_8859_1)
        val resume = if (from > 0) Pretend(206, rest, "Content-Range: bytes $from-${size - 1}/$size\r\n") else Pretend(200, rest)
        resume.use { server ->
            assertEquals(Fetched.Whole, HttpTransport(server.base).fetch("t", "custom_hr.api.file", emptyMap(), file, size, id))
            if (from > 0) assertTrue(server.request, server.request.contains("Range: bytes=$from-"))
        }
        assertEquals("the resumed file is the whole file", sha(whole), sha(file.readBytes()))
        file.delete()
        mail.delete()
        Hang(trickle = true, head = "Content-Type: image/png\r\n").use { server ->
            val started = System.nanoTime()
            assertNull(HttpTransport(server.base, fileLimit = { _, _ -> 400 }).picture("t", "custom_hr.api.entry_photo", emptyMap(), id))
            assertTrue((System.nanoTime() - started) / 1_000_000 in 350..5_000)
        }
    }

    /** b83: once the limit has passed the gate runs no more work (no open, write or progress of the ended call). */
    @Test
    fun aClosedGateRunsNoMoreWork() {
        val gate = HttpTransport.Gate()
        var ran = 0
        assertEquals(1, gate.unlessEnded { ++ran })
        gate.close()
        assertThrows(java.io.IOException::class.java) { gate.unlessEnded { ++ran } }
        assertEquals("the work never ran", 1, ran)
    }

    /** b83: a write on its way when the limit passes ends before close() returns (the late answer comes after it). */
    @Test(timeout = 10_000)
    fun aWriteOnItsWayEndsBeforeTheGateCloses() {
        val gate = HttpTransport.Gate()
        val inside = java.util.concurrent.CountDownLatch(1)
        val done = java.util.concurrent.atomic.AtomicBoolean()
        val writer = thread { gate.unlessEnded { inside.countDown(); Thread.sleep(300); done.set(true) } }
        inside.await()
        gate.close()
        assertTrue("close() waited for the write", done.get())
        writer.join()
    }

    /** b83: a mail answer nested too deep is unreadable (as the ERP's), never a crash of the app. */
    @Test
    fun aMailAnswerNestedTooDeepIsUnreadableNotACrash() {
        for (body in listOf("{\"a\": " + "[".repeat(500_000), HIDDEN_DEEP)) {
            Pretend(200, body).use { server ->
                assertEquals(MailReply.Answer(200, null), HttpTransport(server.base).mail(server.base + "/jmap/", null, "t"))
            }
        }
    }

    @Test
    fun anAnswerNestedTooDeepIsUnreadableNotACrash() {
        // b64, L3: the reader and the walk over what it read (plain) are both spared; no real answer comes near.
        fun status(body: String) = Pretend(200, body).use { server ->
            (HttpTransport(server.base) { "token-abc" }.call("frappe.ping", emptyMap(), id) as Reply.Answer).status
        }
        assertEquals("a success that cannot be read is never saved", 502, status("{\"message\": " + "[".repeat(500_000)))
        val limit = "{\"message\": {\"a\": " + "[".repeat(62) + "1" + "]".repeat(62) + "}}"
        assertEquals(200, status(limit))
        assertEquals(502, status(limit.replace("[1]", "[[1]]")))
        assertNull("the face pages' reader too", com.example.erp.face.jsonOf("[".repeat(500_000)))
        assertEquals(listOf(listOf("a")), com.example.erp.face.jsonOf("[[\"a\"]]"))
        // Opus S1: a single-quoted string hides the brackets from JsonDepth; the reader's overflow is still caught.
        assertNull(com.example.erp.face.jsonOf(HIDDEN_DEEP))
    }

    companion object {
        /** Deep enough to overflow the reader, with a single-quoted '"' that JsonDepth reads as an open string. */
        val HIDDEN_DEEP = "{'x':'\"','y':" + "[".repeat(200_000)
    }

    /** R11 (D6b, Opus 13 Dec): the whole document has its own 8 MB cap; past it "too large", never a damaged answer. */
    @Test
    fun theWholeDocumentHasItsOwnCapAndSaysTooLarge() {
        val method = com.example.erp.core.ApprovalDocument.READ
        fun body(bytes: Int) = """{"message": {"doctype": "Purchase Order", "pad": "${"x".repeat(bytes)}"}}"""
        // Past the usual 1 MB but within 8 MB: read whole.
        val within = Pretend(200, body(3 * 1_048_576)).use { HttpTransport(it.base).callAs(null, method, emptyMap(), java.util.UUID.randomUUID().toString(), read = true) as Reply.Answer }
        assertEquals(200, within.status)
        assertEquals("Purchase Order", within.fields["doctype"])
        // Past 8 MB: the transport's own code.
        val past = Pretend(200, body(com.example.erp.core.ApprovalDocument.ANSWER_BYTES)).use { HttpTransport(it.base).callAs(null, method, emptyMap(), java.util.UUID.randomUUID().toString(), read = true) as Reply.Answer }
        assertEquals(413, past.status)
        assertEquals(com.example.erp.core.ApprovalDocument.TOO_LARGE_CODE, past.fields["code"])
        // Every other call keeps its 1 MB cap: a larger answer is not read as one.
        val other = Pretend(200, body(3 * 1_048_576)).use { HttpTransport(it.base).callAs(null, com.example.erp.core.OtherApprovals.ONE, emptyMap(), java.util.UUID.randomUUID().toString(), read = true) as Reply.Answer }
        assertEquals(502, other.status)
    }

    /**
     * b121: a key enrolment's step (hop with enrol) waits its longer total (CallLimits.ENROL), so a slow first answer of
     * the invitation is taken, not dropped with its session cookie; any other step still ends at the read total.
     */
    @Test
    fun anEnrolmentStepWaitsForASlowAnswer() {
        val socket = ServerSocket(0, 2, InetAddress.getByName("127.0.0.1"))
        val worker = thread(isDaemon = true) {
            repeat(2) {
                runCatching {
                    socket.accept().use { client ->
                        val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                        while (true) { val line = input.readLine() ?: break; if (line.isEmpty()) break }
                        Thread.sleep(800) // slower than the read total below, well inside the enrolment's
                        val body = """{"component": "ak-stage-authenticator-webauthn"}""".toByteArray()
                        client.getOutputStream().apply {
                            write(("HTTP/1.1 200 Answer\r\nSet-Cookie: authentik_session=s1; Path=/\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n").toByteArray() + body)
                            flush()
                        }
                    }
                }
            }
        }
        try {
            val base = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
            val limits = { method: String, save: Boolean -> if (method == com.example.erp.core.CallLimits.ENROL) 5_000L else com.example.erp.core.CallLimits.totalMs(method, save)?.let { 300L } }
            val jar = java.net.CookieManager()
            val page = HttpTransport(base, limit = limits).hop(jar, "$base/api/v3/flows/executor/x/", enrol = true)
            assertEquals(200, page?.status)
            assertEquals("ak-stage-authenticator-webauthn", page?.body?.get("component"))
            assertTrue("its session cookie is kept", jar.cookieStore.cookies.any { it.name == "authentik_session" })
            assertNull("another step ends at the read total", HttpTransport(base, limit = limits).hop(java.net.CookieManager(), "$base/api/v3/flows/executor/x/"))
        } finally {
            worker.join(3000)
            socket.close()
        }
    }

    /**
     * b124: a cookie set with Max-Age and no Expires (the ERP gate's) goes back through the real hop as `name=value`,
     * never java.net's RFC 2965 form (`$Version="1"; x="v";$Path="/"`), which the gate reads as another value.
     */
    @Test
    fun aMaxAgeCookieGoesBackPlain() {
        val socket = ServerSocket(0, 2, InetAddress.getByName("127.0.0.1"))
        val cookies = java.util.concurrent.CopyOnWriteArrayList<String>()
        val worker = thread(isDaemon = true) {
            repeat(2) {
                runCatching {
                    socket.accept().use { client ->
                        val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                        while (true) {
                            val line = input.readLine() ?: break
                            if (line.isEmpty()) break
                            if (line.startsWith("Cookie:", ignoreCase = true)) cookies += line
                        }
                        val body = "{}".toByteArray()
                        client.getOutputStream().apply {
                            write(("HTTP/1.1 302 Found\r\nSet-Cookie: x=v; Path=/; Max-Age=3601\r\nLocation: /next\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n").toByteArray() + body)
                            flush()
                        }
                    }
                }
            }
        }
        try {
            val base = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
            val http = HttpTransport(base)
            val jar = KeyFlow.newJar()
            assertEquals(302, http.hop(jar, "$base/start")?.status)
            assertEquals(302, http.hop(jar, "$base/outpost.goauthentik.io/callback")?.status)
            worker.join(3000)
            assertEquals(listOf("Cookie: x=v"), cookies)
        } finally {
            worker.join(3000)
            socket.close()
        }
    }

    /**
     * b121 review: an enrolment's step waits as long for its connection and each read as its total (CallLimits.SAVE_MS),
     * so a silent service is not cut by the 30 s per-read limit before the 60 s total; any other step keeps its own.
     */
    @Test
    fun anEnrolmentStepsConnectionWaitsAsLongAsItsTotal() {
        Hang(trickle = true).use { server ->
            val opened = java.util.concurrent.CopyOnWriteArrayList<java.net.HttpURLConnection>()
            val transport = object : HttpTransport(server.base, limit = short(roomy)) {
                override fun open(uri: URI, signIn: Boolean, times: com.example.erp.core.CallTimes?): java.net.HttpURLConnection = super.open(uri, signIn, times).also { opened += it }
            }
            transport.hop(java.net.CookieManager(), server.base + "/api/v3/flows/executor/x/", enrol = true)
            transport.hop(java.net.CookieManager(), server.base + "/api/v3/flows/executor/x/")
            assertEquals(com.example.erp.core.CallLimits.SAVE_MS.toInt(), opened[0].readTimeout)
            assertEquals(com.example.erp.core.CallLimits.SAVE_MS.toInt(), opened[0].connectTimeout)
            assertEquals("the normal 30 s per read", 30_000, opened[1].readTimeout)
            assertEquals(10_000, opened[1].connectTimeout)
        }
    }

    /** P392: the consent's POST in a round: a plain form with the host's cookies, no JSON and no header of the sign-in service. */
    @Test
    fun p392_aRoundsFormGoesAsAPlainFormWithItsCookies() {
        Pretend(303, "", "Location: /next\r\nSet-Cookie: later=l1; Path=/\r\n").use { server ->
            val jar = KeyFlow.newJar().also { keepCookies(it, URI(server.base), mapOf("Set-Cookie" to listOf("csrf=c1; Path=/; HttpOnly", "authentik_csrf=a1; Path=/"))) }
            val page = HttpTransport(server.base, "0.1.0", server.base).roundHop(jar, server.base + "/consent/x", form = "csrf=v1")
            assertEquals(303, page?.status)
            assertEquals("/next", page?.location)
            val (head, body) = server.request.split("\n\n", limit = 2)
            assertTrue(head, head.startsWith("POST /consent/x "))
            assertEquals("csrf=v1", body)
            assertTrue(head, head.contains("Content-Type: application/x-www-form-urlencoded", ignoreCase = true))
            assertTrue(head, "csrf=c1" in head)
            assertFalse(head, listOf("json", "X-authentik-CSRF", "X-App-Version", "Authorization").any { head.contains(it, ignoreCase = true) })
            assertTrue("the answer's cookies are kept", jar.cookieStore.cookies.any { it.name == "later" })
        }
    }

    /** P392: only a round reads a page, and only a 200 of type text/html. */
    @Test
    fun p392_aPageIsReadOnlyInARoundAndOnlyA200() {
        fun page(status: Int, type: String, round: Boolean = true) = Pretend(status, "<p>x</p>", "Content-Type: $type\r\n").use { server ->
            HttpTransport(server.base).run { if (round) roundHop(KeyFlow.newJar(), server.base + "/x") else hop(KeyFlow.newJar(), server.base + "/x") }!!
        }
        assertEquals("<p>x</p>", page(200, "text/html; charset=utf-8").html)
        assertNull(page(200, "text/plain").html)
        assertNull(page(403, "text/html").html)
        assertNull("the ERP's own sign-in never reads one", page(200, "text/html", round = false).html)
    }

    /** P392 (B8): a round waits in the ordinary lane, never in the one of decisions and renewals; the ERP's own sign-in as before. */
    @Test
    fun p392_aRoundUsesTheOrdinaryLane() {
        fun lane(name: String) = java.util.concurrent.Executors.newSingleThreadExecutor { Thread(it, name).apply { isDaemon = true } }
        val used = java.util.concurrent.CopyOnWriteArrayList<String>()
        Pretend(200, "{}").use { server ->
            val http = HttpTransport(server.base, calls = lane("ordinary"), first = lane("first"))
            http.roundHop(KeyFlow.newJar(), server.base + "/x", go = { used += Thread.currentThread().name; true })
        }
        assertEquals("asked as it leaves, and before its cookies are kept", listOf("ordinary", "ordinary"), used)
    }

    /** P392 (B4): over before it leaves: nothing is sent; over while its answer comes: nothing of it is kept. */
    @Test
    fun p392_aRoundThatIsOverSendsAndKeepsNothing() {
        Pretend(200, "{}").use { server ->
            assertNull(HttpTransport(server.base).roundHop(KeyFlow.newJar(), server.base + "/x", go = { false }))
            assertEquals("", server.request.trim())
        }
        Pretend(200, "{}", "Set-Cookie: session=s1; Path=/\r\n").use { server ->
            val jar = KeyFlow.newJar()
            var asked = 0
            assertNull(HttpTransport(server.base).roundHop(jar, server.base + "/x", go = { asked++ == 0 }))
            assertTrue(server.request.startsWith("GET /x "))
            assertEquals(emptyList<Any>(), jar.cookieStore.cookies)
        }
    }

    /** P392: two hosts a round, by its own transport: the chat host only in the chat round, the ERP in neither. */
    @Test
    fun theChatHostIsReachedOnlyInTheChatRound() {
        val erp = address("https", "erp.example.invalid")
        val sso = address("https", "sso.example.invalid")
        val chat = address("https", "chat-auth.example.invalid")
        fun reached(first: String): Set<String> {
            val opened = mutableSetOf<String>()
            val http = object : HttpTransport(first, "0.1.0", sso) {
                override fun open(uri: URI, signIn: Boolean, times: com.example.erp.core.CallTimes?): java.net.HttpURLConnection {
                    opened += uri.toString().substringBefore("/x")
                    throw java.io.IOException("not opened in a test")
                }
            }
            for (host in listOf(erp, sso, chat, address("http", "sso.example.invalid"), "$sso:444", address("https", "sso.example.invalid@evil.example.invalid"))) {
                assertNull(http.roundHop(KeyFlow.newJar(), "$host/x"))
                assertNull(http.hop(KeyFlow.newJar(), "$host/x"))
            }
            return opened
        }
        assertEquals("the ERP's own sign-in: as before", setOf(erp, sso), reached(erp))
        assertEquals("mail: the sign-in service only", setOf(sso), reached(sso))
        assertEquals("chat: the chat sign-in and the sign-in service, never the ERP", setOf(chat, sso), reached(chat))
    }

    private fun uuid() = java.util.UUID.randomUUID().toString()

    /** P336 R1: one row per call, however it ends, with its marks in order, its bytes and its own request ID. */
    @Test
    fun p336_everyCallLeavesOneRowOfTimesAndSizes() {
        SpeedCatcher(org.robolectric.RuntimeEnvironment.getApplication()).use { speed ->
            val name = "erpnext_drive_integrations.custom_hr.api.self_check_in"
            val saved = uuid()
            Pretend(200, """{"message": "Ramesh"}""").use { HttpTransport(it.base).call(name, mapOf("site" to "SITE-0001"), saved) }
            val row = speed.rows().single()
            assertEquals(listOf("call", name, saved, 200, 1), listOf("k", "call", "id", "status", "sent").map(row::get))
            assertEquals("""{"site":"SITE-0001"}""".length, row.getInt("up"))
            assertEquals("""{"message": "Ramesh"}""".length, row.getInt("down"))
            val marks = listOf("turn", "connect", "out", "first", "ms").map(row::getLong)
            assertEquals("its turn, connected, written, first byte, end: $marks", marks.sorted(), marks)
            assertFalse(row.has("end") || row.has("err"))
            assertFalse("no value, no address", "Ramesh" in "$row" || "SITE" in "$row" || "127.0.0.1" in "$row")

            // The same ID again (a resend) is a row of its own; a read, a file, a picture, a form, mail and its sign-in too.
            Pretend(403, "{}").use { HttpTransport(it.base).callAs("t", name, mapOf("x" to "Ramesh"), saved, read = true) }
            Pretend(200, "JPEG", "Content-Type: image/jpeg\r\n").use { HttpTransport(it.base).picture("t", name, emptyMap(), uuid()) }
            val part = java.io.File.createTempFile("p336", ".part").apply { delete() }
            Pretend(200, "0123456789").use { HttpTransport(it.base).fetch("t", name, emptyMap(), part, 10, uuid()) }
            Pretend(200, "{}").use { HttpTransport(it.base).form(com.example.erp.core.SignIn.TOKEN, "code=secret-code", uuid()) }
            Pretend(200, "{}").use { HttpTransport(it.base).mail(it.base + "/jmap/secret", mapOf("a" to 1), "bearer") }
            Pretend(200, "0123").use { part.delete(); HttpTransport(it.base).mailFile(it.base + "/download/secret.pdf", "bearer", part, 4) }
            Pretend(200, "{}").use { HttpTransport(it.base, signIn = it.base).signInForm(com.example.erp.core.MailSignIn.TOKEN, "code=secret-code") }
            val rows = speed.rows()
            assertEquals(listOf(name, name, name, com.example.erp.core.SignIn.TOKEN, "mail", "mail_file", "signin:token"), rows.map { it["call"] })
            assertEquals(saved, rows.first()["id"])
            assertEquals(listOf(403, 200, 200, 200, 200, 200, 200), rows.map { it["status"] })
            assertEquals(listOf(4, 10, 4), listOf(1, 2, 5).map { rows[it].getInt("down") })
            assertTrue("read, sent without a body", rows.first().getInt("sent") == 1 && !rows.first().has("out"))
            assertFalse("$rows", Regex("secret|Ramesh|bearer").containsMatchIn("$rows"))
            part.delete()
        }
    }

    @Test
    fun p336_aCallWithoutAnAnswerSaysHowItEnded() {
        /**
         * The record of one call past its limit. Every try must end past its limit and in its time. But a machine too
         * slow to get far enough (the body at the server within half the limit, or with [trickle] the answer's first line at the phone)
         * proves nothing about the rest: the same call again, with twice the time. The longest limit stays under the read's own 30 seconds.
         */
        fun late(trickle: Boolean, call: HttpTransport.() -> Unit): org.json.JSONObject {
            var limit = roomy
            val tries = mutableListOf<String>()
            repeat(4) {
                SpeedCatcher(org.robolectric.RuntimeEnvironment.getApplication()).use { speed ->
                    Hang(trickle).use { server ->
                        val began = System.nanoTime()
                        HttpTransport(server.base, limit = short(limit)).call()
                        val row = speed.rows().single()
                        assertEquals("$row", "past_limit", row.opt("end"))
                        assertTrue("$row", row.getLong("ms") in limit - 50..limit + 4_600)
                        val heard = server.heardAt?.let { (it - began) / 1_000_000 }
                        if (if (trickle) row.has("status") else heard != null && heard <= limit / 2) return row
                        tries += "limit $limit ms, body at the server after $heard ms: $row"
                    }
                }
                limit *= 2
            }
            throw AssertionError("no call got far enough within its limit:\n" + tries.joinToString("\n"))
        }
        // Its body went out and nothing came: past the limit, and the late thread changes nothing any more.
        val silent = late(trickle = false) { call("frappe.ping", mapOf("a" to "b"), uuid()) }
        assertEquals("$silent", listOf("past_limit", 1, null), listOf(silent.opt("end"), silent.opt("sent"), silent.opt("status")))
        val trickled = late(trickle = true) { callAs("t", "frappe.ping", emptyMap(), uuid(), read = true) }
        assertEquals("$trickled", listOf("past_limit", 1, 200), listOf(trickled.opt("end"), trickled.opt("sent"), trickled.opt("status")))
        SpeedCatcher(org.robolectric.RuntimeEnvironment.getApplication()).use { speed ->
            // Nobody listens there.
            val gone = Hang().let { server -> server.base.also { server.close() } }
            HttpTransport(gone).call("frappe.ping", emptyMap(), uuid())
            // Not opened at all: the private network is not joined.
            HttpTransport(gone, held = { true }).call("frappe.ping", emptyMap(), uuid())
            // A certificate this phone does not trust.
            val untrusted = object : HttpTransport(gone) {
                override fun open(uri: URI, signIn: Boolean, times: com.example.erp.core.CallTimes?): java.net.HttpURLConnection = throw javax.net.ssl.SSLHandshakeException("no").apply { initCause(java.security.cert.CertificateException("CN=a.host")) }
            }
            untrusted.call("frappe.ping", emptyMap(), uuid())
            // The server asked to wait: nothing was asked.
            val hold = com.example.erp.core.SlowDown { 0L }.apply { note("frappe.ping", 429, "120", 0) }
            HttpTransport(gone, slowDown = hold).call("frappe.ping", emptyMap(), uuid())
            // A sign-in step is never recorded.
            HttpTransport(gone).hop(java.net.CookieManager(), "$gone/start")
            val rows = speed.rows()
            assertEquals(listOf("no_answer", "no_answer", "unsafe", "held"), rows.map { it["end"] })
            assertEquals(listOf(0, 0, 0, 0), rows.map { it["sent"] })
            assertEquals(listOf("ConnectException", "NotJoined", "SSLHandshakeException"), rows.take(3).map { it["err"] })
        }
    }

    /** P336: `private` is the route the connection was opened with, asked once and for its own host, whatever a later question would get. */
    @Test
    fun p336_theTunnelIsRecordedAsTheConnectionWent() {
        SpeedCatcher(org.robolectric.RuntimeEnvironment.getApplication()).use { speed ->
            val gone = Hang().let { server -> server.base.also { server.close() } } // nobody listens there
            fun through(base: String) = java.net.Proxy(java.net.Proxy.Type.HTTP, URI(base).let { java.net.InetSocketAddress(it.host, it.port) })
            var asked = 0
            /** The status of a call whose route is [first] at the first question and [later] at every other. */
            fun call(base: String, first: java.net.Proxy?, later: java.net.Proxy?, hold: com.example.erp.core.SlowDown = com.example.erp.core.SlowDown { 0L }): Int? {
                asked = 0
                return (HttpTransport(base, slowDown = hold, route = { if (asked++ == 0) first else later }).call("frappe.ping", emptyMap(), uuid()) as? Reply.Answer)?.status
            }
            Pretend(200, "{}").use { assertEquals("the node went down just after", 200 to 1, call(gone, first = through(it.base), later = null) to asked) }
            Pretend(200, "{}").use { assertEquals("it came up just after", 200 to 1, call(it.base, first = null, later = through(gone)) to asked) }
            // Held by a busy server: no connection was opened, so no route was asked for.
            val hold = com.example.erp.core.SlowDown { 0L }.apply { note("frappe.ping", 429, "120", 0) }
            assertEquals(429 to 0, call(gone, first = through(gone), later = through(gone), hold = hold) to asked)
            // Another host than the server's (the mail sign-in's): its own route, not the server's.
            Pretend(200, "{}").use { server ->
                val http = HttpTransport("https" + "://erp.invalid", signIn = server.base, route = { host -> through(gone).takeIf { host == "erp.invalid" } })
                assertEquals(200, (http.signInForm(com.example.erp.core.MailSignIn.TOKEN, "a=b") as Reply.Answer).status)
            }
            assertEquals(listOf(1, 0, 0, 0), speed.rows().map { it["private"] })
        }
    }

    /** P336: a recording that cannot keep anything changes no answer of any call. */
    @Test
    fun p336_aBrokenRecordingChangesNoCall() {
        SpeedCatcher(org.robolectric.RuntimeEnvironment.getApplication()).use { speed ->
            speed.lock.during = { throw IllegalStateException("broken") }
            val http = object : HttpTransport("https" + "://erp.invalid") {
                override fun open(uri: URI, signIn: Boolean, times: com.example.erp.core.CallTimes?): java.net.HttpURLConnection = throw java.io.IOException("no")
            }
            assertTrue(http.call("frappe.ping", emptyMap(), uuid()) is Reply.NoConnection)
            Speed.flush(waitMs = 5_000)
            Pretend(200, """{"message": "pong"}""").use { assertEquals(mapOf("value" to "pong"), (HttpTransport(it.base).call("frappe.ping", emptyMap(), uuid()) as Reply.Answer).fields) }
            speed.lock.during = {}
        }
    }
}
