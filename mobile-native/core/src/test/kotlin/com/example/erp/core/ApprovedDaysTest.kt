package com.example.erp.core

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in ApprovedDays.kt, named by the row; rows shaped as API.md's. */
class ApprovedDaysTest {
    private val base = mapOf<String, Any?>(
        "name" to "FAE-1", "revision" to 3, "employee" to "HR-EMP-1", "employee_name" to "Worker One", "site" to "qndsirq6it", "site_label" to "Site A",
        "attendance_date" to "2026-12-21", "shift" to "Day Shift", "state" to "Approved",
    )
    private val row = ApprovedDays.page(listOf(base), "false")!!.rows.single()
    private val date = Format.date(LocalDate.of(2026, 12, 21))

    @Test
    fun cd1TheServerHasThem() {
        // P24's own, merged with #457, and with one fingerprint for a new zone (dae1d1feaab7, which has no cancel); then P390, which covers more.
        for (c in listOf("6b6a70fde74a", "5d0e217dae26", "2e05b45a4edb", "0782269b987a")) assertTrue(c, ApprovedDays.server(c))
        assertFalse(ApprovedDays.server("dae1d1feaab7"))
        assertFalse("#457 before P24", ApprovedDays.server("f23f9c9640d5"))
        assertTrue(SignIn.KNOWN_CONTRACTS.containsAll(ApprovedDays.CONTRACTS))
        assertTrue("newer: tried, the server decides", ApprovedDays.server("ffffffffffff"))
        assertFalse("the server before P24", ApprovedDays.server("38d2e50222a1"))
        assertFalse(ApprovedDays.server(null))
    }

    @Test
    fun cd2WhatTheListAsks() {
        assertEquals(mapOf("day" to "2026-12-21", "site" to "S-1", "start" to "20", "limit" to DocLists.PAGE.toString()), ApprovedDays.args(LocalDate.of(2026, 12, 21), "S-1", 20))
        assertFalse("a read is never signed", SignedDecision.signs(ApprovedDays.LIST) || SignedDecision.signs(ApprovedDays.CANCELLED_DAY))
        for (method in listOf(ApprovedDays.LIST, ApprovedDays.CANCELLED_DAY)) assertFalse("nothing is kept on the phone", method in OfflineCopies.KEPT)
    }

    @Test
    fun cd3ARow() {
        assertEquals("FAE-1", row.name)
        assertEquals("Worker One", row.title)
        assertEquals("Site A \u00b7 $date \u00b7 Shift: Day Shift", row.line)
        assertEquals("the site's ID and the Employee number are not in the list's words", false, (row.title + row.line).let { "qndsirq6it" in it || "HR-EMP-1" in it })
        assertEquals(mapOf("revision" to "3", "employee" to "HR-EMP-1", "site" to "Site A", "date" to date, "shift" to "Shift: Day Shift"), row.facts)
        assertEquals("no name: the Employee number", "HR-EMP-1", ApprovedDays.page(listOf(base + ("employee_name" to null)), true)!!.rows.single().title)
        assertTrue(ApprovedDays.page(emptyList<Any>(), "true")!!.more)
        val bad = listOf("name", "revision", "employee", "site_label", "attendance_date", "state").map { base - it } +
            listOf(base + ("revision" to "two"), base + ("revision" to 1.5), base + ("attendance_date" to "yesterday"), base + ("state" to "Cancelled"), base + ("state" to "Submitted"))
        for (damaged in bad) assertNull(damaged.toString(), ApprovedDays.page(listOf(base, damaged), false))
        assertNull(ApprovedDays.page("no list", false))
        assertNull(ApprovedDays.page(listOf(base), "maybe"))
    }

    /** Two days of one worker on one date: the shift tells them apart in the list, on the day and in the question; the entry's own name is what is sent. */
    @Test
    fun cd10TheShift() {
        val rows = ApprovedDays.page(listOf(base, base + mapOf("name" to "FAE-2", "revision" to 5, "shift" to "Night Shift")), false)!!.rows
        assertEquals(listOf("Site A \u00b7 $date \u00b7 Shift: Day Shift", "Site A \u00b7 $date \u00b7 Shift: Night Shift"), rows.map { it.line })
        val args = ApprovedDays.cancelArgs(rows[1], "half_day", "Technical", "Left early")!!
        assertEquals("FAE-2" to "5", args["name"] to args["revision"])
        assertFalse("the server judges by the entry and its revision", "shift" in args)
        assertEquals("Cancel this day: Worker One, $date, Site A. Shift: Night Shift. The worker worked half a day. Why: Phone or app problem. Reason: Left early", ApprovedDays.says(rows[1], args))
        for (none in listOf(null, "", "  ")) {
            val without = ApprovedDays.page(listOf(base + ("shift" to none)), false)!!.rows.single()
            assertEquals("Site A \u00b7 $date \u00b7 No shift recorded", without.line)
            assertTrue("Site A. No shift recorded. The worker" in ApprovedDays.says(without, args))
        }
        // A server without the field: not "no shift", and the cancel works as before.
        val older = ApprovedDays.page(listOf(base - "shift"), false)!!.rows.single()
        assertEquals("Site A \u00b7 $date", older.line)
        assertTrue("Site A. The worker" in ApprovedDays.says(older, args))
        assertNull("damaged: never shown as no shift", ApprovedDays.page(listOf(base + ("shift" to listOf("Day"))), false))
    }

