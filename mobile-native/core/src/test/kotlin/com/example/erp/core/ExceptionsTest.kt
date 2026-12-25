package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Exceptions.kt, named by the row; rows shaped as API.md's "An exception". */
class ExceptionsTest {
    private val common = mapOf(
        "name" to "FAX-1", "opened_at" to "2026-12-03 09:15:00.123456", "site" to "Site A", "project" to "PROJ-1", "state" to "Open",
        "cause" to null, "action_taken" to null, "attendance_record" to null, "correction_reason" to null, "reviewed_by" to null,
        "reviewed_at" to null, "revision" to 1, "can_review" to true, "days_open" to 4,
    )

    private fun rejection(vararg more: Pair<String, Any?>) = common + mapOf(
        "kind" to "Rejection", "entry" to "FAE-9", "face_capture" to null, "employee" to "EMP-1", "employee_name" to "Worker One",
        "attendance_date" to "2026-12-02", "captured_by" to "sup@example.com", "rejected_by" to "pm@example.com",
        "rejected_at" to "2026-12-03 09:15:00", "rejection_remarks" to "Not on site.",
    ) + more

    private fun supervisor(vararg more: Pair<String, Any?>) = common + mapOf(
        "kind" to "Supervisor review", "supervisor" to "sup@example.com", "window_from" to "2026-12-01", "window_to" to "2026-12-07",
        "hand_marks" to 6, "team_marks" to 50, "hand_mark_percent" to 12.0,
    ) + more

    private fun noLocation(vararg more: Pair<String, Any?>) = common + mapOf(
        "kind" to "No-location review", "employee" to "EMP-2", "employee_name" to "Staff Two", "captured_by" to "staff@example.com",
        "window_from" to "2026-12-01", "window_to" to "2026-12-07", "no_location_check_ins" to 3,
    ) + more

    private fun one(row: Map<String, Any?>) = Exceptions.list(listOf(row))!!.single()

    /** The detail as the connection hands it on: every top field as text, the three nested parts as plain values. */
    private fun detail(row: Map<String, Any?>, vararg more: Pair<String, Any?>): Map<String, Any?> =
        row.mapValues { (_, v) -> v?.toString() } + mapOf("causes" to listOf("Supervisor", "Process", "Technical", "Other"), "entry_details" to null, "capture_details" to null) + more

    private fun page(row: Map<String, Any?> = rejection(), vararg more: Pair<String, Any?>) = Exceptions.page(detail(row, *more))!!

    @Test
    fun x1TheList() {
        val read = Exceptions.list(listOf(rejection(), supervisor(), noLocation()))!!
        assertEquals(listOf("FAX-1", "FAX-1", "FAX-1"), read.map { it.name })
        assertEquals(1, read[0].revision)
        assertTrue(read[0].canReview)
        assertEquals(emptyList<AttendanceException>(), Exceptions.list(emptyList<Any>()))
        for (key in listOf("name", "site", "revision", "opened_at", "can_review")) assertNull(key, Exceptions.list(listOf(rejection() - key)))
        // One damaged row makes the whole list unreadable, never shorter.
        assertNull(Exceptions.list(listOf(rejection(), rejection("revision" to "two"))))
        assertNull(Exceptions.list(listOf(rejection("can_review" to "maybe"))))
        assertNull(Exceptions.list(listOf(rejection("opened_at" to "yesterday"))))
        assertNull(Exceptions.list(listOf(rejection("employee_name" to 5))))
        assertNull(Exceptions.list("[]"))
        assertNull(Exceptions.list(listOf("FAX-1")))
    }

