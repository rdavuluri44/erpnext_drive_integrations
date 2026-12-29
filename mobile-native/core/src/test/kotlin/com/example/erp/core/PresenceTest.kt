package com.example.erp.core

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Presence.kt, named by the row; rows shaped as `presence.incidents` makes them. */
class PresenceTest {
    private fun row(vararg more: Pair<String, Any?>) = mapOf(
        "name" to "PI-1", "user" to "worker@example.com", "employee" to "EMP-W", "site" to "Site A", "day" to "2026-12-02",
        "why" to "absent", "state" to "Open", "suspended" to 0, "actions" to 3, "decided_by" to null, "decided_at" to null,
        "decision_reason" to null, "version" to "2026-12-02 10:00:00.123456",
    ) + more

    private fun one(vararg more: Pair<String, Any?>) = Presence.incidents(listOf(row(*more)))!!.single()

    @Test
    fun pi1TheList() {
        val read = one()
        assertEquals("PI-1", read.name)
        assertEquals(LocalDate.of(2026, 12, 2), read.day)
        assertEquals(IncidentState.OPEN, read.state)
        // Never "today": the day itself.
        assertEquals("Absent on 02-Dec-26", Presence.whyWords(read))
        assertEquals("On leave on 02-Dec-26", Presence.whyWords(one("why" to "on_leave")))
        assertEquals("Away", Presence.whyWords(one("why" to null, "day" to null)))
        // The name and the site's label when the server sends them; else the Employee ID and the site, never the mail address.
        assertEquals("EMP-W", read.person)
        assertEquals("Site A", read.place)
        assertEquals("Worker One", one("employee_name" to "Worker One").person)
        assertEquals("North gate", one("site_label" to "North gate").place)
        assertEquals("Employee without an ID", one("employee" to null).person)
        assertEquals(IncidentState.UNKNOWN, one("state" to "Pending").state)
        assertEquals(emptyList<Incident>(), Presence.incidents(emptyList<Any>()))
        for (key in listOf("name", "user", "state", "version")) assertNull(key, Presence.incidents(listOf(row() - key)))
        assertNull(Presence.incidents(listOf(row("day" to "today"))))
        assertNull(Presence.incidents("[]"))
        assertNull(Presence.incidents(listOf("PI-1")))
    }

    @Test
    fun pi2WhoMayDecide() {
        assertEquals(listOf(IncidentDecision.SUSPEND, IncidentDecision.CLEAR), Presence.decisions(one(), "hr@example.com"))
        // Never the person it concerns, and never nobody.
        assertEquals(emptyList<IncidentDecision>(), Presence.decisions(one(), "worker@example.com"))
        assertEquals(emptyList<IncidentDecision>(), Presence.decisions(one(), null))
        assertNull(Presence.args(one(), IncidentDecision.CLEAR, "Worked from home, agreed by phone.", "worker@example.com", "r".repeat(20)))
    }

    @Test
    fun pi3WhichDecision() {
        assertEquals(listOf(IncidentDecision.LIFT), Presence.decisions(one("state" to "Suspended"), "hr@example.com"))
        for (state in listOf("Cleared", "Lifted", "Pending")) assertEquals(state, emptyList<IncidentDecision>(), Presence.decisions(one("state" to state), "hr@example.com"))
    }

