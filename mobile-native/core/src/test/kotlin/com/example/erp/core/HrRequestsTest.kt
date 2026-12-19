package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/** One test per row of the path table in HrRequests.kt, named by its number. */
class HrRequestsTest {
    private val today = LocalDate.of(2026, 12, 14)
    private val reason = "Asked at the office"

    private fun row(kind: HrKind, docstatus: Any?, vararg extra: Pair<String, Any?>): Map<String, Any?> = mapOf(
        "name" to "R-1", "employee" to "EMP-1", "employee_name" to "Ravi", kind.first to "2026-12-06", kind.last to "2026-12-07",
        "docstatus" to docstatus, "modified" to "2026-12-10 10:00:00", "owner" to "hr@x",
        "leave_type" to "Comp Off", "reason" to "On Duty", "shift_type" to "Night",
    ) + extra

    @Test
    fun hq1_onlyAServerWithTheCallsOrANewerOne() {
        assertTrue(HrRequests.server("fedeecfdd66f") && "fedeecfdd66f" in SignIn.KNOWN_CONTRACTS)
        assertTrue(HrRequests.server("ca564738c547") && "ca564738c547" in SignIn.KNOWN_CONTRACTS)  // no_employee (17 Dec)
        // The owner's main after #407 (P284): known, with #383's HR writes, without HR's requests for other people.
        assertTrue("4eb884e227ec" in SignIn.KNOWN_CONTRACTS && HrWrites.server("4eb884e227ec"))
        assertFalse(HrRequests.server("4eb884e227ec"))
        for (served in listOf(AdminPhone.server("ca564738c547"), LeaveSend.served("ca564738c547"), BoundaryWalk.takesSeq("ca564738c547"), Zones.zonesServer("ca564738c547"), HrWrites.server("ca564738c547"))) assertTrue(served)
        assertTrue(HrRequests.server("ffffffffffff"))
        assertFalse(HrRequests.server("215c6c8cbc7d"))
        assertFalse(HrRequests.server(null))
        // The new contract keeps everything of the main it is built on.
        for (served in listOf(AdminPhone.server("fedeecfdd66f"), LeaveSend.served("fedeecfdd66f"), BoundaryWalk.takesSeq("fedeecfdd66f"), Zones.zonesServer("fedeecfdd66f"))) assertTrue(served)
        // P291 (the approver's role): hr_request_outcome also answers a holder of the role Request Approver; additive.
        val p291 = "0fa4b2bb04ff"
        assertTrue(HrRequests.server(p291) && HrWrites.server(p291) && p291 in SignIn.KNOWN_CONTRACTS && p291 in LeaveSend.CONTRACTS)
        for (served in listOf(AdminPhone.server(p291), LeaveSend.served(p291), BoundaryWalk.takesSeq(p291), Zones.zonesServer(p291))) assertTrue(served)
    }

    @Test
    fun hq2_everyWriteIsSignedAndNeverQueuedAsASave() {
        for (method in HrRequests.CHANGES) {
            assertTrue(method, SignedDecision.signs(method) && SignedDecision.resends(method))
            assertEquals(method, SendClass.NEVER, Outbox.classOf(method))
        }
        assertEquals(listOf("C66", "C67", "C68"), Outbox.ROUTES.filter { it.method in HrRequests.CHANGES }.map { it.row })
    }

