package com.example.erp.core

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in NumberReceiver.kt; the byte vectors are the server's own (`test_the_signed_bytes`). */
class NumberReceiverTest {
    private fun utf8(text: String) = text.toByteArray(Charsets.UTF_8)
    private val id = "req-receiver-0001-abcd"

    @Test
    fun nr1TheServersOwnVectors() {
        // rules.signed_receive('+91 98/76', 'VERIFY é', None, 'r1')
        assertArrayEquals(
            utf8("{\"received_at\":null,\"request_id\":\"r1\",\"sender\":\"+91 98/76\",\"text\":\"VERIFY é\"}"),
            NumberReceiver.canonical(mapOf("received_at" to null, "request_id" to "r1", "sender" to "+91 98/76", "text" to "VERIFY é")),
        )
        // Only ", \ and U+0000 to U+001F are escaped; DEL, C1, U+2028, U+2029, < > & = ' and é stay as themselves.
        val text = "VERIFY AB\u0001\t\"\\/<>&='\u007f\u0085  é"
        val expected = utf8("{\"received_at\":\"2026-12-05T06:10:00Z\",\"request_id\":\"r-1\",\"sender\":\"+91\",\"text\":\"VERIFY AB\\u0001\\t\\\"\\\\/<>&='") +
            byteArrayOf(0x7f, 0xc2.toByte(), 0x85.toByte(), 0xe2.toByte(), 0x80.toByte(), 0xa8.toByte(), 0xe2.toByte(), 0x80.toByte(), 0xa9.toByte(), 0xc3.toByte(), 0xa9.toByte()) +
            utf8("\"}")
        assertArrayEquals(NumberReceiver.RECEIVE_PREFIX.toByteArray() + expected, NumberReceiver.receiveBytes("+91", text, "2026-12-05T06:10:00Z", "r-1"))
        // rules.signed_beat(41, 'false', 'r-2', '2026-12-05T06:10:00Z')
        assertArrayEquals(
            utf8("{\"battery_pct\":41,\"charging\":\"false\",\"request_id\":\"r-2\",\"sent_at\":\"2026-12-05T06:10:00Z\"}"),
            NumberReceiver.canonical(mapOf("sent_at" to "2026-12-05T06:10:00Z", "request_id" to "r-2", "charging" to "false", "battery_pct" to 41)),
        )
    }

    @Test
    fun nr1EveryControlAndTheEdges() {
        // As Python's json.dumps(..., ensure_ascii=False) writes them.
        assertArrayEquals(utf8("{\"t\":\"\\b\\f\\n\\r\\t\\u0000\\u001f\\u000b \u007f\"}"), NumberReceiver.canonical(mapOf("t" to "\b\u000C\n\r\t\u0000\u001F\u000B \u007F")))
        assertArrayEquals(utf8("{\"a\":true,\"b\":false,\"c\":null}"), NumberReceiver.canonical(mapOf("c" to null, "b" to false, "a" to true)))
        assertArrayEquals(utf8("{\"t\":\"😀\"}"), NumberReceiver.canonical(mapOf("t" to "😀")))
        // A lone surrogate cannot be UTF-8: nothing is signed (the server refuses it receiver_signature_bad).
        assertNull(NumberReceiver.canonical(mapOf("t" to "VERIFY \uD800")))
        assertNull(NumberReceiver.canonical(mapOf("t" to "+91\uDFFF")))
        assertNull(NumberReceiver.receiveBytes("+91\uDFFF", "VERIFY ABCD2345", null, "r1"))
        assertNull(NumberReceiver.canonical(mapOf("t" to 4.5)))
    }

    @Test
    fun nr2OnePrefixNeverStandsForTheOther() {
        assertEquals("unformat-number_check_receive-v1\n", NumberReceiver.RECEIVE_PREFIX)
        assertEquals("unformat-number_check_receiver_beat-v1\n", NumberReceiver.BEAT_PREFIX)
        val beat = NumberReceiver.beatBytes("41", "true", "r-2", "2026-12-05T06:10:00Z")!!
        assertArrayEquals(utf8(NumberReceiver.BEAT_PREFIX + "{\"battery_pct\":\"41\",\"charging\":\"true\",\"request_id\":\"r-2\",\"sent_at\":\"2026-12-05T06:10:00Z\"}"), beat)
        assertArrayEquals(utf8(NumberReceiver.BEAT_PREFIX + "{\"battery_pct\":null,\"charging\":null,\"request_id\":\"r-2\",\"sent_at\":\"x\"}"), NumberReceiver.beatBytes(null, null, "r-2", "x"))
    }

