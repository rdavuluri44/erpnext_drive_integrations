package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** P336: a row holds times, sizes, counts and listed words only, whatever is handed in; the waits' clocks. */
class SpeedRecordTest {
    private val id = "0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a2b"
    private val net = SpeedRecord.Net("wifi", metered = false, band = "5_to_20", signal = 3)
    private var nanos = 0L
    private fun times(name: String = "frappe.ping", request: String? = id) = CallTimes(name, request, startedIn = 0, at = 1_000, nano = { nanos })
    private fun after(ms: Long) { nanos += ms * 1_000_000 }

    @Test
    fun aCallsMarksInTheirOrder() {
        val call = times()
        after(30); call.turned()
        after(70); call.connected(body = true); call.connected(body = true)
        after(50); call.written(1200)
        after(700); assertEquals(200, call.answered(200))
        after(20); call.read(300); call.read(40)
        after(10); call.stop()
        assertEquals(
            """{"k":"call","call":"frappe.ping","id":"$id","at":1000,"ms":880,"turn":30,"connect":100,"out":150,"first":850,"up":1200,"down":340,"sent":1,"status":200,"net":"wifi","metered":0,"band":"5_to_20","signal":3,"private":0,"open":1}""",
            call.row(net, open = true),
        )
        // The late thread of a call given up changes nothing any more.
        after(5); call.read(9); call.answered(500); call.failed(java.io.IOException(), unsafe = false); call.stop("past_limit")
        assertTrue(call.row(net, true), "\"ms\":880," in call.row(net, true) && "\"down\":340," in call.row(net, true) && "past_limit" !in call.row(net, true))
    }

    @Test
    fun howACallEnds() {
        fun row(act: (CallTimes) -> Unit) = times().also(act).also { it.stop() }.row(net, false)
        assertTrue(row { it.failed(java.net.UnknownHostException("a.host.name"), unsafe = false) }.contains("\"sent\":0,\"end\":\"no_answer\",\"err\":\"UnknownHostException\""))
        assertTrue(row { it.failed(java.security.cert.CertificateException("x"), unsafe = true) }.contains("\"end\":\"unsafe\",\"err\":\"other\""))
        assertTrue(row { it.connected(body = false); it.stop("past_limit") }.contains("\"sent\":1,\"end\":\"past_limit\""))
        assertTrue(row { it.stop("held") }.contains("\"sent\":0,\"end\":\"held\""))
        assertTrue(row { it.tunnelled() }.contains("\"private\":1") && row { }.contains("\"private\":0"))
        assertTrue("neither an answer nor a fault", row { }.contains("\"end\":\"no_answer\""))
        assertFalse(row { it.answered(200) }.contains("\"end\""))
    }

    /** The whitelist, per row kind: whatever text is handed in, none of it is in the row. */
    @Test
    fun nothingFreeGetsIntoARow() {
        val secrets = listOf("Ramesh K", "HR-ATT-2026-00012", "1,50,000.00", "site.example.test/a", "10.1.2.3", "a.person@example.test", "9876543210", "frappe.client.get?name=Ramesh", "frappe.Ramesh", "x\"y\n")
        for (secret in secrets) {
            val call = times(secret, secret)
            call.failed(java.io.IOException(secret), unsafe = false)
            call.stop()
            val row = call.row(net, open = false)
            assertTrue(row, "\"call\":\"other\"" in row && "\"id\"" !in row)
            assertFalse(row, secret in row || "Ramesh" in row)
            val item = item(id).copy(method = secret, what = secret, doc = secret, key = secret, user = secret, args = mapOf(secret to secret), refused = secret, header = secret)
            val wait = SpeedRecord.wait(item, "done", ClockMark(9_000, 0, 1), null, open = true)!!
            assertFalse(wait, secret in wait || "Ramesh" in wait)
            assertNull("a word off the list", SpeedRecord.wait(item, secret, ClockMark(9_000, 0, 1), null, true))
            assertNull("an ID that is not the app's own", SpeedRecord.wait(item.copy(id = secret), "done", ClockMark(9_000, 0, 1), null, true))
        }
    }