    @Test
    fun hq3_aDayOffForHolidayWork() {
        val form = HrRequestForm(HrKind.COMP_OFF, "Comp Off", LocalDate.of(2026, 12, 6), LocalDate.of(2026, 12, 7), halfDay = true, halfDayDate = LocalDate.of(2026, 12, 7))
        val args = HrRequests.makeArgs("EMP-1", form, "  $reason ", today)!!
        assertEquals("Compensatory Leave Request", args["doctype"])
        assertEquals("""{"leave_type":"Comp Off","work_from_date":"2026-12-06","work_end_date":"2026-12-07","half_day":1,"half_day_date":"2026-12-07"}""", args["payload"])
        assertEquals(reason, args["reason"])
        assertEquals("Choose the kind of leave.", HrRequests.problem(form.copy(choice = null), reason, today))
        assertEquals("Days in the future cannot be asked for here.", HrRequests.problem(form.copy(to = today.plusDays(1)), reason, today))
        assertEquals("The last day is before the first day.", HrRequests.problem(form.copy(to = LocalDate.of(2026, 12, 5)), reason, today))
        assertNotNull(HrRequests.problem(form.copy(halfDayDate = LocalDate.of(2026, 12, 9)), reason, today))
        assertEquals(Presence.REASON_SHORT, HrRequests.problem(form, "abc", today))
        assertNull(HrRequests.makeArgs("EMP-1", form, "abc", today))
    }

    @Test
    fun hq4_onDutyOrWorkFromHome() {
        val form = HrRequestForm(HrKind.ATTENDANCE, HrRequests.ON_DUTY, today, today)
        assertEquals("""{"kind":"On Duty","from_date":"2026-12-14","to_date":"2026-12-14","half_day":0}""", HrRequests.makeArgs("EMP-1", form, reason, today)!!["payload"])
        assertEquals("Choose On duty or Work from home.", HrRequests.problem(form.copy(choice = "Holiday"), reason, today))
        assertEquals("Choose On duty or Work from home.", HrRequests.problem(form.copy(choice = null), reason, today))
        assertNotNull(HrRequests.problem(form.copy(to = today.plusDays(1)), reason, today))
        assertNull(HrRequests.problem(form.copy(choice = HrRequests.WFH), reason, today))
    }

    @Test
    fun hq5_aShiftWithOrWithoutALastDay() {
        val form = HrRequestForm(HrKind.SHIFT, "Night", today.plusDays(30), null)
        assertEquals("""{"shift_type":"Night","start_date":"2027-01-13"}""", HrRequests.makeArgs("EMP-1", form, reason, today)!!["payload"])
        assertEquals("""{"shift_type":"Night","start_date":"2027-01-13","end_date":"2027-01-20"}""", HrRequests.makeArgs("EMP-1", form.copy(to = today.plusDays(37)), reason, today)!!["payload"])
        assertEquals("Choose the shift.", HrRequests.problem(form.copy(choice = " "), reason, today))
        assertEquals("The last day is before the first day.", HrRequests.problem(form.copy(to = today), reason, today))
    }

    @Test
    fun hq6_aPersonsRequestsWithTheirState() {
        for (kind in HrKind.values()) {
            val list = HrRequests.list(kind, "EMP-1")
            assertEquals(kind.doctype, list.doctype)
            assertEquals(listOf(listOf(kind.doctype, "employee", "=", "EMP-1")), list.filters)
            val waiting = list.parse(row(kind, 0))!!
            assertEquals(HrRequestState.WAITING, HrRequests.state(waiting))
            assertTrue(waiting.line.endsWith("Waiting for a decision"))
            assertEquals(mapOf("doctype" to kind.doctype, "docstatus" to "0", "modified" to "2026-12-10 10:00:00", "owner" to "hr@x"), waiting.facts)
            assertEquals(HrRequestState.APPROVED, HrRequests.state(list.parse(row(kind, 1))!!))
            assertEquals(HrRequestState.CLOSED, HrRequests.state(list.parse(row(kind, 2.0))!!))
            assertNull(list.parse(row(kind, 3)))
            assertNull(list.parse(row(kind, 0, "employee" to "EMP-2")))
            assertNull(list.parse(row(kind, 0, kind.first to null)))
        }
        assertTrue(HrRequests.list(HrKind.SHIFT, "EMP-1").parse(row(HrKind.SHIFT, 1, "end_date" to null))!!.line.contains("no end"))
        assertEquals("Work from home", HrRequests.list(HrKind.ATTENDANCE, "EMP-1").parse(row(HrKind.ATTENDANCE, 0, "reason" to "Work From Home"))!!.title)
    }