    @Test
    fun x2EachKindFromItsFields() {
        assertEquals(ExceptionKind.REJECTION, one(rejection()).kind)
        assertEquals(ExceptionKind.REJECTION, one(rejection("entry" to null, "face_capture" to "FFC-3", "employee" to null, "employee_name" to null)).kind)
        assertEquals(ExceptionKind.SUPERVISOR, one(supervisor()).kind)
        assertEquals(ExceptionKind.NO_LOCATION, one(noLocation()).kind)
        // A kind without its own fields, or with them damaged, is unreadable.
        assertNull(Exceptions.list(listOf(rejection("entry" to null))))
        for (key in listOf("window_from", "window_to", "hand_marks", "team_marks", "hand_mark_percent")) assertNull(key, Exceptions.list(listOf(supervisor() - key)))
        assertNull(Exceptions.list(listOf(supervisor("hand_marks" to 6.5))))
        assertNull(Exceptions.list(listOf(supervisor("team_marks" to -1))))
        assertNull(Exceptions.list(listOf(supervisor("hand_mark_percent" to "many"))))
        for (key in listOf("window_from", "window_to", "no_location_check_ins")) assertNull(key, Exceptions.list(listOf(noLocation() - key)))
        assertNull(Exceptions.list(listOf(noLocation("window_to" to "next week"))))
        assertNull(Exceptions.list(listOf(rejection("kind" to "Return"))))
        assertNull(Exceptions.list(listOf(rejection() - "kind")))
    }

    @Test
    fun x3TheState() {
        assertEquals("Needs your answer", one(rejection()).state.word)
        assertEquals("Waiting for a fix", one(rejection("state" to "Under review")).state.word)
        assertEquals("Done", one(rejection("state" to "Closed")).state.word)
        assertEquals(Tone.WAITING, ExceptionState.UNDER_REVIEW.tone)
        assertNull(Exceptions.list(listOf(rejection("state" to "Reopened"))))
    }

    @Test
    fun x4TheSummary() {
        assertEquals("Worker One: the day of 02-Dec-26 was rejected on 03-Dec-26.", Exceptions.summary(one(rejection())))
        assertEquals("A worker: the day was rejected.", Exceptions.summary(one(rejection("employee" to null, "employee_name" to null, "attendance_date" to null, "rejected_at" to null))))
        assertEquals("EMP-1: the day of 02-Dec-26 was rejected on 03-Dec-26.", Exceptions.summary(one(rejection("employee_name" to null))))
        // The supervisor is a user ID: never shown.
        val said = Exceptions.summary(one(supervisor()))
        assertEquals("The supervisor marked 6 of 50 workers by hand (12 %) between 01-Dec-26 and 07-Dec-26.", said)
        assertFalse(said.contains("@"))
        assertEquals("The supervisor marked 6 of 48 workers by hand (12.5 %) between 01-Dec-26 and 07-Dec-26.", Exceptions.summary(one(supervisor("team_marks" to 48, "hand_mark_percent" to 12.5))))
        assertEquals("Staff Two checked in or out without a location on 3 days between 01-Dec-26 and 07-Dec-26.", Exceptions.summary(one(noLocation())))
        assertEquals("Someone checked in or out without a location on 1 day between 01-Dec-26 and 07-Dec-26.", Exceptions.summary(one(noLocation("employee" to null, "employee_name" to null, "no_location_check_ins" to 1))))
    }

    @Test
    fun x5HowLongOpen() {
        assertEquals("Open 4 days", Exceptions.openFor(one(rejection())))
        assertEquals("Open 1 day", Exceptions.openFor(one(rejection("days_open" to 1))))
        assertEquals("Opened today", Exceptions.openFor(one(rejection("days_open" to 0))))
        assertNull(Exceptions.openFor(one(rejection("state" to "Closed"))))
        assertNull(Exceptions.openFor(one(rejection("days_open" to null))))
    }

