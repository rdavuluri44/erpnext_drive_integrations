package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in TeamRequests.kt (TR rows). Made-up people and sites only. */
class TeamRequestsTest {
    private fun site(name: String, may: Boolean) = TeamSite(name, name, false, false, false, emptyList(), null, emptyList(),
        supervisors = mapOf("lead-a@example.com" to "Lead A", "lead-b@example.com" to "Lead B"), mayRequestTeam = may)

    @Test
    fun tr1Who() {
        assertEquals(listOf("Site A"), TeamRequests.sites(listOf(site("Site A", true), site("Site B", false))).map { it.name })
        assertTrue(TeamRequests.sites(listOf(site("Site B", false))).isEmpty())
    }

    @Test
    fun tr2WorkersWithoutATeam() {
        val read = TeamRequests.unassigned(listOf(
            mapOf("name" to "EMP-1", "employee_name" to "Worker One", "designation" to "Helper", "department" to "Civil", "team_request_pending" to false),
            mapOf("name" to "EMP-2", "employee_name" to "Worker Two", "team_request_pending" to 1),
        ))!!
        assertEquals(LooseWorker("EMP-1", "Worker One", "Helper", "Civil", false), read[0])
        assertTrue(read[1].pending)
        assertNull(TeamRequests.unassigned(listOf(mapOf("name" to "EMP-3"))))
        assertNull(TeamRequests.unassigned("[]"))
    }

    @Test
    fun tr3WaitingRequests() {
        val change = mapOf("name" to "FTR-1", "kind" to "Change", "employee" to "EMP-1", "employee_name" to "Worker One", "site" to "Site A",
            "current_supervisor" to "lead-a@example.com", "current_supervisor_name" to "Lead A", "new_supervisor" to "lead-b@example.com",
            "new_supervisor_name" to "Lead B", "state" to "Pending", "requested_at" to "2026-12-12 09:30:00", "machine_required" to 0, "can_decide" to false)
        val read = TeamDecisions.rows(listOf(change, change + mapOf("kind" to "Setup", "new_supervisor_name" to null)))!!
        assertEquals("From Lead A to Lead B.", TeamRequests.line(read[0]))
        assertEquals("First team, with a new lead.", TeamRequests.line(read[1]))
        assertFalse("never a user ID", TeamRequests.line(read[0]).contains("@"))
        assertEquals(java.time.LocalDateTime.of(2026, 12, 12, 9, 30), read[0].requestedAt)
        assertNull(TeamDecisions.rows(listOf(change + ("kind" to "Move"))))
        assertNull(TeamDecisions.rows(listOf(change - "employee")))
        assertNull(TeamDecisions.rows(listOf(change + ("requested_at" to "yesterday"))))
    }

    @Test
    fun tr4TheNewLead() {
        assertEquals(listOf("lead-b@example.com" to "Lead B"), TeamRequests.leads(site("Site A", true), "lead-a@example.com"))
        assertEquals(2, TeamRequests.leads(site("Site A", true), null).size)
    }

    @Test
    fun tr5WhatIsSent() {
        val args = TeamRequests.args("Site A", "lead-b@example.com", "EMP-1", "  New hire ", "R1")!!
        assertEquals(setOf("payload"), args.keys)
        assertEquals("""{"site":"Site A","supervisor":"lead-b@example.com","employee":"EMP-1","remarks":"New hire","request_id":"R1"}""", args["payload"])
        assertNull(TeamRequests.args("Site A", null, "EMP-1", "", "R1"))
        assertEquals(TeamRequests.NO_LEAD, TeamRequests.problem(null, ""))
        assertEquals(TeamRequests.REMARKS_TOO_LONG, TeamRequests.problem("lead", "x".repeat(2001)))
        assertNull(TeamRequests.problem("lead", "😀".repeat(2000)))
        assertEquals(TeamRequests.key("S", "L", "E", "a"), TeamRequests.key("S", "L", "E", " a "))
        assertFalse(TeamRequests.key("S", "L", "E", "a") == TeamRequests.key("S", "M", "E", "a"))
    }

    @Test
    fun tr6Answers() {
        for (code in listOf("not_allowed", "request_pending", "other_department", "no_department", "same_team", "supervisor_needed", "other_site",
            "company_mismatch", "site_disabled", "selection_size", "employee_inactive", "remarks_too_long")) {
            val words = TeamRequests.refusal(code)
            assertTrue(code, words != null && !words.contains("web") && !words.contains("computer"))
        }
        assertNull(TeamRequests.refusal("something_new"))
    }

    /** TR7: kept in the outbox (C58): a lasting refusal told in these words; an unknown code waits. */
    @Test
    fun tr7KeptAndToldInItsOwnWords() {
        assertTrue(Outbox.keeps(TeamRequests.REQUEST))
        assertTrue(Outbox.lasting(TeamRequests.REQUEST, "other_department"))
        assertFalse(Outbox.lasting(TeamRequests.REQUEST, "something_new"))
        assertEquals(TeamRequests.refusal("same_team"), Outbox.refusalWords(TeamRequests.REQUEST, "same_team", "x"))
        assertEquals("x", Outbox.refusalWords(TeamRequests.REQUEST, null, "x"))
        assertFalse(TeamRequests.KEPT.contains("Try again"))
    }
}