    @Test
    fun hq7_theWaitingOnesNeverMine() {
        val list = HrRequests.waiting(HrKind.COMP_OFF, "hr@x")
        assertEquals(listOf(listOf("Compensatory Leave Request", "docstatus", "=", 0), listOf("Compensatory Leave Request", "owner", "!=", "hr@x")), list.filters)
        assertTrue(list.parse(row(HrKind.COMP_OFF, 0))!!.title.startsWith("Ravi: "))
        assertNull(list.parse(row(HrKind.COMP_OFF, 1)))
    }

    @Test
    fun hq8_aRowsStep() {
        val list = HrRequests.list(HrKind.SHIFT, "EMP-1")
        assertEquals(HrRequests.Step.WITHDRAW, HrRequests.step(list.parse(row(HrKind.SHIFT, 0))!!))
        assertEquals(HrRequests.Step.CANCEL, HrRequests.step(list.parse(row(HrKind.SHIFT, 1))!!))
        assertNull(HrRequests.step(list.parse(row(HrKind.SHIFT, 2))!!))
    }

    @Test
    fun hq9_withdrawCancelApproveReject() {
        val list = HrRequests.list(HrKind.COMP_OFF, "EMP-1")
        val draft = list.parse(row(HrKind.COMP_OFF, 0))!!
        assertEquals(mapOf("doctype" to "Compensatory Leave Request", "name" to "R-1", "modified" to "2026-12-10 10:00:00", "reason" to reason), HrRequests.cancelArgs(draft, " $reason "))
        assertEquals("reject", HrRequests.decideArgs(draft, false, reason)!!["decision"])
        assertEquals("approve", HrRequests.decideArgs(draft, true, reason)!!["decision"])
        assertNull(HrRequests.decideArgs(list.parse(row(HrKind.COMP_OFF, 1))!!, true, reason))
        assertNull(HrRequests.cancelArgs(draft, "abc"))
        assertNull(HrRequests.cancelArgs(draft.copy(facts = draft.facts - "modified"), reason))
        assertNull(HrRequests.cancelArgs(list.parse(row(HrKind.COMP_OFF, 2))!!, reason))
        assertEquals(HrRequests.key(HrRequests.CANCEL, mapOf("a" to "1", "b" to "2")), HrRequests.key(HrRequests.CANCEL, mapOf("b" to "2", "a" to "1")))
    }

    @Test
    fun hq10_refusalsInWords() {
        for (code in listOf("own_record", "owner_record", "raised_by_you", "not_found", "not_pending", "changed", "duplicate", "payroll_done", "field_managed",
            "wfh_not_approved", "kind_unknown", "decision_unknown", "leave_type_needed", "shift_type_needed", "dates_needed", "dates_invalid", "day_invalid",
            "reason_needed", "reason_too_long", "hr_invalid")) assertNotNull(code, HrRequests.refusal(code))
        assertEquals(HrRequests.RAISED_BY_YOU, HrRequests.refusal("raised_by_you"))
        assertEquals(HrRequests.NOT_THEIR_APPROVER, HrRequests.refusal("not_their_approver"))
        assertEquals(HrRequests.SELF_APPOINTED, HrRequests.refusal("self_appointed_approver"))
        assertEquals(HrRequests.NO_ONE_ELSE, HrRequests.refusal("no_one_else_decides"))
        assertEquals(HrRequests.ONLY_APPROVER, HrRequests.refusal("you_are_their_approver"))
        assertEquals(HrRequests.HISTORY_OFF, HrRequests.refusal("history_off"))
        assertEquals(HrRequests.NO_EMPLOYEE, HrRequests.refusal("no_employee"))
        assertEquals(HrRequests.LINK_UNTRUSTED, HrRequests.refusal("link_untrusted"))
        assertTrue(HrRequests.whoDecides(HrKind.COMP_OFF).startsWith("Their approver on record"))
        assertTrue(HrRequests.whoDecides(HrKind.ATTENDANCE).startsWith("Their approver on record"))
        assertTrue(HrRequests.whoDecides(HrKind.SHIFT).startsWith("Another HR person"))
        assertNull(HrRequests.refusal("refused"))
        assertNull(HrRequests.refusal("not_allowed"))
        assertEquals(SignedDecision.sentence("signature_needed"), HrRequests.refusal("signature_needed"))
        assertEquals(Requests.sentence("in_progress"), HrRequests.refusal("in_progress"))
        assertNull(HrRequests.refusal("something_new"))
    }