    @Test
    fun x6TheDetail() {
        val entry = mapOf(
            "state" to "Rejected", "attendance_status" to "Present", "shift" to "Day", "entry_type" to "Team", "captured_at" to "2026-12-02 08:05:00",
            "check_in_time" to "2026-12-02 08:00:00", "remarks" to "Came late", "review_remarks" to "Not on site", "latitude" to 12.9, "longitude" to 77.5,
            "location_missing" to 1, "captured_offline" to 0, "face_registration_unconfirmed" to 0, "verified_by" to "eng@example.com",
            "verification_flagged" to 1, "verification_remarks" to "Photo unclear", "has_photo" to 1,
        )
        val read = page(rejection(), "entry_details" to entry)
        assertEquals(listOf("Supervisor", "Process", "Technical", "Other"), read.causes)
        assertEquals(
            listOf("Marked: present", "Shift: Day", "In: 08:00", "Recorded: 02-Dec-26, 08:05", "Recorded without a location", "Remarks: Came late",
                "Reason for rejecting: Not on site", "The engineer flagged it: Photo unclear"),
            read.details,
        )
        // P316 (X2): what the server flags as wrong, by its fields, comes first on the page.
        assertEquals(listOf("Recorded without a location", "Reason for rejecting: Not on site", "The engineer flagged it: Photo unclear"), read.warnings)
        assertTrue(read.hasPhoto)
        // Never a user ID or a place as numbers.
        assertFalse(read.details.any { "@" in it || "12.9" in it })
        val capture = mapOf("state" to "Rejected", "shift" to "Night", "captured_at" to "2026-12-02 22:00:00", "captured_offline" to true, "note" to "Two faces", "has_photo" to false)
        val fromCapture = page(rejection("entry" to null, "face_capture" to "FFC-3"), "capture_details" to capture)
        assertEquals(listOf("Shift: Night", "Recorded: 02-Dec-26, 22:00", "Recorded without signal, sent later", "Note: Two faces"), fromCapture.details)
        assertEquals(listOf("Recorded without signal, sent later"), fromCapture.warnings)
        assertFalse(fromCapture.hasPhoto)
        assertEquals(emptyList<String>(), page(supervisor()).details)
        // The detail's numbers and yes/no come as text; read the same.
        assertEquals(6, page(supervisor()).exception.handMarks)
        assertEquals(BigDecimal("12.0"), page(supervisor()).exception.handMarkPercent)
        assertNull(Exceptions.page(detail(rejection(), "causes" to "Supervisor")))
        assertNull(Exceptions.page(detail(rejection(), "causes" to listOf("Supervisor", 3))))
        assertNull(Exceptions.page(detail(rejection()) - "causes"))
        assertNull(Exceptions.page(detail(rejection(), "entry_details" to "damaged")))
        assertNull(Exceptions.page(detail(rejection(), "entry_details" to entry + ("captured_at" to "soon"))))
        assertNull(Exceptions.page(detail(rejection(), "entry_details" to entry + ("location_missing" to "perhaps"))))
    }

    @Test
    fun x7WhoMayReview() {
        assertTrue(Exceptions.mayReview(one(rejection())))
        assertFalse(Exceptions.mayReview(one(rejection("can_review" to false))))
        assertFalse(Exceptions.mayReview(one(rejection("state" to "Closed"))))
        assertNull(Exceptions.args(page(rejection("can_review" to false)), Review.KEEP_OPEN, null, "Looked", "r".repeat(20)))
    }

    @Test
    fun x8WhatIsSent() {
        val open = page()
        assertEquals(
            mapOf("name" to "FAX-1", "state" to "Under review", "cause" to "Process", "action_taken" to "Spoke to the supervisor.", "revision" to "1", "request_id" to "r".repeat(20)),
            Exceptions.args(open, Review.KEEP_OPEN, "Process", "  Spoke to the supervisor. ", "r".repeat(20)),
        )
        // Kept open without a cause: no cause is sent; what was done is always sent (emptied, it is cleared).
        assertEquals(mapOf("name" to "FAX-1", "state" to "Under review", "action_taken" to "", "revision" to "1", "request_id" to "r".repeat(20)), Exceptions.args(open, Review.KEEP_OPEN, null, "", "r".repeat(20)))
        assertTrue("SD11: the revision shown is in the signed body", "\"revision\":\"1\"" in SignedDecision.body(Exceptions.args(open, Review.KEEP_OPEN, null, "", "r".repeat(20))!!))
        assertEquals("Closed", Exceptions.args(open, Review.CLOSE, "Other", "Done.", "r".repeat(20))!!["state"])
        // Closing needs both; a cause not on the server's list never goes.
        assertNull(Exceptions.args(open, Review.CLOSE, null, "Done.", "r".repeat(20)))
        assertEquals(Exceptions.CAUSE_NEEDED, Exceptions.problem(open, Review.CLOSE, null, "Done."))
        assertNull(Exceptions.args(open, Review.CLOSE, "Other", "   ", "r".repeat(20)))
        assertEquals(Exceptions.ACTION_NEEDED, Exceptions.problem(open, Review.CLOSE, "Other", "   "))
        assertNull(Exceptions.args(open, Review.KEEP_OPEN, "Weather", "Done.", "r".repeat(20)))
        assertEquals(Exceptions.refusal("cause_unknown"), Exceptions.problem(open, Review.KEEP_OPEN, "Weather", "Done."))
    }