    @Test
    fun nr3TheServersTimeForm() {
        assertEquals("2026-12-05T06:10:00Z", NumberReceiver.utc(java.time.Instant.parse("2026-12-05T06:10:00.999Z").toEpochMilli()))
        assertEquals("1970-01-01T00:00:00Z", NumberReceiver.utc(0))
    }

    @Test
    fun nr4WhatIsSentIsWhatIsSigned() {
        val args = NumberReceiver.beatArgs("41", null, id, "2026-12-05T06:10:00Z", "c2ln")!!
        assertEquals(mapOf("battery_pct" to "41", "charging" to null, "request_id" to id, "sent_at" to "2026-12-05T06:10:00Z", "signature" to "c2ln"), args)
        assertArrayEquals(NumberReceiver.beatBytes(args["battery_pct"], args["charging"], id, args["sent_at"]!!), NumberReceiver.beatBytes("41", null, id, "2026-12-05T06:10:00Z"))
        val sent = NumberReceiver.receiveArgs("+919876543210", "VERIFY ABCD2345", null, id, "c2ln")!!
        assertEquals(setOf("sender", "text", "received_at", "request_id", "signature"), sent.keys)
        assertNull(sent["received_at"])
        assertNull(NumberReceiver.beatArgs("41", null, "short", "x", "c2ln"))
        assertNull(NumberReceiver.receiveArgs("+91", "VERIFY ABCD2345", null, "bad id with spaces!!", "c2ln"))
        assertEquals("_-_8", NumberReceiver.signature(byteArrayOf(0xff.toByte(), 0xef.toByte(), 0xfc.toByte())))
    }

    @Test
    fun nr5TheChallengeReadStrictly() {
        val good = java.util.Base64.getEncoder().encodeToString(ByteArray(32) { it.toByte() })
        val read = NumberReceiver.challenge(mapOf("challenge" to good, "expires_in_s" to "600"))!!
        assertEquals(32, read.challenge.size)
        assertEquals(600L, read.expiresInS)
        assertNull(NumberReceiver.challenge(mapOf("challenge" to "not base64!", "expires_in_s" to "600")))
        assertNull(NumberReceiver.challenge(mapOf("challenge" to "AAAA", "expires_in_s" to "600")))
        assertNull(NumberReceiver.challenge(mapOf("challenge" to good, "expires_in_s" to "0")))
        assertNull(NumberReceiver.challenge(mapOf("challenge" to good)))
        assertNull(NumberReceiver.challenge(mapOf("expires_in_s" to "600")))
    }

    @Test
    fun nr6TheChain() {
        assertEquals(mapOf("chain" to "[\"AQI=\",\"Aw==\"]"), NumberReceiver.registerArgs(listOf(byteArrayOf(1, 2), byteArrayOf(3))))
        assertNull(NumberReceiver.registerArgs(emptyList()))
        assertNull(NumberReceiver.registerArgs(List(11) { byteArrayOf(1) }))
        assertNull(NumberReceiver.registerArgs(listOf(ByteArray(0))))
    }

    @Test
    fun nr7TheCheckInAnswer() {
        val fields = mapOf("ok" to "true", "every_s" to "300", "silent_after_s" to "900", "word" to "VERIFY", "state" to "testing")
        assertEquals(ReceiverBeat(300, 900, "VERIFY", "testing"), NumberReceiver.beat(fields))
        assertEquals("confirmed", NumberReceiver.beat(fields + ("state" to "confirmed"))!!.state)
        // P310: `keep_s` (the server's number_check_late_hours) is the waiting time; missing or out of range: 24 hours.
        assertEquals(NumberReceiver.KEEP_MS, NumberReceiver.beat(fields)!!.keepMs)
        assertEquals(7_200_000L, NumberReceiver.beat(fields + ("keep_s" to "7200"))!!.keepMs)
        for (wrong in listOf("0", "3599", "259201", "soon")) assertEquals(wrong, NumberReceiver.KEEP_MS, NumberReceiver.beat(fields + ("keep_s" to wrong))!!.keepMs)
        for (broken in listOf("ok" to "false", "every_s" to "0", "every_s" to "soon", "silent_after_s" to null, "word" to "", "word" to "VERIFY ", "state" to "Confirmed")) {
            assertNull(broken.toString(), NumberReceiver.beat(fields + broken))
        }
    }