    @Test
    fun hq11_answersInWords() {
        assertTrue(HrRequests.result(HrRequests.MAKE, mapOf("name" to "R-1")).first)
        assertFalse(HrRequests.result(HrRequests.MAKE, emptyMap()).first)
        assertEquals(true to "Request approved.", HrRequests.result(HrRequests.DECIDE, mapOf("decision" to "approve")))
        assertEquals(true to "Request rejected. It is kept with your reason.", HrRequests.result(HrRequests.DECIDE, mapOf("decision" to "reject")))
        assertFalse(HrRequests.result(HrRequests.DECIDE, emptyMap()).first)
        assertEquals(true to "It was cancelled already. Nothing changed.", HrRequests.result(HrRequests.CANCEL, mapOf("already" to "true")))
        assertEquals(true to "Request cancelled. It is kept with your reason.", HrRequests.result(HrRequests.CANCEL, mapOf("already" to "false", "docstatus" to "2", "outcome" to "cancelled")))
        assertEquals(true to "Request withdrawn. It is kept with your reason.", HrRequests.result(HrRequests.CANCEL, mapOf("already" to "false", "docstatus" to "2", "outcome" to "withdrawn")))
        assertFalse(HrRequests.result(HrRequests.CANCEL, mapOf("docstatus" to "2")).first)
        assertFalse(HrRequests.result(HrRequests.CANCEL, emptyMap()).first)
    }

    @Test
    fun hq12_aClosedRequestSaysWhyWithHrsReason() {
        assertEquals(HrOutcome(HrRequestState.REJECTED, "Not on duty that day"), HrRequests.outcome(mapOf("state" to "rejected", "reason" to " Not on duty that day ")))
        assertEquals(HrOutcome(HrRequestState.WITHDRAWN, "Entered twice"), HrRequests.outcome(mapOf("state" to "withdrawn", "reason" to "Entered twice")))
        assertEquals(HrOutcome(HrRequestState.CANCELLED, "Shift not needed"), HrRequests.outcome(mapOf("state" to "cancelled", "reason" to "Shift not needed")))
        assertEquals(HrOutcome(HrRequestState.CLOSED, null), HrRequests.outcome(mapOf("state" to "closed", "reason" to null)))
        assertEquals("Rejected", HrRequestState.REJECTED.words)
        assertNull(HrRequests.outcome(mapOf("state" to "deleted")))
        assertNull(HrRequests.outcome(emptyMap()))
    }

    @Test
    fun hq13WhoDecidesAWaitingRequest() {
        fun waiting(vararg more: Pair<String, String?>) = HrRequests.outcome(mapOf("state" to "waiting", "reason" to null) + more)!!
        assertNull("you decide it", waiting("you_decide" to "True", "why_not" to null).notYours)
        assertNull("an older server does not say: the buttons, the server decides", waiting().notYours)
        assertEquals(HrRequests.NOT_THEIR_APPROVER, waiting("you_decide" to "False", "why_not" to "not_their_approver").notYours)
        assertEquals(HrRequests.RAISED_BY_YOU, waiting("you_decide" to "false", "why_not" to "raised_by_you").notYours)
        assertEquals(HrRequests.NO_ONE_ELSE, waiting("you_decide" to "false", "why_not" to "no_one_else_decides").notYours)
        assertEquals(HrRequests.ELSE_DECIDES, waiting("you_decide" to "0", "why_not" to "not_allowed").notYours)
        assertNull("only a waiting one", HrRequests.outcome(mapOf("state" to "approved", "you_decide" to "false"))!!.notYours)
        assertTrue(HrRequests.OUTCOME !in SignedDecision.METHODS) // a read, never signed
    }
}