    @Test
    fun x9WhatWasDoneIsCountedAsTheServerCounts() {
        val open = page()
        assertEquals(null, Exceptions.problem(open, Review.KEEP_OPEN, null, "a".repeat(2000)))
        assertEquals(Exceptions.ACTION_TOO_LONG, Exceptions.problem(open, Review.KEEP_OPEN, null, "a".repeat(2001)))
        // An emoji is one character, as the server counts.
        assertEquals(null, Exceptions.problem(open, Review.KEEP_OPEN, null, "👍".repeat(2000)))
        assertEquals(2001, Exceptions.length(Exceptions.limit("👍".repeat(2500))))
        assertEquals("short", Exceptions.limit("short"))
    }

    @Test
    fun x10TheFilters() {
        assertEquals(emptyMap<String, String?>(), Exceptions.filters(null, null, null))
        assertEquals(mapOf("state" to "Closed", "kind" to "No-location review", "site" to "Site A"), Exceptions.filters(ExceptionState.CLOSED, ExceptionKind.NO_LOCATION, "Site A"))
        assertEquals(mapOf("state" to "Under review"), Exceptions.filters(ExceptionState.UNDER_REVIEW, null, null))
        // P24: the new kind only when asked for, and to choose from only under Done.
        assertEquals(mapOf("state" to "Closed", "cancelled_days" to "1"), Exceptions.filters(ExceptionState.CLOSED, null, null, cancelledDays = true))
        assertTrue(ExceptionKind.DAY_CANCELLED in Exceptions.kinds(ExceptionState.CLOSED, true))
        for (state in listOf(null, ExceptionState.OPEN, ExceptionState.UNDER_REVIEW)) assertEquals(ExceptionKind.entries - ExceptionKind.DAY_CANCELLED, Exceptions.kinds(state, true))
        assertEquals("a server without it", ExceptionKind.entries - ExceptionKind.DAY_CANCELLED, Exceptions.kinds(ExceptionState.CLOSED, false))
    }

    @Test
    fun x11Refusals() {
        val codes = listOf(
            "not_allowed", "not_found", "changed", "exception_closed", "cause_needed", "action_needed", "cause_unknown", "state_unknown", "kind_unknown",
            "action_too_long", "correction_reason_needed", "correction_reason_too_long", "attendance_not_found", "attendance_cancelled", "attendance_mismatch",
            "correction_not_for_kind", "request_id_mismatch", "request_id_used", "request_id_needed", "request_id_invalid", "in_progress",
        )
        for (code in codes) {
            val words = Exceptions.refusal(code)
            assertTrue(code, words != null && words.isNotBlank() && "_" !in words)
        }
        assertEquals("This changed after you opened it. It has been read again.", Exceptions.refusal("changed"))
        assertEquals(Requests.sentence("request_id_mismatch"), Exceptions.refusal("request_id_mismatch"))
        // NP-13: the device and check-in refusals have the other signed decisions' sentences.
        for (code in listOf("phone_only", "no_check_in", "away_today", "key_suspended")) assertEquals(code, Presence.refusal(code), Exceptions.refusal(code))
        assertEquals("Decide this on your key phone.", Exceptions.refusal("phone_only"))
        assertNull(Exceptions.refusal("something_new"))
        assertNull(Exceptions.refusal(null))
    }