    @Test
    fun nr8OnlyOurSmsIsHandedOver() {
        assertTrue(NumberReceiver.ours("VERIFY ABCD2345", "VERIFY"))
        assertTrue(NumberReceiver.ours("verify abcd2345 is your code", "VERIFY"))
        assertTrue(NumberReceiver.ours("VERIFY ABCD2345.", "VERIFY"))
        assertFalse(NumberReceiver.ours("VERIFY ABCD23456", "VERIFY")) // a ninth code letter
        assertFalse(NumberReceiver.ours("VERIFY ABCD234", "VERIFY"))
        assertFalse(NumberReceiver.ours("VERIFY ABCD234O", "VERIFY")) // O is not in the alphabet
        assertFalse(NumberReceiver.ours("VERIFY ABCD2341", "VERIFY")) // nor 1
        assertFalse(NumberReceiver.ours("VERIFY  ABCD2345", "VERIFY"))
        assertFalse(NumberReceiver.ours("Hi VERIFY ABCD2345", "VERIFY"))
        assertFalse(NumberReceiver.ours("VERİFY ABCD2345", "VERIFY")) // ASCII only, as the server's re.ASCII
        assertFalse(NumberReceiver.ours("VERIFY ABCD2345", ""))
        assertTrue(NumberReceiver.ours("VERIFY ABCD2345 " + "x".repeat(484), "VERIFY")) // 500
        assertFalse(NumberReceiver.ours("VERIFY ABCD2345 " + "x".repeat(485), "VERIFY")) // 501
        assertTrue(NumberReceiver.ours("VERIFY ABCD2345 " + "😀".repeat(484), "VERIFY")) // 500 as the server counts
    }

    @Test
    fun nr9EachRefusalItsWordsAndWhatHappensNext() {
        fun said(code: String, status: Int = 403) = NumberReceiver.refused(Reply.Answer(status, fields = mapOf("code" to code)))
        assertEquals(ReceiverNext.REGISTER, said("receiver_key_needed").next)
        assertEquals(ReceiverNext.REGISTER, said("receiver_signature_bad").next)
        assertEquals(ReceiverNext.REGISTER, said("challenge_expired", 417).next)
        assertEquals(ReceiverSaid(false, NumberReceiver.CLOCK, ReceiverNext.LATER), said("receiver_clock_wrong", 417))
        for (code in listOf("receiver_signature_needed", "receiver_key_unsupported", "receiver_key_not_attested", "request_id_needed")) {
            assertEquals(code, ReceiverNext.STOP, said(code, 417).next)
        }
        for (code in listOf("attestation_list_stale", "attestation_not_configured")) {
            assertTrue(code, said(code, 417).words.endsWith(NumberReceiver.LATER))
            assertEquals(ReceiverNext.LATER, said(code, 417).next)
        }
        assertEquals(ReceiverNext.REREAD, said("not_allowed").next)
        assertEquals(ReceiverNext.REREAD, said("not_signed_in", 401).next)
        assertEquals(ReceiverNext.REREAD, said("send_only").next)
        assertEquals(ReceiverNext.LATER, NumberReceiver.refused(Reply.NoConnection("timeout")).next)
        assertEquals(ReceiverNext.LATER, NumberReceiver.refused(Reply.Answer(502)).next)
        assertEquals(ReceiverNext.STOP, NumberReceiver.refused(Reply.Unsafe("pin")).next)
        assertEquals(ReceiverNext.LATER, NumberReceiver.refused(Reply.Unsafe("expired", clock = true)).next)
        // Every sentence is plain: no code in it.
        for (code in listOf("receiver_key_needed", "receiver_clock_wrong", "receiver_key_not_attested", "attestation_list_stale")) {
            assertNotNull(said(code).words)
            assertFalse(said(code).words.contains('_'))
        }
    }

