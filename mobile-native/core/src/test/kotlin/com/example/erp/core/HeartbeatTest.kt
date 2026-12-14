package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of `Heartbeat`'s path table. */
class HeartbeatTest {
    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = mapOf(*fields))

    @Test
    fun h1NotSentWithoutTheRuleTheKeyPhoneOrASignIn() {
        assertFalse(AppSettings.DEFAULTS.sameNetworkRule)
        assertFalse(Heartbeat.sends(ruleOn = false, keyPhone = true, signedIn = true))
        assertFalse(Heartbeat.sends(ruleOn = true, keyPhone = false, signedIn = true))
        assertFalse(Heartbeat.sends(ruleOn = true, keyPhone = true, signedIn = false))
    }

    @Test
    fun h2SentWithNoFields() {
        assertTrue(Heartbeat.sends(ruleOn = true, keyPhone = true, signedIn = true))
        assertEquals(emptyMap<String, String?>(), Heartbeat.ARGS)
        assertTrue(Heartbeat.CALL.endsWith(".phone_heartbeat"))
    }

    @Test
    fun h3TheServersMinutes() {
        assertEquals(Beat(false, 20), Heartbeat.after(ok("rule_on" to "true", "check_minutes" to "20", "ended" to "0"), 15))
        assertEquals(30, Heartbeat.after(ok("check_minutes" to "30"), 15).minutes)
        assertEquals(15, Heartbeat.after(ok("check_minutes" to "15"), 25).minutes)
    }

    @Test
    fun h4TheSettingsMinutesWhenTheAnswerHasNone() {
        for (bad in listOf(null, "", "14", "31", "20.5", "-20", "twenty", "9999999")) {
            assertEquals("$bad", Beat(false, 25), Heartbeat.after(ok("rule_on" to "true", "check_minutes" to bad), 25))
        }
    }

    @Test
    fun h5PhoneOnlyAndNetworkNeededStop() {
        for (code in listOf("phone_only", "network_needed")) {
            assertTrue(code, Heartbeat.after(Reply.Answer(403, "Only your phone sends this.", mapOf("code" to code)), 15).stop)
        }
    }

    @Test
    fun h6RuleOffStops() {
        assertTrue(Heartbeat.after(ok("rule_on" to "false", "check_minutes" to "15", "ended" to "0"), 15).stop)
        assertTrue(Heartbeat.after(ok("rule_on" to "0"), 15).stop)
        assertFalse(Heartbeat.after(ok("rule_on" to "true"), 15).stop)
    }

    @Test
    fun h7EndedGivesOneQuietLine() {
        assertEquals(3, Heartbeat.after(ok("rule_on" to "true", "ended" to "3"), 15).ended)
        assertEquals(0, Heartbeat.after(ok("rule_on" to "true", "ended" to "x"), 15).ended)
        assertEquals(0, Heartbeat.after(ok("rule_on" to "true"), 15).ended)
        assertEquals("Signed out 3 other devices: they were not on this phone's network.", Heartbeat.endedLine(3))
        assertEquals("Signed out 1 other device: it was not on this phone's network.", Heartbeat.endedLine(1))
        assertNull(Heartbeat.endedLine(0))
    }

    @Test
    fun h8OtherTroubleKeepsGoingQuietly() {
        // No connection, or a 5xx (it may have reached the server; harmless to repeat): not counted for the spacing.
        assertEquals(Beat(false, 15, reached = false), Heartbeat.after(Reply.NoConnection("no signal"), 15))
        assertEquals(Beat(false, 15, reached = false), Heartbeat.after(Reply.Answer(500), 15))
        assertEquals(Beat(false, 15, reached = false), Heartbeat.after(Reply.Answer(503), 15))
        // Reached it: counted.
        assertEquals(Beat(false, 15), Heartbeat.after(Reply.Answer(401), 15))
        assertEquals(Beat(false, 15), Heartbeat.after(Reply.Answer(417, "No.", mapOf("code" to "key_suspended")), 15))
    }
}