    @Test
    fun x12OutOfDate() {
        for (code in listOf("changed", "not_found", "exception_closed")) assertTrue(code, Exceptions.stale(code))
        for (code in listOf("not_allowed", "cause_needed", "in_progress", null)) assertFalse("$code", Exceptions.stale(code))
    }

    @Test
    fun x13TheRequestId() {
        val x = one(rejection())
        assertEquals(Exceptions.idKey(x, Review.CLOSE, "Other", "Done."), Exceptions.idKey(x, Review.CLOSE, "Other", " Done. "))
        assertNotEquals(Exceptions.idKey(x, Review.CLOSE, "Other", "Done."), Exceptions.idKey(x, Review.KEEP_OPEN, "Other", "Done."))
        assertNotEquals(Exceptions.idKey(x, Review.CLOSE, "Other", "Done."), Exceptions.idKey(x, Review.CLOSE, "Process", "Done."))
        assertNotEquals(Exceptions.idKey(x, Review.CLOSE, "Other", "Done."), Exceptions.idKey(one(rejection("revision" to 2)), Review.CLOSE, "Other", "Done."))
        assertEquals(LocalDate.of(2026, 12, 2), x.attendanceDate)
    }

    /** X14 (S4, NP-11): the people an exception names, "Name (Role)"; without a name today's words; not text: unreadable. */
    @Test
    fun x14OtherPeople() {
        val named = one(rejection("captured_by_name" to "Sam", "captured_by_role_word" to "Supervisor", "rejected_by_name" to "Ravi",
            "rejected_by_role_word" to "Project Manager", "reviewed_by_name" to "Meena", "reviewed_by_role_word" to null, "reviewed_at" to "2026-12-04 10:00:00"))
        assertEquals("Worker One: the day of 02-Dec-26 was rejected on 03-Dec-26 by Ravi (Project Manager).", Exceptions.summary(named))
        assertEquals(listOf("Marked by Sam (Supervisor).", "Last reviewed 04-Dec-26 by Meena."), Exceptions.people(named))
        assertEquals("Sam (Supervisor) marked 6 of 50 workers by hand (12 %) between 01-Dec-26 and 07-Dec-26.",
            Exceptions.summary(one(supervisor("supervisor_name" to "Sam", "supervisor_role_word" to "Supervisor"))))
        assertEquals("no name: the supervisor stays unnamed", "The supervisor marked 6 of 50 workers by hand (12 %) between 01-Dec-26 and 07-Dec-26.",
            Exceptions.summary(one(supervisor("supervisor_role_word" to "Supervisor"))))
        assertEquals(emptyList<String>(), Exceptions.people(one(rejection())))
        // The detail hands every top field on as text: the same words.
        assertEquals(named.rejectedBy, page(rejection("rejected_by_name" to "Ravi", "rejected_by_role_word" to "Project Manager")).exception.rejectedBy)
        assertNull("a name that is not text: unreadable", Exceptions.list(listOf(rejection("captured_by_name" to 5))))
    }

    /** X15 (R17): the photo of a rejection, from its entry or its face capture; its refusals in words, never "on the web". */
    @Test
    fun x15ThePhoto() {
        assertEquals(Exceptions.ENTRY_PHOTO to mapOf("name" to "FAE-9"), Exceptions.photoCall(one(rejection())))
        assertEquals(Exceptions.CAPTURE_PHOTO to mapOf("name" to "FAX-1"), Exceptions.photoCall(one(rejection("entry" to null, "face_capture" to "FFC-3"))))
        assertNull("a capture's photo only for a reviewer", Exceptions.photoCall(one(rejection("entry" to null, "face_capture" to "FFC-3", "can_review" to false))))
        assertNull(Exceptions.photoCall(one(supervisor())))
        assertNull(Exceptions.photoCall(one(noLocation())))
        assertEquals(Exceptions.PHOTO_GONE, Exceptions.photoRefusal(417, "no_photo"))
        assertEquals(Exceptions.PHOTO_GONE, Exceptions.photoRefusal(404, null))
        assertEquals(FaceQueue.PHOTO_LIMIT, Exceptions.photoRefusal(429, "limit_reached"))
        assertEquals(FaceQueue.PHOTO_FAILED, Exceptions.photoRefusal(null, null))
        for (code in listOf("not_allowed", "phone_only", null, "no_photo")) assertFalse(code.toString(), Exceptions.photoRefusal(403, code).contains("web"))
    }