    @Test
    fun cd11ACancelledDayNotCountedOrAHalfDay() {
        val worker = mapOf("employee" to "W1", "employee_name" to "Worker One", "entry" to "FAE-1", "state" to "Cancelled")
        val entry = mapOf("name" to "FAE-1", "employee_name" to "Worker One", "site" to "S-1", "attendance_date" to "2026-12-21", "state" to "Cancelled")
        for ((sent, mine, team) in listOf(
            Triple(mapOf("half_day" to true), "HR changed this day to a Half Day. If this is wrong, tell HR.", "HR changed this day to a Half Day. You have nothing to do."),
            Triple(mapOf("half_day" to false), "HR cancelled this approved day. It is not counted. If this is wrong, tell HR.", "HR cancelled this approved day. It is not counted. You have nothing to do."),
            // An older server, an entry the person may not open, a damaged value: never "not counted".
            Triple(emptyMap(), ApprovedDays.WORKER_LINE, ApprovedDays.TEAM_LINE),
            Triple(mapOf("half_day" to null), ApprovedDays.WORKER_LINE, ApprovedDays.TEAM_LINE),
            Triple(mapOf("half_day" to "maybe"), ApprovedDays.WORKER_LINE, ApprovedDays.TEAM_LINE),
        )) {
            assertEquals(mine, ApprovedDays.ownLine(Attendance.ownDays(listOf(entry + sent))!!.single()))
            val sheet = Attendance.teamSheet(mapOf("workers" to listOf(worker + sent), "total" to 1, "missing" to 0))!!
            assertEquals(WorkerAction.OPEN to team, Attendance.workerAction(sheet.workers.single(), "ME"))
            assertEquals(team, ApprovedDays.teamLine(Attendance.entryPage(entry + sent)!!.halfDay))
        }
        assertNull("only for a cancelled day", ApprovedDays.ownLine(Attendance.ownDays(listOf(entry + ("state" to "Approved")))!!.single()))
    }

    @Test
    fun cd4TheCancelsRules() {
        assertEquals(ApprovedDays.WHAT_NEEDED, ApprovedDays.problem(null, "Technical", "Wrong worker"))
        assertEquals(ApprovedDays.WHAT_NEEDED, ApprovedDays.problem("full_day", "Technical", "Wrong worker"))
        assertEquals(Exceptions.CAUSE_NEEDED, ApprovedDays.problem("not_there", null, "Wrong worker"))
        assertEquals(Exceptions.CAUSE_NEEDED, ApprovedDays.problem("not_there", "Weather", "Wrong worker"))
        assertEquals(ApprovedDays.REASON_NEEDED, ApprovedDays.problem("not_there", "Technical", " \u200B"))
        assertEquals(Exceptions.DAY_REASON_TOO_LONG, ApprovedDays.problem("not_there", "Technical", "x".repeat(501)))
        assertNull(ApprovedDays.problem("half_day", "Other", "x".repeat(500)))
        assertEquals("one over, so the rule is said", 501, ApprovedDays.limit("x".repeat(900)).length)
        assertNull(ApprovedDays.cancelArgs(row, "not_there", "Technical", ""))
    }

    @Test
    fun cd5WhatIsSent() {
        val args = ApprovedDays.cancelArgs(row, "not_there", "Technical", "  Wrong worker marked ")!!
        assertEquals(mapOf("name" to "FAE-1", "what" to "not_there", "cause" to "Technical", "reason" to "Wrong worker marked", "revision" to "3"), args)
        assertEquals("Cancel this day: Worker One, $date, Site A. Shift: Day Shift. The worker was not there. Why: Phone or app problem. Reason: Wrong worker marked", ApprovedDays.says(row, args))
        assertTrue(SignedDecision.signs(ApprovedDays.CANCEL) && SignedDecision.resends(ApprovedDays.CANCEL))
        assertEquals(listOf("C70"), Outbox.ROUTES.filter { it.method == ApprovedDays.CANCEL }.map { it.row })
        assertEquals(SendClass.NEVER, Outbox.classOf(ApprovedDays.CANCEL))
        val kept = Pending("o1", ApprovedDays.CANCEL, args, ApprovedDays.WHAT_KEPT, "doc", "key", "hr@x", 0L, decision = "signed.sig")
        assertTrue("never called an approval", Outbox.doneWords(kept).startsWith("Sent: Cancel a day, made at "))
    }