    @Test
    fun pi4TheReason() {
        assertNull(Presence.reasonProblem("Fine."))
        assertNull(Presence.reasonProblem("x".repeat(1000)))
        assertNotNull(Presence.reasonProblem("Fine"))
        assertNotNull(Presence.reasonProblem("   ok   "))
        assertNotNull(Presence.reasonProblem("x".repeat(1001)))
        // N19: five VISIBLE characters: spaces, zero-width and control characters do not count; the one sentence, typed or refused.
        assertEquals(3, Presence.visible("a b c"))
        assertEquals(0, Presence.visible("     "))
        assertEquals(4, Presence.visible("ab\u200Bcd"))
        assertEquals(5, Presence.visible("abcde"))
        assertEquals(4, Presence.visible("ab\u0007c\td\n"))
        assertNull(Presence.reasonProblem("abcde"))
        // Indian scripts count as visible characters (a "letters only" rule must never break them): Telugu and Hindi words pass.
        assertTrue(Presence.visible("\u0c28\u0c2e\u0c38\u0c4d\u0c15\u0c3e\u0c30\u0c02") >= 5)
        assertNull(Presence.reasonProblem("\u0c28\u0c2e\u0c38\u0c4d\u0c15\u0c3e\u0c30\u0c02"))
        assertNull(Presence.reasonProblem("\u0928\u092e\u0938\u094d\u0924\u0947"))
        assertEquals(Presence.REASON_SHORT, Presence.reasonProblem("a b c d"))
        assertEquals(Presence.REASON_SHORT, Presence.reasonProblem("ab\u200Bcd\u200B\u200B"))
        assertEquals(Presence.REASON_SHORT, Presence.reasonProblem("\u200B".repeat(10)))
        assertEquals("Give a reason of at least five characters, not counting spaces.", Presence.REASON_SHORT)
        assertEquals(Presence.REASON_SHORT, Presence.refusal("reason_needed"))
        // Counted as the server counts: an emoji (two chars here) is one character, and is never cut in half.
        val emoji = "\uD83D\uDE00"
        assertNotNull(Presence.reasonProblem(emoji.repeat(4)))
        assertNull(Presence.reasonProblem(emoji.repeat(5)))
        assertNull(Presence.reasonProblem(emoji.repeat(1000)))
        assertNotNull(Presence.reasonProblem(emoji.repeat(1001)))
        assertEquals(emoji.repeat(1001), Presence.limit(emoji.repeat(1002) + "x"))
        assertEquals("abc", Presence.limit("abc"))
    }

    @Test
    fun pi5WhatIsSent() {
        val id = "0123456789abcdef0123"
        assertEquals(
            mapOf("name" to "PI-1", "decision" to "Suspend", "reason" to "Signed in while absent.", "version" to "2026-12-02 10:00:00.123456", "request_id" to id),
            Presence.args(one(), IncidentDecision.SUSPEND, "  Signed in while absent. ", "hr@example.com", id),
        )
        assertTrue("SD11: the revision shown is in the signed body", "\"version\":\"2026-12-02 10:00:00.123456\"" in SignedDecision.body(Presence.args(one(), IncidentDecision.SUSPEND, "Signed in while absent.", "hr@example.com", id)!!))
        assertNull(Presence.args(one(), IncidentDecision.LIFT, "Signed in while absent.", "hr@example.com", id))
        assertNull(Presence.args(one(), IncidentDecision.CLEAR, "ok", "hr@example.com", id))
        assertEquals(Presence.idKey(one(), IncidentDecision.CLEAR, "Agreed. "), Presence.idKey(one(), IncidentDecision.CLEAR, "Agreed."))
        // Another reason is another request.
        assertNotEquals(Presence.idKey(one(), IncidentDecision.CLEAR, "Agreed."), Presence.idKey(one(), IncidentDecision.CLEAR, "Agreed by phone."))
    }

    @Test
    fun pi5AnotherDecisionOrVersionIsAnotherRequest() {
        val key = Presence.idKey(one(), IncidentDecision.CLEAR, "Agreed.")
        assertNotEquals(key, Presence.idKey(one(), IncidentDecision.SUSPEND, "Agreed."))
        assertNotEquals(key, Presence.idKey(one().copy(version = "2026-12-02 11:00:00.000000"), IncidentDecision.CLEAR, "Agreed."))
    }

    @Test
    fun pi6Refusals() {
        for (code in listOf("decision_invalid", "reason_needed", "not_found", "not_allowed", "changed", "decided", "signin_service_error", "phone_only", "no_check_in", "away_today", "key_suspended", "apple_pay_limit")) {
            assertNotNull(code, Presence.refusal(code))
        }
        assertEquals("Only HR decides this.", Presence.refusal("not_allowed"))
        assertEquals("Your sign-in key is suspended. HR will contact you.", Presence.refusal("key_suspended"))
        assertEquals(Requests.sentence("request_id_used"), Presence.refusal("request_id_used"))
        for (code in listOf("changed", "decided", "not_found")) assertTrue(code, Presence.stale(code))
        for (code in listOf("phone_only", "reason_needed", null)) assertFalse(code, Presence.stale(code))
    }
}