    /** X20 (P24): the problem HR's cancel of an approved day opens, closed at once. */
    @Test
    fun x20ACancelledDay() {
        val row = rejection("kind" to "Approved day cancelled", "state" to "Closed", "days_open" to null, "rejected_at" to null, "rejected_by" to null, "rejection_remarks" to null,
            "cause" to "Technical", "correction_reason" to "Wrong worker marked", "reviewed_at" to "2026-12-05 10:00:00", "reviewed_by_name" to "Meena", "reviewed_by_role_word" to "HR Exec", "can_review" to false)
        val x = one(row)
        val day = { text: String -> Format.date(LocalDate.parse(text)) }
        assertEquals("a list with it stays readable", 2, Exceptions.list(listOf(rejection(), row))!!.size)
        assertEquals("Worker One's approved day was cancelled, ${day("2026-12-02")}", Exceptions.title(x))
        assertEquals("Worker One: the approved day of ${day("2026-12-02")} was cancelled on ${day("2026-12-05")} by Meena (HR Exec).", Exceptions.summary(x))
        assertFalse(Exceptions.mayReview(x))
        assertTrue("nobody reviewed it", Exceptions.people(x).none { it.startsWith("Last reviewed") })
        assertEquals(Exceptions.ENTRY_PHOTO to mapOf("name" to "FAE-9"), Exceptions.photoCall(x))
        val older = one(row + ("entry" to null))
        assertNull("an older problem has the entry: no photo here", Exceptions.photoCall(older))
        assertNull("no day", Exceptions.list(listOf(row - "attendance_date")))
    }

    /** X16 (R18): HR records the worked day with `can_record_day`; a status, a reason of up to 500; refusals in words. */
    @Test
    fun x16TheWorkedDay() {
        val open = page(rejection(), "can_record_day" to "true")
        assertTrue(open.canRecordDay)
        assertFalse(page().canRecordDay)
        assertEquals(mapOf("name" to "FAX-1", "status" to "Half Day", "reason" to "Worked, face not read", "revision" to "1", "request_id" to "R1"),
            Exceptions.dayArgs(open, "Half Day", "  Worked, face not read ", "R1"))
        assertNull("not allowed", Exceptions.dayArgs(page(), "Present", "Worked", "R1"))
        assertNull("another status", Exceptions.dayArgs(open, "Absent", "Worked", "R1"))
        assertNull("no reason", Exceptions.dayArgs(open, "Present", "  ", "R1"))
        assertEquals(Exceptions.DAY_REASON_TOO_LONG, Exceptions.dayProblem("x".repeat(501)))
        assertNull(Exceptions.dayProblem("😀".repeat(500)))
        assertEquals(Exceptions.dayKey(open.exception, "Present", "a"), Exceptions.dayKey(open.exception, "Present", " a "))
        assertFalse(Exceptions.dayKey(open.exception, "Present", "a") == Exceptions.dayKey(open.exception, "Half Day", "a"))
        assertTrue(Exceptions.stale("already_linked"))
        assertNull("the server's own sentence: HR may have cancelled the day meanwhile (P24)", Exceptions.dayRefusal("not_allowed"))
        assertTrue("and the problem is read again", Exceptions.stale("not_allowed", Exceptions.RECORD_DAY))
        for (code in listOf("record_day_off", "not_found", "changed", "already_linked", "status_unknown", "correction_reason_needed",
            "correction_reason_too_long", "attendance_not_found", "attendance_cancelled", "attendance_mismatch")) {
            val words = Exceptions.dayRefusal(code)
            assertTrue(code, words != null && !words.contains("web") && !words.contains("computer"))
        }
        assertTrue(SignedDecision.signs(Exceptions.RECORD_DAY))
        assertFalse(Exceptions.LINK_NOT_YET.contains("computer"))
    }