    @Test
    fun cd6TheAnswer() {
        assertEquals(true to "The day is cancelled. It is not counted.", ApprovedDays.result(mapOf("state" to "Cancelled", "attendance" to "ATT-1", "attendance_record" to null)))
        assertEquals(true to "The day is now a Half Day.", ApprovedDays.result(mapOf("state" to "Cancelled", "attendance_record" to "ATT-2")))
        for (state in listOf("Approved", null, "Archived")) assertEquals(false to ApprovedDays.UNREADABLE, ApprovedDays.result(mapOf("state" to state)))
    }

    @Test
    fun cd7Refusals() {
        for (code in listOf("not_allowed", "own_record", "changed", "reason_needed", "reason_too_long", "not_cancellable", "refused", "something_new")) assertNull("$code: the server's own sentence", ApprovedDays.refusal(code))
        assertEquals(HrWrites.PAYROLL_DONE, ApprovedDays.refusal("payroll_done"))
        assertEquals(SignedDecision.sentence("signature_needed"), ApprovedDays.refusal("signature_needed"))
        assertTrue("read again after it", AdminPhone.stale("changed"))
    }

    /** Through the outbox's own two paths; `OutboxStoreTest` does the same from the fingerprint's answer on. */
    @Test
    fun cd9AKeptCancelEndsInItsOwnWords() {
        val kept = Pending("o1", ApprovedDays.CANCEL, mapOf("name" to "FAE-1"), ApprovedDays.WHAT_KEPT, "doc", "key", "hr@x", 0L, decision = "signed.sig")
        fun closed(code: String) = (Outbox.settle(kept, SaveResult(Outcome.REFUSED, "server words", Trace("t", "a", 0, emptyList())), code) as Settled.Done).told.sentence
        val late = listOf(Outbox.tooOldWords(kept), closed(SignedDecision.EXPIRED_CODE)) + SignedDecision.STALE_CODES.map(::closed)
        for (words in late) assertTrue(words, words.startsWith("Cancel a day, made at ") && words.endsWith(ApprovedDays.LATE))
        assertTrue(closed(SignedDecision.USED_LOST_CODE).endsWith(ApprovedDays.LOST))
        for (words in late + closed(SignedDecision.USED_LOST_CODE) + ApprovedDays.STILL) assertFalse(words, Regex("approve again|approval|still approved", RegexOption.IGNORE_CASE).containsMatchIn(words))
        // On the screen itself too, never "This approval ...".
        for (code in SignedDecision.STALE_CODES + SignedDecision.EXPIRED_CODE) assertEquals(ApprovedDays.LATE, ApprovedDays.refusal(code))
        assertEquals(ApprovedDays.STILL, ApprovedDays.refusal(SignedDecision.USED))
        // Refused later for another reason: this method's words, the server's own where it has none.
        assertEquals(HrWrites.PAYROLL_DONE, Outbox.refusalWords(ApprovedDays.CANCEL, "payroll_done", "server words"))
        assertEquals("server words", Outbox.refusalWords(ApprovedDays.CANCEL, "own_record", "server words"))
        // After #457 a kept decision is named by its document; the cancel sends only the entry's number, so it keeps its own name.
        assertEquals("Not accepted: Cancel a day. server words", closed("changed"))
    }

    @Test
    fun cd8TheWorkersDay() {
        // The shift too: of two days of one date the worker reads which one HR cancelled.
        val answer = base.mapValues { it.value.toString() } + ("state" to "Cancelled")
        assertEquals("Site A \u00b7 $date \u00b7 Shift: Day Shift", ApprovedDays.cancelledDay(answer)!!.line)
        assertEquals("Site A \u00b7 $date \u00b7 No shift recorded", ApprovedDays.cancelledDay(answer + ("shift" to null))!!.line)
        assertEquals("a server that does not send it", "Site A \u00b7 $date", ApprovedDays.cancelledDay(answer - "shift")!!.line)
        assertNull("only while it is cancelled", ApprovedDays.cancelledDay(answer + ("state" to "Approved")))
        assertNull(ApprovedDays.cancelledDay(answer - "attendance_date"))
        val notice = InfoNotice("log/N1", "s", Approvals.ATTENDANCE, "FAE-1", Notices.DAY_CANCELLED, null)
        assertEquals("FAE-1", Notices.cancelledDay(notice))
        for (other in listOf(notice.copy(reason = null), notice.copy(reason = "returned"), notice.copy(doctype = Approvals.EXCEPTION), notice.copy(name = null))) assertNull(other.toString(), Notices.cancelledDay(other))
    }
}
