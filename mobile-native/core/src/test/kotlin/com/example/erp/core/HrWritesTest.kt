package com.example.erp.core

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in HrWrites.kt, named by the row; answers shaped as the owner's `hr_writes.py` makes them. */
class HrWritesTest {
    private val today = LocalDate.of(2026, 12, 14)
    private val form = LeaveForm(type = "Casual Leave", from = LocalDate.of(2026, 12, 20), to = LocalDate.of(2026, 12, 22), reason = " fever ")
    private val reason = "  Asked by phone, no app  "

    private fun leaveRow(docstatus: Int, status: String) = DocLists.page(
        DocLists.leave("HR-EMP-1"),
        listOf(mapOf("name" to "LA-1", "employee" to "HR-EMP-1", "leave_type" to "Casual Leave", "from_date" to "2026-12-01", "to_date" to "2026-12-02", "status" to status, "docstatus" to docstatus, "modified" to "2026-12-10 10:00:00.123456")),
    )!!.rows.single()

    private val day = DocLists.page(
        DocLists.attendance("HR-EMP-1"),
        listOf(mapOf("name" to "ATT-1", "employee" to "HR-EMP-1", "attendance_date" to "2026-12-01", "status" to "Present", "modified" to "2026-12-01 18:00:00")),
    )!!.rows.single()

    private fun contactAnswer(vararg more: Pair<String, Any?>) = mapOf<String, Any?>(
        "employee" to "HR-EMP-1", "employee_name" to "Worker One", "modified" to "2026-12-10 10:00:00", "own" to false, "owner_record" to false,
        "person_to_be_contacted" to "Parent One", "emergency_phone_number" to "", "relation" to "Mother", "current_address" to "Street 1", "permanent_address" to "",
        "cell_number" to "9000000001", "personal_email" to "",
    ) + more

    private val contact = HrWrites.contact(contactAnswer())!!