    /** X17 (P316): a cause without follow-up closes with no note; a follow-up cause closes only with one; an older server: every cause needs one. */
    @Test
    fun x17OneTap() {
        val now = page(rejection(), "follow_up_causes" to listOf("Process", "Technical", "Other"))
        assertEquals(listOf("Process", "Technical", "Other"), now.followUpCauses)
        assertEquals(Review.CLOSE, Exceptions.reviewFor(now, "Supervisor", ""))
        assertEquals(Review.KEEP_OPEN, Exceptions.reviewFor(now, "Technical", " "))
        assertEquals(Review.CLOSE, Exceptions.reviewFor(now, "Technical", "Phone replaced"))
        assertEquals(Review.CLOSE, Exceptions.reviewFor(now, null, ""))
        assertEquals(mapOf("name" to "FAX-1", "state" to "Closed", "cause" to "Supervisor", "action_taken" to "", "revision" to "1", "request_id" to "R1"),
            Exceptions.args(now, Review.CLOSE, "Supervisor", "", "R1"))
        assertEquals(Exceptions.ACTION_NEEDED, Exceptions.problem(now, Review.CLOSE, "Other", ""))
        assertEquals(Exceptions.CAUSE_NEEDED, Exceptions.problem(now, Review.CLOSE, null, ""))
        // An older server names no list: every cause needs what was done, as it did.
        val old = page()
        assertEquals(old.causes, old.followUpCauses)
        assertEquals(Review.KEEP_OPEN, Exceptions.reviewFor(old, "Supervisor", ""))
        assertNull("damaged list", Exceptions.page(detail(rejection(), "follow_up_causes" to "Process")))
        assertEquals(listOf("The supervisor's mistake", "How we do things on site", "Phone or app problem", "Something else", "Weather"),
            listOf("Supervisor", "Process", "Technical", "Other", "Weather").map(Exceptions::causeWord))
        assertEquals("Already answered by Meena at 10:00.", Exceptions.answeredBy(one(rejection("reviewed_by_name" to "Meena", "reviewed_at" to "2026-12-04 10:00:00"))))
        assertEquals("Already answered by someone else.", Exceptions.answeredBy(one(rejection())))
        assertEquals("Worker One's day was rejected, 02-Dec-26", Exceptions.title(one(rejection())))
        assertEquals("Site A - open 4 days", Exceptions.rowLine(one(rejection())))
    }

    /** X19 (P316): what was done, tapped: only the chosen follow-up cause's choices; sent apart from the typed note. */
    @Test
    fun x19TappedChoices() {
        val choices = mapOf("Technical" to listOf("Phone replaced", "App updated"), "Process" to listOf("Supervisor told"))
        val now = page(rejection(), "follow_up_causes" to listOf("Process", "Technical", "Other"), "action_choices" to choices)
        assertEquals(choices, now.actionChoices)
        assertEquals(listOf("Phone replaced", "App updated"), Exceptions.choices(now, "Technical"))
        assertEquals(emptyList<String>(), Exceptions.choices(now, "Other"))
        assertEquals(emptyList<String>(), Exceptions.choices(now, "Supervisor"))
        assertNull("another cause's choice", Exceptions.choice(now, "Technical", "Supervisor told"))
        assertEquals(Review.CLOSE, Exceptions.reviewFor(now, "Technical", "", "Phone replaced"))
        assertEquals(Review.KEEP_OPEN, Exceptions.reviewFor(now, "Technical", "", "Supervisor told"))
        assertEquals("Phone replaced", Exceptions.args(now, Review.CLOSE, "Technical", "", "R1", "Phone replaced")!!["action_choice"])
        assertFalse("action_choice" in Exceptions.args(now, Review.CLOSE, "Technical", "New phone", "R1", "Supervisor told")!!)
        assertEquals(Exceptions.ACTION_NEEDED, Exceptions.problem(now, Review.CLOSE, "Technical", "", "Supervisor told"))
        assertTrue(Exceptions.idKey(now.exception, Review.CLOSE, "Technical", "", "Phone replaced") != Exceptions.idKey(now.exception, Review.CLOSE, "Technical", "", "App updated"))
        assertEquals(emptyMap<String, List<String>>(), page().actionChoices)
        assertNull("damaged", Exceptions.page(detail(rejection(), "action_choices" to mapOf("Technical" to "Phone replaced"))))
        assertEquals("Phone replaced", one(rejection("action_choice" to "Phone replaced")).actionChoice)
        assertTrue(Exceptions.refusal("action_choice_unknown")!!.isNotBlank())
    }