    private fun item(id: String, madeAt: Long = 1_000, mark: ClockMark? = null, offsetS: Long? = null, online: Boolean = false) =
        Pending(id, "frappe.ping", emptyMap(), "a", "d", "k", "u", madeAt, mark = mark, offsetS = offsetS, online = online)

    @Test
    fun aWaitRunsOnTheTimeSinceBootAndElseOnTheCorrectedClocks() {
        assertEquals(
            """{"k":"wait","call":"frappe.ping","id":"$id","at":5000,"waited":4000,"end":"refused","offline":1,"open":0}""",
            SpeedRecord.wait(item(id), "refused", ClockMark(5_000, 0, 1), null, open = false),
        )
        val made = ClockMark(1_000, 500, 7)
        fun waited(now: ClockMark, offset: Long?, mark: ClockMark? = made, offsetS: Long? = null) = SpeedRecord.waitedMs(item(id, mark = mark, offsetS = offsetS), now, offset)
        assertEquals("the wall clock was changed meanwhile: not used", 2_500L, waited(ClockMark(99_000_000, 3_000, 7), null))
        assertEquals("a send copy made 40 s after the tap", 42_500L, waited(ClockMark(99_000_000, 3_000, 7), null, mark = made.copy(wallMs = 41_000)))
        assertEquals("restarted: the wall clocks", 60_000L, waited(ClockMark(61_000, 100, 8), null))
        assertEquals("restarted, the clock put 20 s back in between", 60_000L, waited(ClockMark(41_000, 100, 8), offset = 20, offsetS = 0))
        assertEquals("one known offset stands for both", 60_000L, waited(ClockMark(61_000, 100, 8), offset = 20))
        assertEquals("never negative", 0L, waited(ClockMark(10, 100, 8), null))
        assertEquals(SpeedRecord.LONGEST_MS, waited(ClockMark(Long.MAX_VALUE / 2, 100, 8), null))
    }

    /** P336: an item tapped before the recording began gives no row, whatever the phone's clock did meanwhile. */
    @Test
    fun onlyAnItemTappedAfterTheRecordingBeganCounts() {
        val began = ClockMark(100_000, 50_000, 7) // 100_000 by the server's clock
        fun since(madeAt: Long, mark: ClockMark? = null, offsetS: Long? = null) = SpeedRecord.madeSince(item(id, madeAt, mark, offsetS), began)
        assertTrue(since(100_001, offsetS = 0))
        assertFalse("at that moment", since(100_000, offsetS = 0))
        assertFalse(since(99_999, offsetS = 0))
        assertFalse("tapped before, the phone's clock then an hour ahead", since(3_690_000, offsetS = -3_600))
        assertTrue("tapped after, the phone's clock an hour behind", since(-3_490_000, offsetS = 3_600))
        // Without the offset: the time since boot, from the tap (the clocks were noted 10 s after it).
        fun marked(sinceBoot: Long, boot: Int = 7) = ClockMark(9_010_000, sinceBoot, boot)
        assertTrue(since(9_000_000, marked(60_001)))
        assertFalse("noted after, tapped before", since(9_000_000, marked(60_000)))
        assertFalse("both must say so", since(9_000_000, marked(55_000), offsetS = 0))
        assertFalse("restarted, and no offset: not to be told", since(9_000_000, marked(60_001, boot = 8)))
        assertFalse("an unknown boot", SpeedRecord.madeSince(item(id, 9_000_000, marked(60_001, boot = -1)), began.copy(boot = -1)))
        assertTrue("restarted, with the offset", since(9_000_000, marked(5, boot = 8), offsetS = 0))
        assertFalse("neither", since(9_000_000))
        assertFalse("the server's time was not known when it began", SpeedRecord.madeSince(item(id, 9_000_000, offsetS = 0), began.copy(wallMs = Long.MAX_VALUE)))
    }

    @Test
    fun theNetworksBandsAndBars() {
        assertEquals(listOf("unknown", "under_1", "1_to_5", "5_to_20", "20_to_100", "over_100"), listOf(0, 999, 1_000, 19_999, 20_000, 100_000).map(SpeedRecord::band))
        assertEquals(listOf(0, 0, 2, 4, 4), listOf(-120, -100, -75, -55, -30).map(SpeedRecord::signal))
        assertNull("not a strength", SpeedRecord.signal(Int.MIN_VALUE))
    }
}
