package com.example.erp.app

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

    @Test
    fun aCallCarriesItsTrackingNumberAndTokenAndReadsTheRecordBack() {
        Pretend(200, """{"message": {"name": "FAE-1", "state": "Submitted", "remarks": null, "count": 3}}""").use { server ->
            val reply = HttpTransport(server.base) { "token-abc" }.call("custom_hr.api.self_check_in", mapOf("site" to "SITE-0001", "remarks" to null), id)
            assertEquals(Reply.Answer(200, null, mapOf("name" to "FAE-1", "state" to "Submitted", "remarks" to null, "count" to "3")), (reply as Reply.Answer).copy(tookMs = 0))
            val sent = server.request
            assertTrue(sent, sent.startsWith("POST /api/method/custom_hr.api.self_check_in HTTP/1.1"))
            assertTrue(sent, sent.contains("X-Request-ID: $id"))
            assertTrue(sent, sent.contains("Authorization: Bearer token-abc"))
            assertTrue(sent, sent.endsWith("""{"site":"SITE-0001","remarks":null}"""))
            assertFalse("the token is never part of an address", sent.lineSequence().first().contains("token"))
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
        // A successful answer with a field named code is not a refusal's code.
        Pretend(200, """{"message": {"name": "FAE-1"}, "code": "x"}""").use { server ->
            val reply = HttpTransport(server.base).call("custom_hr.api.self_check_in", emptyMap(), id) as com.example.erp.core.Reply.Answer
            assertEquals(null, reply.fields["code"])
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
        }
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
        val server = ServerAttendance(served(mapOf("bootstrap" to boot, "my_attendance" to days, "team" to team, "my_records" to """{"message": []}"""), asked), com.example.erp.core.Transport { _, _, _ -> Reply.NoConnection("no saving here") }, Tracer()) { phoneNow }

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
}