    /** #460 review: a note of only spaces or zero-width characters is no note: it neither closes nor goes. */
    @Test
    fun anInvisibleNote_isBlank() {
        val open = page(rejection())
        // The same rule as the server's exception_rules.visible: private-use characters or combining marks alone are no note.
        for (note in listOf("\u200B", "\u200B\u200C\u200D", " \u2060 ", "\uFEFF", "\uE000\uF8FF", "\u0301\u0302")) {
            assertTrue(note, Exceptions.blank(note))
            assertEquals(Review.KEEP_OPEN, Exceptions.reviewFor(open, "Technical", note))
            assertEquals(Exceptions.ACTION_NEEDED, Exceptions.problem(open, Review.CLOSE, "Technical", note))
        }
        assertFalse(Exceptions.blank("\u200BOk"))
        assertFalse(Exceptions.blank("e\u0301"))
        assertFalse(Exceptions.blank("\uD83D\uDE00"))
        // #460 review: a paid day is said in HR's own words.
        assertEquals(HrWrites.PAYROLL_DONE, Exceptions.dayRefusal("payroll_done"))
        assertEquals("", Exceptions.args(open, Review.KEEP_OPEN, "Technical", "\u200B", "r")!!["action_taken"])
    }

    /** X18 (P316): the Why at Reject goes only to a server that takes it; the answer says closed or open. */
    @Test
    fun x18WhyAtReject() {
        assertTrue(Exceptions.takesCause("cd5d3d2ab7ee"))
        assertFalse(Exceptions.takesCause("d594da4ad1f9"))
        assertFalse(Exceptions.takesCause(null))
        // #460 review: like every contract set, a newer server the app does not know yet keeps the Why (a renewal never drops it).
        assertTrue(Exceptions.takesCause("0123456789ab"))
        assertTrue(Exceptions.CAUSE_CONTRACTS.all { it in SignIn.KNOWN_CONTRACTS })
        // The answer follows the problem's state the server sends, also on a repeat that kept the first answer.
        assertEquals("Rejected. The problem is closed.", Exceptions.rejectedSaid("Closed", "Technical"))
        assertEquals("Rejected. The problem stays open until someone writes what was done.", Exceptions.rejectedSaid("Under review", "Supervisor"))
        assertNull(Exceptions.rejectedSaid("Open", "Supervisor"))
        assertEquals("Rejected. The problem is closed.", Exceptions.rejectedSaid(null, "Supervisor"))
        assertNull(Exceptions.rejectedSaid(null, null))
        assertTrue("every app contract set knows it", "cd5d3d2ab7ee" in SignIn.KNOWN_CONTRACTS)
        assertEquals("Rejected. The problem is closed.", Exceptions.rejectedWith("Supervisor"))
        assertEquals("Rejected. The problem stays open until someone writes what was done.", Exceptions.rejectedWith("Technical"))
        assertEquals("A reason goes only with Reject. Nothing was changed.", Exceptions.refusal("cause_not_for_approve"))
    }
}
