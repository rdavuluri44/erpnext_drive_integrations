package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** R8: team requests, one test per row of the path table in core `TeamDecisions` (made-up names only). */
class TeamDecisionsTest {
    private val row: Map<String, Any?> = mapOf(
        "name" to "FTR-1", "site" to "S1", "employee" to "EMP-1", "employee_name" to "Worker One", "department" to "Civil", "kind" to "Change",
        "new_department" to null, "current_supervisor" to "old@example.com", "current_supervisor_name" to "Old Lead", "current_supervisor_role_word" to "Supervisor",
        "new_supervisor" to "new@example.com", "new_supervisor_name" to "New Lead", "new_supervisor_role_word" to "Engineer", "machine_required" to 0,
        "state" to "Pending", "remarks" to "Moves to the east block.", "requested_by" to "hr@example.com", "requested_by_name" to "Hema", "requested_by_role_word" to "HR Exec",
        "requested_at" to "2026-12-13 09:30:00", "revision" to 3, "version" to 3, "can_decide" to true,
    )

    private fun one(vararg change: Pair<String, Any?>) = TeamDecisions.rows(listOf(row + change))!!.single()

    private fun result(outcome: Outcome, sentence: String = "server words", kept: Boolean = false) = SaveResult(outcome, sentence, Trace("", "", 0, emptyList()), kept = kept)

    @Test
    fun t1_theRowIsRead_namesOnlyNeverUserIds() {
        val r = one()
        assertEquals("FTR-1", r.name)
        assertEquals("Worker One", r.employeeName)
        assertTrue(r.change)
        assertEquals("Old Lead (Supervisor)", r.currentLead)
        assertEquals("New Lead (Engineer)", r.newLead)
        assertEquals("Hema (HR Exec)", r.requestedBy)
        assertEquals(LocalDateTime.of(2026, 12, 13, 9, 30), r.requestedAt)
        assertEquals("3", r.version)
        assertTrue(r.canDecide)
        assertFalse(one("kind" to "Setup").change)
        assertNull("a mail address is no name", one("new_supervisor_name" to "new@example.com").newLead)
        assertFalse(TeamDecisions.lines(r, "Site A").any { '@' in it })
    }

    @Test
    fun t2_aDamagedRowMakesTheListUnreadable() {
        assertNull(TeamDecisions.rows("not a list"))
        assertNull(TeamDecisions.rows(listOf("x")))
        for (bad in listOf("name" to null, "employee" to null, "kind" to "Move", "can_decide" to "maybe", "machine_required" to "x", "new_supervisor_name" to 3, "requested_at" to "yesterday", "site" to 4)) {
            assertNull(bad.toString(), TeamDecisions.rows(listOf(row + bad)))
        }
        assertEquals(emptyList<PendingTeamRequest>(), TeamDecisions.rows(emptyList<Any>()))
    }

    @Test
    fun t3_inboxListsOnlyWhatThisPersonDecides_once() {
        val rows = TeamDecisions.rows(listOf(row, row + ("name" to "FTR-2") + ("can_decide" to false)))!!
        val team = TeamDecisions.waiting(rows)
        assertEquals(listOf("FTR-1"), team.map { it.name })
        assertEquals(TeamDecisions.DOCTYPE, team.single().doctype)
        assertEquals(TeamDecisions.HEADING, Approvals.heading(team.single()))
        assertTrue(Approvals.signedHere(team.single()))
        val other = WaitingItem("a".repeat(32), "approval", About.ATTENDANCE, Approvals.ATTENDANCE, "FAE-1", LocalDateTime.of(2026, 12, 13, 8, 0), null)
        val merged = TeamDecisions.merge(listOf(other), team)
        assertEquals(listOf("FAE-1", "FTR-1"), merged.map { it.name })
        // A server that lists it in `waiting` one day: listed once.
        val listed = other.copy(doctype = TeamDecisions.DOCTYPE, name = "FTR-1")
        assertEquals(1, TeamDecisions.merge(listOf(listed), team).size)
    }

    @Test
    fun t4_theWordsWhenNothingIsMineAreNeverTheWeb() {
        assertFalse(Regex("web|computer").containsMatchIn(TeamDecisions.NOTHING_FOR_YOU))
        assertFalse(Regex("web|computer").containsMatchIn(TeamDecisions.GONE))
        assertEquals("Team change to decide", TeamDecisions.heading(one()))
        assertEquals("First team to decide", TeamDecisions.heading(one("kind" to "Setup")))
        assertTrue("No team yet." in TeamDecisions.lines(one("kind" to "Setup"), null))
        assertTrue("Now in the team of: Old Lead (Supervisor)" in TeamDecisions.lines(one(), "Site A"))
    }

    @Test
    fun t5_theFingerprintQuestionSaysWhatIsSigned() {
        assertEquals("Approve team change: Worker One, Site A, new team lead New Lead (Engineer)", TeamDecisions.question(true, one(), "Site A", ""))
        assertEquals("Reject first team: Worker One, Site A, new team lead New Lead (Engineer). Remark: Not this lead.", TeamDecisions.question(false, one("kind" to "Setup"), "Site A", "Not this lead."))
        assertEquals("hidden characters go", "Approve team change: Worker One, new team lead New Lead (Engineer)", TeamDecisions.question(true, one("employee_name" to "Worker​‮One"), null, ""))
    }