    @Test
    fun nr10OnlyOurMessageIsKeptExactly() {
        val one = NumberReceiver.heard("+919876543210", listOf("VERIFY ABCD", "2345 is your code"), "VERIFY", 0, id)!!
        assertEquals(Heard("+919876543210", "VERIFY ABCD2345 is your code", "1970-01-01T00:00:00Z", id, 0), one)
        assertNull(NumberReceiver.heard("+91", listOf("Your bank: verify ABCD2345"), "VERIFY", 0, id))
        assertNull(NumberReceiver.heard(null, listOf("VERIFY ABCD2345"), "VERIFY", 0, id))
        assertNull(NumberReceiver.heard("", listOf("VERIFY ABCD2345"), "VERIFY", 0, id))
        assertNull(NumberReceiver.heard("+91", emptyList(), "VERIFY", 0, id))
        assertNull(NumberReceiver.heard("+91", listOf("VERIFY ABCD2345", null), "VERIFY", 0, id))
        assertNull(NumberReceiver.heard("+91", listOf("VERIFY ABCD2345"), "VERIFY", 0, "bad id"))
    }

    @Test
    fun nr11AtMostTwentyNoneOlderThanADay() {
        fun at(ms: Long) = Heard("+91", "VERIFY ABCD2345", NumberReceiver.utc(ms), "req-$ms-000000000000", ms)
        val many = (1L..21L).fold(emptyList<Heard>()) { kept, n -> NumberReceiver.keep(kept, at(n), 100) }
        assertEquals(20, many.size)
        assertEquals(2L, many.first().heardMs) // the oldest went
        assertEquals(listOf(5L, 9L), NumberReceiver.keep(listOf(at(9)), at(5), 100).map { it.heardMs })
        assertTrue(NumberReceiver.keep(listOf(at(0)), null, NumberReceiver.KEEP_MS).isEmpty())
        assertEquals(1, NumberReceiver.keep(listOf(at(1)), null, NumberReceiver.KEEP_MS).size)
        assertTrue(NumberReceiver.keep(listOf(at(1)), null, 7_200_001, keepMs = 7_200_000).isEmpty()) // P310: the server's keep_s
        // The clock is behind the time the messages were heard (a restart, a clock set back): every one is kept.
        assertEquals(listOf(50L, 60L), NumberReceiver.keep(listOf(at(50), at(60)), null, 10).map { it.heardMs })
    }

    @Test
    fun nr12WhatEachAnswerMeansForTheMessage() {
        fun code(c: String, status: Int = 417) = Reply.Answer(status, fields = mapOf("code" to c))
        assertEquals(Handed.SENT, NumberReceiver.handed(Reply.Answer(200, fields = mapOf("ok" to "true", "request_id" to id))))
        assertEquals(Handed.KEEP, NumberReceiver.handed(Reply.Answer(200)))
        for (reply in listOf(Reply.NoConnection("timeout"), Reply.Unsafe("pin"), Reply.Answer(502), Reply.Answer(429), code("in_progress", 409), Reply.Answer(408))) {
            assertEquals(reply.toString(), Handed.KEEP, NumberReceiver.handed(reply))
        }
        assertEquals(Handed.REGISTER, NumberReceiver.handed(code("receiver_key_needed", 403)))
        assertEquals(Handed.REGISTER, NumberReceiver.handed(code("receiver_signature_bad", 403)))
        assertEquals(Handed.STOP, NumberReceiver.handed(code("not_allowed", 403)))
        assertEquals(Handed.STOP, NumberReceiver.handed(Reply.Answer(401)))
        for (c in listOf("receiver_signature_needed", "request_id_mismatch", "request_id_needed")) assertEquals(c, Handed.DROP, NumberReceiver.handed(code(c)))
    }

    @Test
    fun nr13OnlyTheCount() {
        assertNull(NumberReceiver.waitingWords(0))
        assertEquals("1 message waits to be handed over.", NumberReceiver.waitingWords(1))
        assertEquals("3 messages wait to be handed over.", NumberReceiver.waitingWords(3))
    }
}