    @Test
    fun hw1TheServerHasThem() {
        assertTrue(HrWrites.server("fedeecfdd66f"))
        // The owner's main after #383 (462bbf62): HR's writes on every set, but no HR requests.
        val main383 = "ca1b57b0b8a3"
        assertTrue(main383 in SignIn.KNOWN_CONTRACTS && HrWrites.server(main383) && AdminPhone.server(main383) && LeaveSend.served(main383))
        assertTrue(BoundaryWalk.takesSeq(main383) && Zones.zonesServer(main383))
        assertFalse(HrRequests.server("ca1b57b0b8a3"))
        assertFalse("never merged: unknown, so tried", listOf("56a8fce8a43e", "664b93eadcd8", "75e736c8345b", "5fc08c9617a6", "376d24e9eab2", "a55aac3de641", "6ca52315dac9", "dc5d92087e8c", "4580f05d8420").any { it in SignIn.KNOWN_CONTRACTS })
        assertTrue(SignIn.KNOWN_CONTRACTS.containsAll(HrWrites.CONTRACTS))
        assertTrue("newer: tried, the server decides", HrWrites.server("ffffffffffff"))
        assertFalse(HrWrites.server("fa6ff30a58d0"))
        assertFalse(HrWrites.server(null))
        assertFalse("the owner's main before #383", HrWrites.server("215c6c8cbc7d"))
        // #383's server carries all of the owner's main: leave, seq, zones and the admin's jobs; so does P299's on it.
        for (pr383 in listOf("ca1b57b0b8a3", "4eb884e227ec", "3048e22cb2b4", "70f315748538", "b00727192a23", "fedeecfdd66f", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8")) {
            assertTrue(HrWrites.server(pr383) && pr383 in SignIn.KNOWN_CONTRACTS)
            assertTrue(BoundaryWalk.takesSeq(pr383) && pr383 in BoundaryWalk.SEQ_CONTRACTS)
            assertTrue(Zones.zonesServer(pr383) && pr383 in Zones.ZONE_CONTRACTS)
            assertTrue(LeaveSend.served(pr383) && pr383 in LeaveSend.CONTRACTS)
            assertTrue(AdminPhone.server(pr383) && pr383 in AdminPhone.ADMIN_CONTRACTS)
        }
        // #391's and P291's (#419) servers carry HR's requests too: a merge that drops one from a set fails here.
        for (c in listOf("fedeecfdd66f", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5")) assertTrue(c, HrRequests.server(c) && c in HrRequests.CONTRACTS)
    }

    @Test
    fun hw2EveryWriteIsSigned() {
        for (method in HrWrites.CHANGES) {
            assertTrue(method, SignedDecision.signs(method) && SignedDecision.resends(method))
            assertEquals(method, SendClass.NEVER, Outbox.classOf(method))
        }
        assertFalse(SignedDecision.signs(HrWrites.CONTACT))
        assertEquals(listOf("C59", "C60", "C61", "C62", "C63", "C64", "C65", "C69"), Outbox.ROUTES.filter { it.method in HrWrites.CHANGES }.map { it.row })
    }

    @Test
    fun hw3LeaveForSomeone() {
        val args = HrWrites.leaveArgs("HR-EMP-1", form, reason)!!
        assertEquals("HR-EMP-1", args["employee"])
        assertEquals("Asked by phone, no app", args["reason"])
        assertEquals("""{"leave_type":"Casual Leave","from_date":"2026-12-20","to_date":"2026-12-22","half_day":0,"description":"fever"}""", args["payload"])
        val half = HrWrites.leaveArgs("HR-EMP-1", form.copy(halfDay = true, halfDayDate = LocalDate.of(2026, 12, 21)), reason)!!
        assertTrue(half["payload"]!!.contains(""""half_day":1,"half_day_date":"2026-12-21""""))
        assertEquals("Choose the kind of leave.", HrWrites.leaveProblem(form.copy(type = null), reason))
        assertEquals("Choose the first and the last day.", HrWrites.leaveProblem(form.copy(to = null), reason))
        assertEquals("The last day is before the first day.", HrWrites.leaveProblem(form.copy(to = LocalDate.of(2026, 12, 19)), reason))
        assertNotNull(HrWrites.leaveProblem(form.copy(halfDay = true, halfDayDate = LocalDate.of(2026, 12, 25)), reason))
        assertEquals(Presence.REASON_SHORT, HrWrites.leaveProblem(form, "ok"))
        assertNull(HrWrites.leaveArgs("HR-EMP-1", form, "ok"))
    }

    @Test
    fun hw4ALeaveRowsStep() {
        assertEquals(HrStep.WITHDRAW, HrWrites.leaveStep(leaveRow(0, "Open")))
        assertEquals(HrStep.CANCEL, HrWrites.leaveStep(leaveRow(1, "Approved")))
        assertEquals(HrStep.CANCEL, HrWrites.leaveStep(leaveRow(1, "Rejected")))
        assertNull(HrWrites.leaveStep(leaveRow(2, "Approved")))
        assertNull(HrWrites.leaveStep(leaveRow(0, "Approved")))
        assertNull(HrWrites.leaveStep(leaveRow(0, "Cancelled")))
    }

    @Test
    fun hw5WithdrawOrCancel() {
        assertEquals(
            mapOf("name" to "LA-1", "modified" to "2026-12-10 10:00:00.123456", "reason" to "Asked by phone, no app"),
            HrWrites.cancelArgs(leaveRow(1, "Approved"), reason),
        )
        assertNull(HrWrites.cancelArgs(leaveRow(2, "Approved"), reason))
        assertNull("no modified read", HrWrites.cancelArgs(ListRow("LA-1", "x", "y", mapOf("docstatus" to "1")), reason))
        assertNull(HrWrites.cancelArgs(leaveRow(1, "Approved"), "no"))
    }

    @Test
    fun hw6MarkADay() {
        assertEquals(
            mapOf("employee" to "HR-EMP-1", "attendance_date" to "2026-12-14", "status" to "Absent", "reason" to "Asked by phone, no app"),
            HrWrites.markArgs("HR-EMP-1", today, "Absent", reason, today),
        )
        assertEquals("A day in the future cannot be marked.", HrWrites.markProblem(today.plusDays(1), "Present", reason, today))
        assertNotNull(HrWrites.markProblem(today, "On Leave", reason, today))
        assertNull(HrWrites.markArgs("HR-EMP-1", today, null, reason, today))
    }

    @Test
    fun hw7CorrectADay() {
        assertEquals(listOf("Absent", "Half Day", "Work From Home"), HrWrites.corrections(day))
        assertEquals(
            mapOf("name" to "ATT-1", "status" to "Absent", "modified" to "2026-12-01 18:00:00", "reason" to "Asked by phone, no app"),
            HrWrites.correctArgs(day, "Absent", reason),
        )
        assertNull("the same status", HrWrites.correctArgs(day, "Present", reason))
        assertNull(HrWrites.correctArgs(day, "Absent", "no"))
    }

    @Test
    fun hw8ContactRead() {
        assertEquals("Worker One", contact.name)
        assertEquals("Mother", contact.values["relation"])
        assertEquals(HrWrites.CONTACT_FIELDS.keys, contact.values.keys)
        assertFalse(contact.own)
        for (bad in listOf(contactAnswer("modified" to null), contactAnswer("relation" to null), contactAnswer("relation" to 5), contactAnswer("own" to "maybe"), contactAnswer("employee" to ""), contactAnswer("owner_record" to null), contactAnswer("cell_number" to null))) {
            assertNull(bad.toString(), HrWrites.contact(bad))
        }
        for (field in listOf("bank_ac_no", "ctc", "user_id", "status")) assertFalse(field, field in HrWrites.CONTACT_FIELDS)
        assertEquals("9000000001", contact.values["cell_number"])
    }

    @Test
    fun hw9ContactChange() {
        val typed = contact.values + mapOf("relation" to " Mother ", "current_address" to "Street 2", "emergency_phone_number" to "")
        val args = HrWrites.contactArgs(contact, typed, reason)!!
        assertEquals("""{"current_address":"Street 2"}""", args["values"])
        assertEquals("2026-12-10 10:00:00", args["modified"])
        assertEquals("Nothing was changed.", HrWrites.contactProblem(contact, contact.values, reason))
        assertEquals("One of the values is too long.", HrWrites.contactProblem(contact, mapOf("relation" to "x".repeat(141)), reason))
        assertNull(HrWrites.contactArgs(contact, typed, "no"))
    }

    @Test
    fun hw10Refusals() {
        assertEquals(HrWrites.OWN, HrWrites.refusal("own_record"))
        assertTrue(HrWrites.refusal("field_managed")!!.contains("Attendance problems"))
        assertNull("Frappe HR's own sentence", HrWrites.refusal("refused"))
        assertNull(HrWrites.refusal("not_allowed"))
        for (code in listOf("attendance_exists", "not_submitted", "nothing_to_do", "changed", "leave_decided", "leave_approver_invalid", "day_invalid", "status_unknown", "field_not_allowed", "too_long", "reason_needed", "reason_too_long", "hr_invalid", "not_found", "payroll_done", "status_changed",
                "owner_record", "hr_attendance_off", "wfh_not_approved", "days_invalid", "mobile_invalid", "email_invalid", "mobile_taken",
                "you_are_their_approver", "raised_by_you")) {
            assertNotNull(code, HrWrites.refusal(code))
        }
        assertEquals(SignedDecision.sentence("signature_needed"), HrWrites.refusal("signature_needed"))
        assertEquals(Requests.sentence("in_progress"), HrWrites.refusal("in_progress"))
        assertNull(HrWrites.refusal("something_new"))
    }

    @Test
    fun hw11Answers() {
        assertEquals(true to "It was cancelled already. Nothing changed.", HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "true", "docstatus" to "2")))
        assertEquals(true to "Leave cancelled.", HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "false", "docstatus" to "2")))
        assertEquals(true to "Leave request withdrawn.", HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "false", "docstatus" to "0", "status" to "Cancelled")))
        assertFalse(HrWrites.result(HrWrites.LEAVE_CANCEL, mapOf("already" to "false", "docstatus" to "1")).first)
        assertEquals(true to "Day marked: Absent.", HrWrites.result(HrWrites.MARK, mapOf("name" to "ATT-2", "status" to "Absent")))
        assertEquals(true to "Day corrected to Absent.", HrWrites.result(HrWrites.CORRECT, mapOf("name" to "ATT-1-1", "status" to "Absent")))
        assertTrue(HrWrites.result(HrWrites.LEAVE_APPLY, mapOf("name" to "LA-9")).first)
        assertTrue(HrWrites.result(HrWrites.CONTACT_SAVE, mapOf("employee" to "HR-EMP-1")).first)
        assertFalse(HrWrites.result(HrWrites.MARK, emptyMap()).first)
    }

    @Test
    fun hw12OwnRecord() {
        val own = HrWrites.contact(contactAnswer("own" to true))!!
        assertTrue(own.own)
        assertNull(HrWrites.contactArgs(own, own.values + ("relation" to "Father"), reason))
    }

    @Test
    fun hw13MarkingFollowsTheOwnersSwitch() {
        assertFalse("off by default", HrWrites.mayMark(AppSettings.DEFAULTS))
        assertTrue(HrWrites.mayMark(AppSettings.parse(mapOf("hr_attendance_on_phone" to "yes")).settings))
        assertTrue(HrWrites.refusal("hr_attendance_off")!!.contains("switched off"))
        assertTrue(HrWrites.refusal("wfh_not_approved")!!.contains("work-from-home"))
    }

    private val allocation = HrAllocation("Casual Leave", LocalDate.of(2027, 1, 1), LocalDate.of(2027, 12, 31), "12")

    @Test
    fun hw14LeaveDays() {
        val args = HrWrites.allocationArgs("HR-EMP-1", allocation, reason)!!
        assertEquals("""{"leave_type":"Casual Leave","from_date":"2027-01-01","to_date":"2027-12-31","new_leaves_allocated":"12"}""", args["payload"])
        assertEquals(setOf("employee", "payload", "reason"), args.keys)
        assertTrue(HrWrites.allocationArgs("HR-EMP-1", allocation.copy(days = "1.50"), reason)!!["payload"]!!.contains(""""new_leaves_allocated":"1.5""""))
        for (bad in listOf("", "0", "-1", "0.3", "367", "many")) assertEquals(bad, "Give between half a day and 366 days, in whole or half days.", HrWrites.allocationProblem(allocation.copy(days = bad), reason))
        assertEquals("Choose the kind of leave.", HrWrites.allocationProblem(allocation.copy(type = " "), reason))
        assertEquals("Choose the first and the last day of the period.", HrWrites.allocationProblem(allocation.copy(to = null), reason))
        assertEquals("The last day is before the first day.", HrWrites.allocationProblem(allocation.copy(to = LocalDate.of(2026, 12, 31)), reason))
        assertNull(HrWrites.allocationArgs("HR-EMP-1", allocation, "no"))
        assertTrue(HrWrites.ALLOCATE in HrWrites.CHANGES)
        assertEquals(true to "Leave days given: 12 days of Casual Leave.", HrWrites.result(HrWrites.ALLOCATE, mapOf("name" to "LAL-1", "new_leaves_allocated" to "12.0", "leave_type" to "Casual Leave")))
        assertFalse(HrWrites.result(HrWrites.ALLOCATE, emptyMap()).first)
    }

    @Test
    fun hw15TheOwnersRecord() {
        val owner = HrWrites.contact(contactAnswer("owner_record" to true))!!
        assertTrue(owner.ownerRecord && owner.closed)
        assertNull(HrWrites.contactArgs(owner, owner.values + ("relation" to "Father"), reason))
        assertEquals(HrWrites.OWNER, HrWrites.refusal("owner_record"))
    }

    @Test
    fun hw16MobileAndMail() {
        val args = HrWrites.contactArgs(contact, contact.values + mapOf("cell_number" to "+91 98765-43210", "personal_email" to "w@home.in"), reason)!!
        assertEquals("""{"cell_number":"+91 98765-43210","personal_email":"w@home.in"}""", args["values"])
        assertNotNull("clearing is allowed", HrWrites.contactArgs(contact, contact.values + ("cell_number" to ""), reason))
        for (bad in listOf("12345", "98765x43210", "1".repeat(16))) assertEquals(bad, "The mobile number needs 10 to 15 digits.", HrWrites.contactProblem(contact, contact.values + ("cell_number" to bad), reason))
        for (bad in listOf("a@b", "a b@c.in", "nobody", "@b.in", "a@b.")) assertEquals(bad, "This mail address cannot be used. Check it.", HrWrites.contactProblem(contact, contact.values + ("personal_email" to bad), reason))
        assertEquals(true to "Contact details saved. ${HrWrites.NOT_VERIFIED}", HrWrites.result(HrWrites.CONTACT_SAVE, mapOf("employee" to "HR-EMP-1", "number_check_needed" to "true")))
        assertEquals(true to "Contact details saved.", HrWrites.result(HrWrites.CONTACT_SAVE, mapOf("employee" to "HR-EMP-1", "number_check_needed" to "false")))
        assertTrue(HrWrites.refusal("mobile_taken")!!.contains("One number belongs to one person"))
    }

    @Test
    fun hw19LinkAgain() {
        val link = HrLink("asha@x", counts = false, linkedBy = "hr9@x", mayRelink = true)
        val them = HrContact("HR-EMP-1", "Asha", "2026-12-17 10:00:00", mapOf(), own = false, link = link)
        assertEquals(mapOf("employee" to "HR-EMP-1", "modified" to "2026-12-17 10:00:00", "user_id" to "asha@x", "reason" to "Link checked"), HrWrites.relinkArgs(them, "  Link checked "))
        assertNull(HrWrites.relinkArgs(them.copy(link = link.copy(mayRelink = false)), "Link checked"))  // the server's answer gates it
        assertNull(HrWrites.relinkArgs(them.copy(link = null), "Link checked"))  // an older server
        assertEquals("Counts now: no", HrWrites.linkCounts(link))
        assertEquals("Counts now: yes", HrWrites.linkCounts(link.copy(counts = true)))
        val read = mapOf("employee" to "HR-EMP-1", "modified" to "m", "own" to "false", "owner_record" to "false") + HrWrites.CONTACT_FIELDS.keys.associateWith { "" }
        assertNull(HrWrites.contact(read)!!.link)
        assertEquals(HrLink("asha@x", true, "boss@x", false), HrWrites.contact(read + mapOf("user_id" to "asha@x", "link_counts" to "true", "linked_by" to "boss@x", "may_relink" to "false"))!!.link)
        assertNull(HrWrites.contact(read + mapOf("user_id" to "asha@x", "link_counts" to "maybe", "may_relink" to "false")))
        val full = HrWrites.contact(read + mapOf("user_id" to "asha@x", "link_counts" to "false", "may_relink" to "true", "user_enabled" to "false", "user_other_records" to listOf("HR-EMP-9")))!!.link!!
        assertEquals(false to listOf("HR-EMP-9"), full.enabled to full.otherRecords)
        assertEquals("Account: disabled", HrWrites.linkEnabled(full))
        assertEquals("HR-EMP-9", HrWrites.linkOthers(full))
        assertEquals("None", HrWrites.linkOthers(link))
        assertNull(HrWrites.linkEnabled(link))
        assertNull(HrWrites.relinkArgs(them, "no"))
        assertNull(HrWrites.relinkArgs(them.copy(own = true), "Link checked"))
        assertNull(HrWrites.relinkArgs(them.copy(ownerRecord = true), "Link checked"))
        assertEquals(true to "Link set again. Their staff record now counts for HR's requests.", HrWrites.result(HrWrites.RELINK, mapOf("employee" to "HR-EMP-1")))
        assertEquals("This staff record has no user linked. Ask the admin to set this person's user first.", HrWrites.refusal("no_user_linked"))
        assertTrue(HrWrites.RELINK in HrWrites.CHANGES)
    }

    @Test
    fun hw17MadeOffline() {
        assertEquals(true to "Day marked: Absent. Made offline at 2026-12-14 08:05.", HrWrites.result(HrWrites.MARK, mapOf("name" to "ATT-2", "status" to "Absent", "made_offline_at" to "2026-12-14 08:05")))
        val made = java.time.ZonedDateTime.of(2026, 12, 14, 8, 5, 0, 0, java.time.ZoneId.systemDefault()).toInstant().toEpochMilli()
        val shown = Format.dayTime(java.time.LocalDateTime.of(2026, 12, 14, 8, 5))
        assertEquals("Saved on this phone, made at $shown. It will send by itself.", HrWrites.kept(made))
        assertFalse("made offline only from the server's answer", HrWrites.kept(made).contains("offline"))
        assertEquals("You are their leave approver. Ask another approver to be set first, or let the person ask themselves.", HrWrites.refusal("you_are_their_approver"))
        assertEquals(HrWrites.RAISED_BY_YOU, HrWrites.refusal("raised_by_you"))
        assertNull("the server's own sentence (another employee's, or a sign-in to link first)", HrWrites.refusal("mail_taken"))
        val item = Pending("o1", HrWrites.MARK, mapOf("employee" to "HR-EMP-1"), "Mark a day", "doc", "key", "hr@x", made, decision = "signed.sig")
        val saved = SaveResult(Outcome.SAVED, "x", Trace("t", "a", 0L, emptyList()))
        assertEquals("Sent: Mark a day, made at $shown.", (Outbox.settle(item, saved, null) as Settled.Done).told.sentence)
        assertEquals("Sent: Mark a day, made at $shown.", Outbox.doneWords(item))
        assertEquals(SignedDecision.SENT, Outbox.doneWords(item.copy(method = OtherApprovals.DECIDE)))
    }

    @Test
    fun hw18ASecondHrManager() {
        assertEquals(true to "Leave days asked: 12 days of Casual Leave. ${HrWrites.WAITS_SECOND}",
            HrWrites.result(HrWrites.ALLOCATE, mapOf("name" to "LAL-1", "new_leaves_allocated" to "12.0", "leave_type" to "Casual Leave", "pending_second" to "true", "docstatus" to "0")))
        val row = HrWrites.pendingAllocations("me@x").parse(mapOf(
            "name" to "LAL-1", "employee" to "HR-EMP-1", "employee_name" to "Worker One", "leave_type" to "Casual Leave", "new_leaves_allocated" to 12.0,
            "from_date" to "2027-01-01", "to_date" to "2027-12-31", "owner" to "hr@x", "modified" to "2026-12-14 09:00:00", "docstatus" to 0,
        ))!!
        assertEquals("Worker One: 12 days of Casual Leave", row.title)
        assertTrue(row.line.endsWith("asked by hr@x"))
        assertNull("a submitted one is not waiting", HrWrites.pendingAllocations("me@x").parse(mapOf("name" to "LAL-2", "docstatus" to 1)))
        assertEquals(mapOf("name" to "LAL-1", "decision" to "approve", "modified" to "2026-12-14 09:00:00", "reason" to "Asked by phone, no app"), HrWrites.decideArgs(row, true, reason))
        assertEquals("reject", HrWrites.decideArgs(row, false, reason)!!["decision"])
        assertNull(HrWrites.decideArgs(row, true, "no"))
        assertTrue(HrWrites.DECIDE_ALLOCATION in HrWrites.CHANGES)
        assertEquals(true to "Leave days approved. They count now.", HrWrites.result(HrWrites.DECIDE_ALLOCATION, mapOf("name" to "LAL-1", "decision" to "approve")))
        assertEquals(true to "Leave days rejected. Nothing was given.", HrWrites.result(HrWrites.DECIDE_ALLOCATION, mapOf("name" to "LAL-1", "decision" to "reject")))
        assertEquals(true to "Rejected: Too many days. Nothing was given; the request stays on record.",
            HrWrites.result(HrWrites.DECIDE_ALLOCATION, mapOf("name" to "LAL-1", "decision" to "reject", "docstatus" to "2", "reason" to "Too many days")))
        assertEquals("a reason of spaces only: the plain sentence", true to "Leave days rejected. Nothing was given.",
            HrWrites.result(HrWrites.DECIDE_ALLOCATION, mapOf("name" to "LAL-1", "decision" to "reject", "docstatus" to "2", "reason" to "   ")))
        assertFalse(HrWrites.result(HrWrites.DECIDE_ALLOCATION, emptyMap()).first)
        for (code in listOf("not_pending", "decision_unknown", "second_approver_not_ready")) assertNotNull(code, HrWrites.refusal(code))
        assertEquals("You asked for these leave days, so another HR manager approves them.", HrWrites.decideRefusal("raised_by_you"))
        assertEquals(HrWrites.refusal("not_pending"), HrWrites.decideRefusal("not_pending"))
        // Only an HR manager sees the section, and never the rows they asked for themself.
        val mine = row.copy(name = "LAL-3", facts = row.facts + ("owner" to "Me@X"))
        assertEquals(listOf(row), HrWrites.waitingFor(listOf(row, mine), hrHead = true, me = "me@x"))
        assertEquals(emptyList<ListRow>(), HrWrites.waitingFor(listOf(row), hrHead = false, me = "me@x"))
        val filters = HrWrites.pendingAllocations("me@x").filters.toString()
        assertTrue(filters.contains("custom_second_approver_pending") && filters.contains("[Leave Allocation, owner, !=, me@x]"))
        assertFalse(HrWrites.pendingAllocations(null).filters.toString().contains("owner"))
    }

    @Test
    fun oneRequestIdPerAct() {
        val a = HrWrites.leaveArgs("HR-EMP-1", form, reason)!!
        assertEquals(HrWrites.key(HrWrites.LEAVE_APPLY, a), HrWrites.key(HrWrites.LEAVE_APPLY, a.entries.reversed().associate { it.toPair() }))
        assertFalse(HrWrites.key(HrWrites.LEAVE_APPLY, a) == HrWrites.key(HrWrites.LEAVE_APPLY, a + ("reason" to "Another reason")))
    }
}