    @Test
    fun t6_theFieldsSent() {
        assertEquals(mapOf("name" to "FTR-1", "decision" to "Approve", "version" to "3", "request_id" to "r1"), TeamDecisions.args(true, one(), "  ", "r1"))
        assertEquals(mapOf("name" to "FTR-1", "decision" to "Reject", "version" to "3", "request_id" to "r1", "remarks" to "No."), TeamDecisions.args(false, one(), " No. ", "r1"))
        assertNull("no version: nothing is sent", TeamDecisions.args(true, one("version" to null, "revision" to null), "", "r1"))
        assertEquals("revision when no version", "3", one("version" to null).version)
        assertTrue(SignedDecision.signs(TeamDecisions.DECIDE))
        assertEquals(TeamDecisions.idKey(true, one(), "x"), TeamDecisions.idKey(true, one(), " x "))
        assertFalse(TeamDecisions.idKey(true, one(), "") == TeamDecisions.idKey(false, one(), ""))
    }

    @Test
    fun t7_aRemarkOverTheLimitIsNotSent() {
        assertNull(TeamDecisions.remarkProblem("x".repeat(Attendance.MAX_REMARKS)))
        assertEquals("At most 2,000 characters.", TeamDecisions.remarkProblem("x".repeat(Attendance.MAX_REMARKS + 1)))
    }

    @Test
    fun t9_onlyFrappesOwnNoSuchCallMeansNone() {
        assertTrue(TeamDecisions.noCall(Reply.Answer(417, "Failed to get method for command x", frappe = true)))
        assertTrue(TeamDecisions.noCall(Reply.Answer(404, "Not found", frappe = true)))
        assertFalse("a bare 404", TeamDecisions.noCall(Reply.Answer(404)))
        assertFalse("a 403", TeamDecisions.noCall(Reply.Answer(403, frappe = true)))
        assertFalse("a 417 with a code", TeamDecisions.noCall(Reply.Answer(417, "Failed to get method", fields = mapOf("code" to "x"), frappe = true)))
        assertFalse("another 417", TeamDecisions.noCall(Reply.Answer(417, "Something else", frappe = true)))
    }

    @Test
    fun t10_aFullAnswerSaysMoreMayWait() {
        assertTrue(TeamDecisions.mayHaveMore(List(TeamDecisions.MOST) { one() }))
        assertFalse(TeamDecisions.mayHaveMore(List(TeamDecisions.MOST - 1) { one() }))
        assertFalse(Regex("web|computer").containsMatchIn(TeamDecisions.MORE_WAIT))
    }

    @Test
    fun t11_changedAgainOnTheSameVersionMeansTheTeamMoved() {
        val first = TeamDecisions.said(true, result(Outcome.REFUSED), "changed")
        assertTrue(first.lookAgain)
        val again = TeamDecisions.said(true, result(Outcome.REFUSED), "changed", changedBefore = true)
        assertEquals(TeamDecisions.TEAM_MOVED, again.sentence)
        assertTrue(again.reread && !again.lookAgain)
    }

    @Test
    fun s3_theTeamRulesAtTheDecisionInTheirOwnWords_thenReadAgain() {
        val seen = HashSet<String>()
        for (code in listOf("already_assigned", "no_team", "supervisor_needed", "no_department", "same_team")) {
            val said = TeamDecisions.said(true, result(Outcome.REFUSED), code)
            assertTrue(code, said.reread && !said.done && "server words" !in said.sentence && said.sentence.endsWith("Read it again."))
            assertTrue(code, seen.add(said.sentence))
        }
    }

    @Test
    fun t8_eachAnswerInPlainWords() {
        assertTrue(TeamDecisions.said(true, result(Outcome.SAVED), null).done)
        assertEquals("Rejected. Nothing changes for the worker; the person who asked is told.", TeamDecisions.said(false, result(Outcome.SAVED), null).sentence)
        val kept = TeamDecisions.said(true, result(Outcome.NO_CONNECTION, SignedDecision.KEPT, kept = true), null)
        assertTrue(kept.kept && kept.keepId)
        assertTrue(TeamDecisions.said(true, result(Outcome.REFUSED), "changed").lookAgain)
        assertTrue(TeamDecisions.said(true, result(Outcome.REFUSED), "version_needed").lookAgain)
        assertTrue(TeamDecisions.said(true, result(Outcome.REFUSED), "already_decided").reread)
        assertTrue(TeamDecisions.said(true, result(Outcome.REFUSED), "not_found").reread)
        for (code in listOf("own_request", "not_allowed", "other_department", "employee_inactive")) {
            val said = TeamDecisions.said(true, result(Outcome.REFUSED), code)
            assertFalse(code, said.done)
            assertFalse(code, "server words" in said.sentence)
        }
        assertTrue("a lost answer keeps the ID", TeamDecisions.said(true, result(Outcome.NO_CONNECTION, "No connection."), null).keepId)
        assertEquals(OtherApprovals.PHONE_ONLY, TeamDecisions.said(true, result(Outcome.REFUSED), "phone_only").sentence)
    }
}
