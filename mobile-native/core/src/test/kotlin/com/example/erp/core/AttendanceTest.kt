package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Attendance.kt, named by the row's number. */
class AttendanceTest {
    private val today = LocalDate.of(2026, 11, 30)
    private val at = LocalDateTime.of(2026, 11, 30, 8, 57, 3)
    private val day = SiteShift("SHIFT-DAY", "Day", "08:00", "20:00", today)
    private val night = SiteShift("SHIFT-NIGHT", "Night", "20:00", "08:00", today)
    private val fence = Fence(17.0, 78.0, 100.0, 50.0)
    private val site = CheckInSite("SITE-A", "Site A", fence, listOf(day, night), "SHIFT-DAY", selfPhotoRequired = true)
    private val inside = PlaceRead.Fix(17.0, 78.0, 12.0, at)

    /** 239.9 m north of the centre: 139.9 m outside the 100 m fence. */
    private val outside = PlaceRead.Fix(17.0 + 239.9 / 111194.9266, 78.0, 12.0, at)
    private val teamSite = TeamSite("SITE-A", "Site A", supervisor = true, approver = false, verifier = false, shifts = listOf(day, night), shiftNow = "SHIFT-DAY", assets = listOf(SiteAsset("AST-1", "Excavator 1")))

    private fun entry(state: String, date: LocalDate = today, shift: String = "SHIFT-DAY", out: LocalDateTime? = null, siteName: String = "SITE-A", remarks: String? = null, method: String? = null) =
        OwnEntry("FAE-1", siteName, shift, date, state, at, out, method, revision = 3, reviewRemarks = remarks)

    private fun worker(id: String, state: String = Attendance.NOT_RECORDED, entry: String? = null, capture: Boolean = true, edit: Boolean = false, machine: Boolean = false) =
        TeamWorker(id, "Worker $id", "Helper", machine, entry, state, if (entry != null) 2 else null, capture, edit)

    @Test
    fun o1_insideTheFence_saysInsideAndSendsThePlaceWithItsTimeOnTheServersClock() {
        assertEquals(PlaceLine(PlaceKind.INSIDE, "Inside the site."), Attendance.placeLine(fence, "Site A", inside))
        val sent = Attendance.checkInFields("SITE-A", inside, null, "req-0000000000000001", clockOffsetS = 120)
        assertEquals(setOf("site", "request_id", "latitude", "longitude", "accuracy_m", "gps_captured_at"), sent.keys)
        assertEquals("the phone's clock plus the measured difference", "2026-11-30 08:59:03", sent["gps_captured_at"])
        assertFalse("the server chooses the shift: none is sent", "shift" in sent)
    }

    @Test
    fun o2_outsideTheFence_saysHowFarAndIsStillSent() {
        val line = Attendance.placeLine(fence, "Site A", outside)
        assertEquals(PlaceLine(PlaceKind.OUTSIDE, "About 140 m outside Site A.", 140), line)
        // The server decides: the place goes as it is.
        assertEquals(outside.latitude, Attendance.checkInFields("SITE-A", outside, null, "req-0000000000000001", 0)["latitude"])
        val refusal = Attendance.refusal("outside_fence", "You are outside this site's permitted attendance area.", "Site A", line)
        assertEquals("You are about 140 m outside Site A. Go to the site and read the place again.", refusal.sentence)
        assertEquals(After.READ_PLACE, refusal.after)
    }

    @Test
    fun o3_noLocation_saysWhyAndGoesWithItsMarkAndNoNumbers() {
        for (why in NoPlace.entries) {
            val place = PlaceRead.Missing(why)
            assertEquals(PlaceLine(PlaceKind.MISSING, why.line), Attendance.placeLine(fence, "Site A", place))
            assertEquals(mapOf<String, Any?>("site" to "SITE-A", "request_id" to "req-0000000000000001", "no_location" to true), Attendance.checkInFields("SITE-A", place, null, "req-0000000000000001", 0))
        }
        assertEquals(NoPlace.entries.size, NoPlace.entries.map { it.line }.toSet().size)
        assertTrue(Attendance.checkedIn(mapOf("state" to "Submitted", "location_missing" to "true"), true).endsWith("No location was recorded, so the approver decides."))
        // P215 (S8): kept outside every zone of the site, in plain words; without the field nothing more is said.
        assertEquals(
            "Checked in at 08:57. Waiting for approval. Saved outside the site's zones, so your manager will check it.",
            Attendance.checkedIn(mapOf("state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03", "outside_zones" to "true", "outside_fence" to "true"), true),
        )
        assertEquals("Checked in at 08:57. Waiting for approval.", Attendance.checkedIn(mapOf("state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03", "outside_zones" to "false"), true))
    }

    @Test
    fun o4_aMadeUpLocation_isSaidAndSentWithItsMark() {
        val mock = inside.copy(mock = true)
        assertEquals(PlaceKind.MADE_UP, Attendance.placeLine(fence, "Site A", mock).kind)
        val sent = Attendance.checkInFields("SITE-A", mock, null, "req-0000000000000001", 0)
        assertEquals(true, sent["mock_location"])
        assertEquals("the numbers go along: the server records the attempt", 17.0, sent["latitude"])
        assertFalse("a real place carries no mark", "mock_location" in Attendance.checkInFields("SITE-A", inside, null, "req-0000000000000001", 0))
        assertEquals(After.PHONE_SETTINGS, Attendance.refusal("mock_location", "x").after)
    }

    @Test
    fun o5_theSelfie_isSentOnlyWhenOneWasTaken() {
        assertEquals("data:image/jpeg;base64,AAAA", Attendance.checkInFields("SITE-A", inside, "data:image/jpeg;base64,AAAA", "req-0000000000000001", 0)["photo"])
        assertFalse("photo" in Attendance.checkInFields("SITE-A", inside, null, "req-0000000000000001", 0))
        assertEquals(AttendanceRefusal("This site needs a selfie.", After.SELFIE), Attendance.refusal("photo_needed", "Take a selfie to check in."))
        // Whether the site wants one is the server's field, read as it is sent (true or 1).
        val sites = Attendance.checkInSites(mapOf("check_in_sites" to listOf(siteRow("SITE-A", true), siteRow("SITE-B", 0))))!!
        assertEquals(listOf(true, false), sites.map { it.selfPhotoRequired })
    }

    private fun siteRow(name: String, photo: Any?) = mapOf(
        "name" to name, "label" to "Site", "latitude" to 17.0, "longitude" to 78.0, "radius_m" to 100, "maximum_accuracy_m" to 50, "shift_now" to "SHIFT-DAY",
        "self_photo_required" to photo, "shifts" to listOf(mapOf("name" to "SHIFT-DAY", "label" to "Day", "start" to "08:00", "end" to "20:00", "attendance_date" to "2026-11-30")),
    )

    @Test
    fun o6_alreadyCheckedIn_offersCheckOutAndTheRefusalLeadsToARefresh() {
        val now = Attendance.ownNow(site, listOf(entry("Submitted")))
        assertEquals(OwnAction.CHECK_OUT, now.action)
        assertEquals("Checked in at 08:57. Waiting for approval.", now.line)
        assertEquals(AttendanceRefusal("You are already checked in for this shift.", After.REFRESH), Attendance.refusal("already_checked_in", "x"))
    }

    @Test
    fun o7_checkOutWithoutACheckIn_isNeverOffered() {
        assertEquals(OwnAction.CHECK_IN, Attendance.ownNow(site, emptyList()).action)
        // Checked out already: nothing more.
        val done = Attendance.ownNow(site, listOf(entry("Approved", out = at.plusHours(9))))
        assertNull(done.action)
        assertEquals("Checked in at 08:57, checked out at 17:57. Approved.", done.line)
        assertEquals(After.REFRESH, Attendance.refusal("no_open_check_in", "x").after)
        assertEquals(mapOf<String, Any?>("name" to "FAE-1", "request_id" to "req-0000000000000001", "no_location" to true), Attendance.checkOutFields("FAE-1", PlaceRead.Missing(NoPlace.NO_FIX), "req-0000000000000001", 0))
    }

    @Test
    fun o8_aShiftOverMidnight_belongsToTheDateTheServerSays() {
        // 01:00 on 1 December: the server still takes the night shift, whose entry belongs to 30 November.
        val atNight = site.copy(shiftNow = "SHIFT-NIGHT")
        assertEquals(today, Attendance.attendanceDate(atNight.shifts, atNight.shiftNow))
        assertEquals("Night shift, 20:00 to 08:00", Attendance.shiftLine(atNight.shifts, atNight.shiftNow))
        assertEquals(OwnAction.CHECK_OUT, Attendance.ownNow(atNight, listOf(entry("Submitted", shift = "SHIFT-NIGHT"))).action)
        // After the server moved on to the next night (date 1 December), yesterday's entry is not today's.
        val next = atNight.copy(shifts = listOf(day, night.copy(attendanceDate = today.plusDays(1))))
        assertEquals(OwnAction.CHECK_IN, Attendance.ownNow(next, listOf(entry("Submitted", shift = "SHIFT-NIGHT"))).action)
    }

    @Test
    fun o9_everyRefusalCode_hasItsOwnSentenceAndAWayOn() {
        val server = "The server's own sentence."
        for (code in Attendance.CODES - "refused") {
            val refusal = Attendance.refusal(code, server)
            assertTrue("$code has its own sentence", refusal.sentence != server && refusal.sentence.endsWith("."))
        }
        // `refused`, a code this app does not know and no code at all: the server's words, and back.
        for (code in listOf("refused", "something_new", null)) assertEquals(AttendanceRefusal(server, After.BACK), Attendance.refusal(code, server))
        val leads = Attendance.CODES.associateWith { Attendance.refusal(it, server).after }
        assertEquals(After.READ_PLACE, leads["location_inaccurate"])
        assertEquals(After.READ_PLACE, leads["location_old"])
        // O24 (ead47fb): without a Poor GPS site, the location must be on; at one, going on without it is offered.
        assertEquals(After.PHONE_SETTINGS, leads["location_needed"])
        assertEquals(After.PHONE_SETTINGS, leads["location_invalid"])
        assertEquals(After.WITHOUT_LOCATION, Attendance.refusal("location_needed", server, noLocation = true).after)
        assertEquals(After.REASON, leads["reason_needed"])
        assertEquals(After.REASON, leads["remarks_too_long"])
        assertEquals(After.REFRESH, leads["closed_automatically"])
        assertEquals(After.REFRESH, leads["rejected_final"])
        assertEquals(After.BACK, leads["supervisor_records"])
        // 29, and since P159 the four of teams by department and the nine of team requests, three of 6fb435cb, and five
        // of P157 (every write once: request_id_mismatch, request_id_invalid, attempt_id_needed, in_progress, payload_invalid),
        // and the thirteen of P172 (O34: the key phone, the signature, the step, offline, the own face at the server), and
        // P174's one for a check-in (O41).
        assertEquals(64, Attendance.CODES.toSet().size)
    }

    @Test
    fun o10_aRetrySendsTheSameRequestAndTheCodeOfARefusalIsKeptForItsOwnRequestOnly() {
        val fields = Attendance.checkInFields("SITE-A", inside, null, "req-0000000000000001", 0)
        assertEquals("the same fields give the same payload", Attendance.payload(fields), Attendance.payload(fields))
        val answers = ArrayDeque(listOf<Reply>(Reply.NoConnection("test"), Reply.Answer(417, "Outside.", mapOf("code" to "outside_fence")), Reply.Answer(200)))
        val codes = RefusalCodes { _, _, _ -> answers.removeFirst() }
        val saver = Saver(Tracer(), codes)
        assertEquals(Outcome.NO_CONNECTION, saver.save("req-0000000000000001", "Check in", Attendance.CHECK_IN, Attendance.payload(fields)).outcome)
        assertNull(codes.take("req-0000000000000001"))
        assertEquals(Outcome.REFUSED, saver.save("req-0000000000000001", "Check in", Attendance.CHECK_IN, Attendance.payload(fields)).outcome)
        assertNull("another request's code is not this one's", codes.take("req-0000000000000002"))
        assertEquals("outside_fence", codes.take("req-0000000000000001"))
        assertNull("taken once", codes.take("req-0000000000000001"))
        assertEquals(Outcome.SAVED, saver.save("req-0000000000000001", "Check in", Attendance.CHECK_IN, Attendance.payload(fields)).outcome)
        assertNull(codes.take("req-0000000000000001"))
    }

    @Test
    fun o12_aLocationLessExactThanTheSiteAllows_isSaidOnlyWhenTheSiteGivesItsLimit() {
        val rough = inside.copy(accuracyM = 260.4)
        assertEquals(PlaceLine(PlaceKind.INEXACT, "Location not exact enough (about 260 m)."), Attendance.placeLine(fence, "Site A", rough))
        // No limit from the server: the app has none of its own.
        assertEquals(PlaceKind.INSIDE, Attendance.placeLine(fence.copy(maximumAccuracyM = null), "Site A", rough).kind)
    }

    @Test
    fun o13_aSiteWithoutAFence_claimsNeitherInsideNorOutside() {
        for (open in listOf(null, Fence(null, null, null, null), fence.copy(radiusM = 0.0), fence.copy(radiusM = null), fence.copy(latitude = null))) {
            assertEquals(PlaceLine(PlaceKind.NO_FENCE, "Location found, exact to about 12 m."), Attendance.placeLine(open, "Office", outside))
        }
    }

    @Test
    fun o14_theEntrysState_decidesTheOneButton() {
        fun action(state: String, out: LocalDateTime? = null) = Attendance.ownNow(site, listOf(entry(state, out = out, remarks = "Photo unclear"))).action
        assertEquals(OwnAction.CHECK_OUT, action("Submitted"))
        assertEquals(OwnAction.CHECK_OUT, action("Approved"))
        assertNull(action("Submitted", at.plusHours(1)))
        // No return for correction (P155): an older "Returned" entry is shown as rejected, with nothing to do.
        assertNull(action("Returned"))
        assertNull("a rejection is final", action("Rejected"))
        assertNull("an unknown word allows nothing", action("Archived"))
        assertNull(action("Pending Verification"))
        val rejected = "Your check-in was rejected. A rejection is final: the day is not counted. The project manager reviews it."
        assertEquals(rejected, Attendance.ownNow(site, listOf(entry("Returned", remarks = "Photo unclear"))).line)
        assertEquals(rejected, Attendance.ownNow(site, listOf(entry("Rejected", remarks = "Photo unclear"))).line)
        // P24: HR cancelled the approved day: nothing to do here, and neither approved nor rejected.
        val cancelled = Attendance.ownNow(site, listOf(entry("Cancelled")))
        assertNull(cancelled.action)
        assertEquals(ApprovedDays.WORKER_LINE, cancelled.line)
        assertEquals(ApprovedDays.WORKER_HALF, Attendance.ownNow(site, listOf(entry("Cancelled").copy(halfDay = true))).line)
        assertEquals(ApprovedDays.WORKER_NOT_COUNTED, Attendance.ownNow(site, listOf(entry("Cancelled").copy(halfDay = false))).line)
        assertEquals(Tone.PLAIN to "Cancelled", Attendance.ownWord("Cancelled", unapprovedWaiting = true))
        // Closed by the system, not by the person: said so.
        assertEquals("Checked in at 08:57, checked out at 20:57 by the system. Approved.", Attendance.ownNow(site, listOf(entry("Approved", out = at.plusHours(12), method = "Automatic (12 hours)"))).line)
        // No shift now: nothing to do, said plainly.
        assertNull(Attendance.ownNow(site.copy(shiftNow = null), emptyList()).action)
    }

    @Test
    fun o15_aCheckInNotYetApproved_isWaitingOrPresentAsTheSettingSays() {
        assertEquals(Tone.WAITING to "Waiting for approval", Attendance.ownWord("Submitted", unapprovedWaiting = true))
        assertEquals(Tone.GOOD to "Present", Attendance.ownWord("Submitted", unapprovedWaiting = false))
        for (waiting in listOf(true, false)) {
            assertEquals(Tone.GOOD to "Approved", Attendance.ownWord("Approved", waiting))
            assertEquals(Tone.WRONG to "Rejected", Attendance.ownWord("Rejected", waiting))
            // No return for correction (P155): an older returned entry reads as rejected.
            assertEquals(Tone.WRONG to "Rejected", Attendance.ownWord("Returned", waiting))
            assertEquals(Tone.CARE to "Unknown", Attendance.ownWord("Archived", waiting))
        }
    }

    @Test
    fun o17_theResult_isWhatTheServerAnswered() {
        assertEquals("Checked in at 08:57. Waiting for approval.", Attendance.checkedIn(mapOf("state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03.123456", "location_missing" to "false"), true))
        assertEquals("Checked in at 08:57. Present.", Attendance.checkedIn(mapOf("state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03"), false))
        assertEquals("Checked in at 08:57. Approved.", Attendance.checkedIn(mapOf("state" to "Approved", "check_in_time" to "2026-11-30 08:57:03"), true))
        // A repeated request answers the name and the state only.
        assertEquals("Checked in. Approved.", Attendance.checkedIn(mapOf("name" to "FAE-1", "state" to "Approved"), true))
        assertEquals("Checked in. The answer has a state this app does not know.", Attendance.checkedIn(mapOf("name" to "FAE-1"), true))
        assertEquals("Checked out at 18:04.", Attendance.checkedOut(mapOf("check_out_time" to "2026-11-30 18:04:00", "checkout_method" to "Self check-out")))
        assertEquals("Checked out at 18:04. No location was recorded.", Attendance.checkedOut(mapOf("check_out_time" to "2026-11-30 18:04:00", "checkout_method" to "Self check-out, no location")))
    }

    @Test
    fun o20_someoneElsesOrADamagedEntry_isNeverTakenForTodaysOwn() {
        // The same day at another site, another shift, or another day: not today's entry here.
        assertEquals(OwnAction.CHECK_IN, Attendance.ownNow(site, listOf(entry("Submitted", siteName = "SITE-B"), entry("Submitted", shift = "SHIFT-NIGHT"), entry("Submitted", date = today.minusDays(1)))).action)
        val row = mapOf("name" to "FAE-1", "site" to "SITE-A", "shift" to "SHIFT-DAY", "attendance_date" to "2026-11-30", "state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03", "revision" to 1, "location_missing" to 1)
        val read = Attendance.ownDays(listOf(row))!!.single()
        assertEquals(OwnEntry("FAE-1", "SITE-A", "SHIFT-DAY", today, "Submitted", at, locationMissing = true, revision = 1), read)
        // A row without its name, date or state, or an answer that is no list: unreadable, never "no entries".
        for (gone in listOf("name", "attendance_date", "state", "site")) assertNull(gone, Attendance.ownDays(listOf(row, row - gone)))
        assertNull(Attendance.ownDays(listOf(row + ("attendance_date" to "30/11/2026"))))
        assertNull(Attendance.ownDays(null))
        assertNull(Attendance.ownDays("error"))
        assertEquals(emptyList<OwnEntry>(), Attendance.ownDays(emptyList<Any>()))
        assertNull(Attendance.checkInSites(mapOf("check_in_sites" to listOf(siteRow("SITE-A", true) - "name"))))
        assertEquals(125L, Attendance.clockOffset(mapOf("server_now" to "2026-11-30 08:59:08.5"), at))
        assertNull(Attendance.clockOffset(emptyMap(), at))
    }

    @Test
    fun t1toT4_whatMayBeDoneWithAWorker_comesFromTheServersCanFields() {
        assertEquals(WorkerAction.MARK to null, Attendance.workerAction(worker("W1"), "ME"))
        assertEquals("T2: not of my team", null to "Not on your team: another supervisor marks this worker.", Attendance.workerAction(worker("W2", capture = false), "ME"))
        assertEquals("T3: my own record", null to "This is you. Use your own check-in.", Attendance.workerAction(worker("ME"), "ME"))
        assertEquals("T4: recorded by another supervisor", null to "Recorded by another supervisor.", Attendance.workerAction(worker("W3", "Submitted", entry = null), "ME"))
        assertEquals(WorkerAction.CHANGE to null, Attendance.workerAction(worker("W1", "Draft", "FAE-9", edit = true), "ME"))
        assertEquals(WorkerAction.OPEN to null, Attendance.workerAction(worker("W1", "Submitted", "FAE-9"), "ME"))
        val rejected = WorkerAction.OPEN to "Rejected: final. The day is not counted. The project manager reviews it."
        // T12: no return for correction (P155); an older returned entry is rejected and only opened, even with can_edit.
        assertEquals("T12", rejected, Attendance.workerAction(worker("W1", "Returned", "FAE-9", edit = true), "ME"))
        assertEquals("a returned entry I may not edit is only opened", rejected, Attendance.workerAction(worker("W1", "Returned", "FAE-9"), "ME"))
        assertEquals("T13: even if the server said can_edit", rejected, Attendance.workerAction(worker("W1", "Rejected", "FAE-9", edit = true), "ME"))
        assertEquals("T14", null to "The answer has a state this app does not know.", Attendance.workerAction(worker("W1", "Archived", "FAE-9", edit = true), "ME"))
    }

    @Test
    fun t5toT8_aMark_sendsWhatTheCallNeedsAndSaysWhatIsMissing() {
        val helper = worker("W1")
        val driver = worker("W2", machine = true)
        assertEquals("Choose Present or Absent.", Attendance.markProblem(MarkForm(), helper, teamSite, inside, false))
        // Present not offered (face not connected, not registered): the sentence names only what is offered.
        assertEquals("Only Absent can be chosen now.", Attendance.markProblem(MarkForm(), helper, teamSite, inside, false, presentOffered = false))
        // T5 and T6: always by face (P155; MD, 1 Dec: every site), a change too.
        assertEquals("Take the worker's photo.", Attendance.markProblem(MarkForm(present = true), helper, teamSite, inside, false))
        assertNull(Attendance.markProblem(MarkForm(present = true), helper, teamSite, inside, true))
        assertEquals("a site that wants none: by face all the same", "Take the worker's photo.", Attendance.markProblem(MarkForm(present = true), helper, teamSite.copy(photoForPresent = false), inside, false))
        val faceSite = teamSite.copy(photoForPresent = false)
        assertEquals("by face, whatever the photo setting", "Take the worker's photo.", Attendance.markProblem(MarkForm(present = true), helper, faceSite, inside, false))
        assertEquals("by face, a change too", "Take the worker's photo.", Attendance.markProblem(MarkForm(present = true), worker("W1", "Draft", "FAE-9", edit = true), faceSite, inside, false))
        // Without a face mark (an older caller) no `chosen_by` goes: never `by_hand` on every mark.
        val present = Attendance.markFields("SITE-A", "SHIFT-DAY", helper, MarkForm(present = true), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals("Present", present["attendance_status"])
        assertEquals("data:x", present["photo"])
        assertEquals("Not applicable", present["work_mode"])
        assertFalse("chosen_by" in present || "attempt_id" in present || "session_attempts" in present)
        // By face: `matched` with the attempt that recognised the worker.
        val matched = Attendance.markFields("SITE-A", "SHIFT-DAY", helper, MarkForm(present = true), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0, FaceMark(FaceMark.MATCHED, attemptId = "attempt-000000000001"))
        assertEquals(listOf("matched", "attempt-000000000001"), listOf(matched["chosen_by"], matched["attempt_id"]))
        assertFalse("session_attempts" in matched)
        // A hand mark carries the capture session's failed attempt IDs, as a JSON list.
        val byHand = Attendance.markFields("SITE-A", "SHIFT-DAY", helper, MarkForm(present = true), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0, FaceMark(FaceMark.PICKED, sessionAttempts = listOf("a1", "a2")))
        assertEquals("picked", byHand["chosen_by"])
        assertFalse("attempt_id" in byHand)
        assertTrue(Attendance.json(byHand), "\"session_attempts\":[\"a1\",\"a2\"]" in Attendance.json(byHand))
        assertEquals(listOf("req-0000000000000001", "cap-0000000000000001"), listOf(present["request_id"], present["capture_id"]))
        assertFalse("a new entry names none", "name" in present || "revision" in present || "asset" in present)
        // T7: absent needs a reason and carries no photo and no machine.
        assertEquals("Add the reason for the absence.", Attendance.markProblem(MarkForm(present = false, remarks = "  "), driver, teamSite, inside, true))
        val absent = Attendance.markFields("SITE-A", "SHIFT-DAY", driver, MarkForm(present = false, operating = true, asset = "AST-1", remarks = "Sick"), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals(listOf("Absent", "Not applicable", "Sick"), listOf(absent["attendance_status"], absent["work_mode"], absent["remarks"]))
        assertFalse("photo" in absent || "asset" in absent || "chosen_by" in absent)
        // T8: the work mode only for a worker who needs a machine.
        assertEquals("Choose Operating with a machine, or Standby.", Attendance.markProblem(MarkForm(present = true), driver, teamSite, inside, true))
        assertEquals("Choose the machine this worker operates.", Attendance.markProblem(MarkForm(present = true, operating = true, asset = "AST-9"), driver, teamSite, inside, true))
        assertNull(Attendance.markProblem(MarkForm(present = true, operating = false), driver, teamSite, inside, true))
        val operating = Attendance.markFields("SITE-A", "SHIFT-DAY", driver, MarkForm(present = true, operating = true, asset = "AST-1"), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals(listOf("Operating", "AST-1"), listOf(operating["work_mode"], operating["asset"]))
        val standby = Attendance.markFields("SITE-A", "SHIFT-DAY", driver, MarkForm(present = true, operating = false, asset = "AST-1"), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals("Standby", standby["work_mode"])
        assertFalse("asset" in standby)
        assertEquals("The text is too long: at most 2000 characters.", Attendance.markProblem(MarkForm(present = false, remarks = "x".repeat(2001)), helper, teamSite, inside, true))
    }

    @Test
    fun t9_counts_areTheServersNumbersAndTheRowsStates() {
        val sheet = TeamSheet(
            listOf(worker("W1"), worker("W2", "Draft", "FAE-2", edit = true), worker("W3", "Submitted", "FAE-3"), worker("W4", "Returned", "FAE-4", edit = true), worker("W5", "Draft", entry = null)),
            total = 5, truncated = false, attendanceDate = today, missing = 4,
        )
        assertEquals(TeamCounts(total = 5, marked = 4, sent = 1, toSend = 1), Attendance.counts(sheet))
        assertEquals("only my own drafts are sent; a returned one is corrected first", listOf("W2"), Attendance.sendable(sheet).map { it.employee })
        val read = Attendance.teamSheet(mapOf(
            "workers" to listOf(mapOf("employee" to "W1", "employee_name" to "Worker W1", "designation" to "Helper", "machine_required" to 1, "entry" to null, "state" to "Not recorded", "revision" to null, "can_capture" to true, "can_edit" to false)),
            "total" to 501, "truncated" to true, "attendance_date" to "2026-11-30", "missing" to 501,
        ))!!
        assertEquals(TeamWorker("W1", "Worker W1", "Helper", machineRequired = true, canCapture = true), read.workers.single())
        assertTrue(read.truncated)
        assertNull("a worker without a name makes the team unreadable", Attendance.teamSheet(mapOf("workers" to listOf(mapOf("employee" to "W1", "state" to "Draft")), "total" to 1, "missing" to 1)))
        assertNull(Attendance.teamSheet(mapOf("total" to 1, "missing" to 1)))
    }

    /** R6 (owner PR #359): `next_offset` says where the next 500 start; "Show next 500" adds them, each worker once. */
    @Test
    fun t33_overFiveHundred_theNextPageIsReadAndAdded() {
        fun row(id: String) = mapOf("employee" to id, "employee_name" to "Worker $id", "state" to "Not recorded")
        fun page(ids: List<String>, offset: Int, next: Any?, day: String = "2026-11-30") = mapOf(
            "workers" to ids.map(::row), "total" to 3, "truncated" to true, "attendance_date" to day, "missing" to 3, "offset" to offset, "next_offset" to next,
        )
        val first = Attendance.teamSheet(page(listOf("W1", "W2"), 0, "2"))!!
        assertEquals(2, first.nextOffset)
        val second = Attendance.teamSheet(page(listOf("W2", "W3"), 2, null))!!
        assertNull("the last page", second.nextOffset)
        val both = Attendance.morePages(first, second)
        assertEquals(listOf("W1", "W2", "W3"), both.workers.map { it.employee })
        assertNull(both.nextOffset)
        assertEquals(3, both.total)
        // A page of another day (the shift moved on between the reads) is not added.
        val tomorrow = Attendance.teamSheet(page(listOf("W3"), 2, null, "2026-12-01"))!!
        assertEquals(first, Attendance.morePages(first, tomorrow))
        assertEquals(mapOf("site" to "S", "shift" to "Day"), Attendance.teamArgs("S", "Day"))
        assertEquals(mapOf("site" to "S", "shift" to "Day", "offset" to "500"), Attendance.teamArgs("S", "Day", 500))
    }

    /** R6: an older server sends no `next_offset`: the first 500 as before; a damaged one makes the team unreadable. */
    @Test
    fun t34_anOlderServerOrADamagedNextOffset() {
        val old = mapOf("workers" to emptyList<Any>(), "total" to 600, "truncated" to true, "missing" to 600)
        assertNull(Attendance.teamSheet(old)!!.nextOffset)
        assertNull("not a number", Attendance.teamSheet(old + ("next_offset" to "more")))
        assertNull("not past the offset", Attendance.teamSheet(old + mapOf("offset" to 500, "next_offset" to 500)))
        assertNull("not whole", Attendance.teamSheet(old + ("next_offset" to 500.5)))
    }

    @Test
    fun t10_sending_namesTheEntryWithItsOwnRequestIdAndSaysWhereItWent() {
        assertEquals(mapOf<String, String?>("name" to "FAE-2", "request_id" to "req-0000000000000002"), Attendance.submitArgs("FAE-2", "req-0000000000000002"))
        assertEquals("the engineer's check, where the site has it", Tone.WAITING to "with the engineer, who checks it first", Attendance.sent("Pending Verification"))
        assertEquals(Tone.WAITING to "waiting for approval", Attendance.sent("Submitted"))
        assertEquals(Tone.WAITING to "waiting for approval", Attendance.sent("Verified"))
        assertEquals(Tone.GOOD to "approved", Attendance.sent("Approved"))
        assertEquals(Tone.CARE, Attendance.sent(null).first)
    }

    @Test
    fun t12_aCorrection_carriesTheEntryAndTheRevisionLastSeen() {
        val returned = worker("W1", "Returned", "FAE-9", edit = true)
        val sent = Attendance.markFields("SITE-A", "SHIFT-DAY", returned, MarkForm(present = true), inside, null, "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals(listOf<Any?>("FAE-9", 2), listOf(sent["name"], sent["revision"]))
        assertFalse("the entry keeps its photo", "photo" in sent)
        // Always by face (P155; MD, 1 Dec): a correction is marked by face again.
        assertEquals("a correction needs the face photo again", "Take the worker's photo.", Attendance.markProblem(MarkForm(present = true), returned, teamSite, inside, false))
    }

    @Test
    fun t15_aWorkerIsNotMarkedWithoutAPlaceAndAMadeUpOneGoesWithItsMark() {
        assertEquals("The place is still being read.", Attendance.markProblem(MarkForm(present = true), worker("W1"), teamSite, null, true))
        assertEquals(
            "No location: the phone's location is switched off. A worker cannot be marked without a place: read it again.",
            Attendance.markProblem(MarkForm(present = true), worker("W1"), teamSite, PlaceRead.Missing(NoPlace.LOCATION_OFF), true),
        )
        val sent = Attendance.markFields("SITE-A", "SHIFT-DAY", worker("W1"), MarkForm(present = true), inside.copy(mock = true), "data:x", "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals(true, sent["mock_location"])
        assertFalse("no_location" in sent)
    }

    @Test
    fun t18_aSiteWithoutAShiftNow_hasNoShiftLine() {
        assertNull(Attendance.shiftLine(teamSite.shifts, null))
        val sites = Attendance.teamSites(mapOf("sites" to listOf(mapOf(
            "name" to "SITE-A", "label" to "Site A", "supervisor" to true, "approver" to false, "verifier" to 0, "shift_now" to null, "face_on" to true,
            "shifts" to emptyList<Any>(), "assets" to listOf(mapOf("name" to "AST-1", "label" to "Excavator 1")),
        ))))!!.single()
        assertEquals(TeamSite("SITE-A", "Site A", supervisor = true, approver = false, verifier = false, shifts = emptyList(), shiftNow = null, assets = listOf(SiteAsset("AST-1", "Excavator 1"))), sites)
        assertNull(Attendance.teamSites(mapOf("sites" to listOf(mapOf("name" to "SITE-A", "shifts" to emptyList<Any>())))))
    }

    @Test
    fun t20_t21_anEntrysPageAndMyRecords_areReadAsTheServerSendsThem() {
        val page = Attendance.entryPage(mapOf(
            "name" to "FAE-9", "employee_name" to "Worker A", "site" to "SITE-A", "shift" to "SHIFT-DAY", "attendance_date" to "2026-11-30", "attendance_status" to "Present",
            "state" to "Rejected", "work_mode" to "Standby", "review_remarks" to "Was not on site", "photo" to "/private/files/field-FAE-9-1.jpg", "captured_at" to "2026-11-30 08:57:03", "revision" to 4,
        ))!!
        assertEquals(EntryState.REJECTED, EntryState.of(page.state))
        assertTrue(page.hasPhoto)
        assertEquals(at, page.capturedAt)
        assertNull(Attendance.entryPage(mapOf("name" to "FAE-9")))
        val row = mapOf("name" to "FAE-9", "employee" to "W1", "employee_name" to "Worker A", "site" to "SITE-A", "shift" to "SHIFT-DAY", "attendance_date" to "2026-11-30", "state" to "Returned", "review_remarks" to "Photo unclear")
        assertEquals(listOf(SentRecord("FAE-9", "W1", "Worker A", "SITE-A", "SHIFT-DAY", today, "Returned", "Photo unclear")), Attendance.records(listOf(row)))
        assertNull(Attendance.records(listOf(row - "employee_name")))
    }

    @Test
    fun t22_theNextWorker_isTheNextOneStillToMark() {
        val sheet = TeamSheet(listOf(worker("W1"), worker("W2", "Draft", "FAE-2", edit = true), worker("W3"), worker("ME"), worker("W5", capture = false)), 5, false, today, 5)
        assertEquals("W3", Attendance.nextToMark(sheet, "W1", "ME")?.employee)
        assertEquals("from the top again", "W1", Attendance.nextToMark(sheet, "W3", "ME")?.employee)
        assertNull(Attendance.nextToMark(sheet.copy(workers = sheet.workers.drop(2)), "W3", "ME"))
    }

    @Test
    fun t23_findingAWorker_byPartOfTheNameOrTheEmployeeId() {
        val team = listOf(worker("EMP-11"), worker("EMP-12"), worker("EMP-20"))
        assertEquals(team, Attendance.find(team, "  "))
        assertEquals(listOf("EMP-11", "EMP-12"), Attendance.find(team, "emp-1").map { it.employee })
        assertEquals(listOf("EMP-20"), Attendance.find(team, "worker emp-20").map { it.employee })
        assertEquals(emptyList<TeamWorker>(), Attendance.find(team, "nobody"))
    }

    @Test
    fun x1_thePayload_isOneJsonObjectWithNothingLeftToChance() {
        val json = Attendance.json(linkedMapOf("site" to "Site \"A\"\n\\", "accuracy_m" to 12.5, "latitude" to 0.00001, "revision" to 3, "no_location" to true, "asset" to null, "tab" to "a\tb"))
        assertEquals("""{"site":"Site \"A\"\n\\","accuracy_m":12.5,"latitude":0.000010,"revision":3,"no_location":true,"asset":null,"tab":"a\u0009b"}""", json)
        assertEquals(setOf("payload"), Attendance.payload(mapOf("site" to "SITE-A")).keys)
        assertNotNull(Attendance.time("2026-11-30 08:57:03"))
        assertNull(Attendance.time("30 Nov"))
        assertNull(Attendance.time(null))
    }

    // ---- P155 (1 December): always by face; T24-T27.

    @Test
    fun t24_aWorkerNotRegisteredOrWaitingForThePm_isNeverMarked() {
        // The row says why; it still opens, for Absent only (MD, 1 Dec: Absent stays as before).
        assertEquals(WorkerAction.MARK to FacePicks.NOT_REGISTERED_WORDS, Attendance.markAction(worker("W1"), "ME", WorkerFace.NOT_REGISTERED, stopped = false))
        assertEquals("Face not registered yet: cannot be marked present. HR registers it.", Attendance.presentBlocked(WorkerFace.NOT_REGISTERED))
        assertEquals("Not approved yet: waiting for the project manager.", Attendance.presentBlocked(WorkerFace.WAITING_FOR_PM))
        assertNull(Attendance.presentBlocked(WorkerFace.REGISTERED))
        assertEquals(WorkerAction.MARK to null, Attendance.markAction(worker("W1"), "ME", WorkerFace.REGISTERED, stopped = false))
        // The server's refusal (a stand-in code until P155's are posted) leads to a refresh, never to marking by hand.
        assertEquals(After.REFRESH, Attendance.refusal("face_not_registered", "x").after)
    }

    @Test
    fun t25_withoutTheFaceCheckOnThisPhone_nobodyIsMarked() {
        assertEquals("Face marking needs the face files on this phone. Open More, then This phone, to download them.", Attendance.presentBlocked(null))
        assertEquals(WorkerAction.MARK to "Face marking needs the face files on this phone. Open More, then This phone, to download them.", Attendance.markAction(worker("W1"), "ME", null, stopped = false))
        // What may not be marked anyway keeps its own reason.
        assertEquals(null to "This is you. Use your own check-in.", Attendance.markAction(worker("ME"), "ME", WorkerFace.REGISTERED, stopped = false))
    }

    @Test
    fun t26_pastTheSyncLimit_nobodyIsMarkedByFaceOrByHand() {
        val day = 86_400_000L
        val now = 100 * day
        val limit = AppSettings.DAYS_WITHOUT_SYNC_STOP.default
        assertEquals(2, limit)
        fun stopped(synced: Long?) = !FacePicks.synced(synced, now, limit)
        assertFalse(stopped(now - 2 * day + 1))
        assertTrue(stopped(now - 2 * day))
        assertTrue("never synced", stopped(null))
        assertTrue("a sync time after now", stopped(now + 1))
        assertEquals(null to "Nobody can be marked until this phone is online again.", Attendance.markAction(worker("W1"), "ME", WorkerFace.REGISTERED, stopped = true))
        // A draft is only opened then, never changed.
        assertEquals(WorkerAction.OPEN to "Nobody can be marked until this phone is online again.", Attendance.markAction(worker("W1", "Draft", "FAE-9", edit = true), "ME", WorkerFace.REGISTERED, stopped = true))
        assertTrue(FacePicks.stopWords(limit).endsWith("Go where there is signal and open the app."))
    }

    @Test
    fun t27_theHourlyLimit_onlyWaits() {
        val limit = Attendance.refusal("limit_reached", "x")
        assertEquals(After.BACK, limit.after)
        assertTrue(limit.sentence, limit.sentence.startsWith("The face checks of this hour are used up. Wait"))
        assertFalse(limit.sentence, "by hand" in limit.sentence.substringBefore("A limit never"))
    }

    @Test
    fun t28_theServersP155Refusals_eachSayWhatToDo() {
        assertEquals("The company system has not recognised this worker in this capture. Take the face check again.", Attendance.refusal("match_not_confirmed", "x").sentence)
        assertTrue(Attendance.refusal("mark_by_hand_not_open", "x").sentence.startsWith("Marking by hand is not open yet"))
        assertEquals(After.REFRESH, Attendance.refusal("phone_sync_too_old", "x").after)
        assertEquals(After.BACK, Attendance.refusal("face_needed", "x").after)
        // worker_has_no_site belongs to the registration's decision (FaceRegistration), not team marking.
        assertEquals("x", Attendance.refusal("worker_has_no_site", "x").sentence)
        // Gone from the server (p155/roles-and-switch): an unknown code shows the server's own words.
        assertEquals("x", Attendance.refusal("face_switch_owner_only", "x").sentence)
    }

    @Test
    fun t29_everySiteIsFaceOnly() {
        // No switch turns face off for team marking (MD, 1 Dec; #218 c27242c1): `face_on` false reads as any other site.
        val boot = { on: Boolean -> Attendance.teamSites(mapOf("sites" to listOf(mapOf("name" to "S", "shifts" to emptyList<Any>(), "assets" to emptyList<Any>(), "face_on" to on)))) }
        assertEquals(boot(true), boot(false))
        val off = teamSite.copy(photoForPresent = false)
        assertEquals("Take the worker's photo.", Attendance.markProblem(MarkForm(present = true), worker("W1"), off, inside, false))
        assertEquals(WorkerAction.MARK to "Face marking needs the face files on this phone. Open More, then This phone, to download them.", Attendance.markAction(worker("W1"), "ME", null, stopped = false))
        assertEquals(null to "Nobody can be marked until this phone is online again.", Attendance.markAction(worker("W1"), "ME", WorkerFace.REGISTERED, stopped = true))
    }

    @Test
    fun o22_theOwnFaceCheck_isTheSitesOwnFaceRequired() {
        val sites = Attendance.checkInSites(mapOf("check_in_sites" to listOf(
            mapOf("name" to "S1", "label" to "S1", "shifts" to emptyList<Any>(), "own_face_required" to true),
            mapOf("name" to "S2", "label" to "S2", "shifts" to emptyList<Any>()),
        )))
        assertEquals(listOf(true, false), sites?.map { it.ownFaceRequired })
    }

    @Test
    fun facesUnderMore_onlyTheSitesThePersonSupervisesOrChecks_unlessHrOrTheAdmin() {
        val a = teamSite.copy(name = "A", supervisor = true)
        val b = teamSite.copy(name = "B", supervisor = false, approver = true)
        val c = teamSite.copy(name = "C", supervisor = false, verifier = true)
        fun sheet(vararg ids: String) = TeamSheet(ids.map { worker(it) }, ids.size, false, null, 0)
        val facts = TeamFacts("ME", listOf(a, b, c), mapOf("A" to sheet("W1", "ME"), "B" to sheet("W2"), "C" to sheet("W3")), emptyList(), online = true)
        assertEquals(listOf("W1", "W3"), Attendance.facePeople(facts, everywhere = false).map { it.employee })
        assertEquals(listOf("W1", "W2", "W3"), Attendance.facePeople(facts, everywhere = true).map { it.employee })
    }

    @Test
    fun t30_aProjectManagerAnywhere_readsTheServersOwnSentence() {
        // G1 (#218 c27242c1): 403 `not_allowed` with the server's sentence; My team is not offered (AccessTest R12).
        val pm = "A project manager approves and does not mark attendance or register faces, at any site."
        assertEquals(pm, Attendance.refusal("not_allowed", pm).sentence)
        // The admin who is also a PM sees My team, and marks nobody there.
        assertEquals(null to Attendance.PM_WORDS, Attendance.markAction(worker("W1"), "ME", WorkerFace.REGISTERED, stopped = false, marks = false))
        assertEquals(WorkerAction.OPEN to Attendance.PM_WORDS, Attendance.markAction(worker("W1", "Draft", "FAE-9", edit = true), "ME", WorkerFace.REGISTERED, stopped = false, marks = false))
        assertEquals(WorkerAction.MARK to null, Attendance.markAction(worker("W1"), "ME", WorkerFace.REGISTERED, stopped = false))
        assertEquals(Attendance.NO_FACE_PART, Attendance.refusal("face_part_not_granted", "x").sentence)
    }

    @Test
    fun t32_noFaceEngine_isSaidPlainly() {
        assertEquals(Attendance.ENGINE_OFF, Attendance.refusal("engine_off", "x").sentence)
        assertEquals("The company system could not read the face in this photo. Take it again.", Attendance.refusal("engine_failed", "x").sentence)
        // Through the team capture: nothing counted, take it again.
        val step = TeamCapture.capture(Capture(), "att-1", "W1", Identified.Refused("engine_off", "x"), 5) { error("not reached") }
        assertEquals(Attendance.ENGINE_OFF, step.decision.words)
        assertEquals(0, step.session.failedAttempts.size)
    }

    @Test
    fun o43_theAutomaticCheckOutIsSaidOnTheDay() {
        val row = mapOf("name" to "FAE-1", "site" to "SITE-A", "attendance_date" to "2026-12-10", "state" to "Submitted", "check_in_time" to "2026-12-10 08:00:00")
        val open = Attendance.ownDays(listOf(row + ("auto_checkout_at" to "2026-12-10 20:00:00")))!!.single()
        assertEquals(LocalDateTime.of(2026, 12, 10, 20, 0), open.autoCheckOutAt)
        assertEquals("Checks out by itself at ${Attendance.clock(open.autoCheckOutAt!!)}.", Attendance.autoCheckOut(open))
        val closed = Attendance.ownDays(listOf(row + mapOf("auto_checkout_at" to "2026-12-10 20:00:00.000000", "check_out_time" to "2026-12-10 20:00:00")))!!.single()
        assertEquals("Checked out by itself at ${Attendance.clock(closed.autoCheckOutAt!!)}.", Attendance.autoCheckOut(closed))
        // The person checked out themselves: nothing new. An older server without the field, or a damaged one: nothing.
        assertNull(Attendance.autoCheckOut(closed.copy(checkOutTime = LocalDateTime.of(2026, 12, 10, 18, 5))))
        for (none in listOf(row, row + ("auto_checkout_at" to null), row + ("auto_checkout_at" to "soon"))) assertNull(Attendance.autoCheckOut(Attendance.ownDays(listOf(none))!!.single()))
        // A cancelled, rejected or older returned day is over: no "checks out" and no "checked out by itself".
        for (over in listOf("Cancelled", "Rejected", "Returned")) for (day in listOf(open, closed)) assertNull(over, Attendance.autoCheckOut(day.copy(state = over)))
        // Due on another day (a night shift): the date is said too.
        val night = Attendance.ownDays(listOf(row + ("auto_checkout_at" to "2026-12-11 08:00:00")))!!.single()
        assertEquals("Checks out by itself at ${Format.dayTime(night.autoCheckOutAt!!)}.", Attendance.autoCheckOut(night))
    }

    @Test
    fun o23_aPmsCheckOutAwayFromTheSite_waitsForHr() {
        val base = mapOf("name" to "FAE-1", "check_out_time" to "2026-12-01 18:05:00", "checkout_method" to "Self check-out, outside the fence")
        assertEquals("Checked out at 18:05. Waiting for HR to confirm (you were outside the site).",
            Attendance.checkedOut(base + mapOf("outside_fence" to "true", "hr_confirmation_required" to "true")))
        assertEquals("Checked out at 18:05. No location was recorded. Waiting for HR to confirm.",
            Attendance.checkedOut(base + mapOf("checkout_method" to "Self check-out, no location", "outside_fence" to "false", "hr_confirmation_required" to "true")))
        assertEquals("Checked out at 18:05.", Attendance.checkedOut(base + mapOf("checkout_method" to "Self check-out", "outside_fence" to "false", "hr_confirmation_required" to "false")))
    }

    @Test
    fun g4_l3_anEntryMarkedBySomeoneWhoLeft_saysWho() {
        val page = Attendance.entryPage(mapOf(
            "name" to "FAE-1", "employee_name" to "Worker A", "site" to "SITE-A", "attendance_date" to "2026-12-01", "state" to "Approved",
            "captured_by" to "supervisor.a@example.com", "captured_by_removed" to "1", "checkout_outside_fence" to "true", "outside_fence" to 1,
        ))!!
        assertEquals(true, page.capturedByRemoved)
        // Never the user ID (a mail address): the site's name for the supervisor, else "a former supervisor".
        assertTrue("Marked by someone who no longer marks here." in Approvals.cautions(page))
        val sites = Attendance.teamSites(mapOf("sites" to listOf(mapOf("name" to "SITE-A", "shifts" to emptyList<Any>(), "assets" to emptyList<Any>(),
            "supervisors" to listOf(mapOf("user" to "supervisor.a@example.com", "label" to "Supervisor A"))))))!!
        assertEquals(mapOf("supervisor.a@example.com" to "Supervisor A"), sites.single().supervisors)
        assertTrue("Marked by Supervisor A, who no longer marks at this site." in Approvals.cautions(page, sites))
        assertTrue(Approvals.cautions(page, sites).none { "@" in it })
        assertTrue("Checked in outside the site." in Approvals.cautions(page))
        assertTrue("Checked out outside the site." in Approvals.cautions(page))
        val plain = Attendance.entryPage(mapOf("name" to "FAE-2", "employee_name" to "Worker B", "site" to "SITE-A", "attendance_date" to "2026-12-01", "state" to "Approved", "captured_by" to "s@example.com"))!!
        assertTrue(Approvals.cautions(plain).isEmpty())
    }

    @Test
    fun t31_aHandMarkCountsOnce_whenSaved_neverForACorrection() {
        fun sent(face: FaceMark?, entry: String? = null) = Attendance.payload(Attendance.markFields("SITE-A", "SHIFT-DAY",
            worker("W1", if (entry != null) "Draft" else Attendance.NOT_RECORDED, entry, edit = entry != null), MarkForm(present = true), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0, face))
        assertEquals("W1", Attendance.handMarkedEmployee(sent(FaceMark(FaceMark.BY_HAND, sessionAttempts = listOf("a1")))))
        assertEquals("W1", Attendance.handMarkedEmployee(sent(FaceMark(FaceMark.PICKED, sessionAttempts = listOf("a1")))))
        assertNull("by face", Attendance.handMarkedEmployee(sent(FaceMark(FaceMark.MATCHED, attemptId = "a1"))))
        assertNull("a correction is never counted again", Attendance.handMarkedEmployee(sent(FaceMark(FaceMark.BY_HAND, sessionAttempts = listOf("a1")), entry = "FAE-9")))
        assertNull("an absence", Attendance.handMarkedEmployee(Attendance.payload(Attendance.markFields("SITE-A", "SHIFT-DAY", worker("W1"), MarkForm(present = false, remarks = "Sick"), inside, null, "req-0000000000000001", "cap-0000000000000001", 0, FaceMark(FaceMark.BY_HAND)))))
    }

    @Test
    fun theFacesListNeverHoldsTheSignedInPerson() {
        val list = Attendance.facePeople(listOf(worker("W1"), worker("ME"), worker("W1"), worker("W2")), "ME")
        assertEquals(listOf("W1", "W2"), list.map { it.employee })
    }

    /** P159 (#218 39177a27): teams by department, as the server sends them; the new refusal codes in plain words. */
    @Test
    fun p159_teamsByDepartment_anotherTeamsWorkerIsMarkedAndFlagged_theNewCodesArePlain() {
        val sheet = Attendance.teamSheet(mapOf(
            "workers" to listOf(
                mapOf("employee" to "W1", "employee_name" to "Worker One", "state" to "Not recorded", "can_capture" to true, "department" to "Civil", "other_team" to true, "team_request_pending" to false),
                mapOf("employee" to "W2", "employee_name" to "Worker Two", "state" to "Not recorded", "can_capture" to true, "department" to "Civil", "other_team" to false, "team_request_pending" to true),
            ),
            "total" to 2, "missing" to 2,
        ))!!
        assertEquals(listOf("Civil", "Civil"), sheet.workers.map { it.department })
        assertEquals(listOf(true, false), sheet.workers.map { it.otherTeam })
        assertEquals(listOf(false, true), sheet.workers.map { it.teamRequestPending })
        assertEquals(WorkerAction.MARK to Attendance.OTHER_TEAM_ROW, Attendance.workerAction(sheet.workers[0], "ME"))
        assertEquals(WorkerAction.MARK to null, Attendance.workerAction(sheet.workers[1], "ME"))
        val sites = Attendance.teamSites(mapOf("sites" to listOf(mapOf(
            "name" to "S1", "label" to "Site A", "supervisor" to true, "hr_exec" to true, "may_register" to true, "departments" to listOf("Civil"), "shifts" to emptyList<Any>(), "assets" to emptyList<Any>(),
        ))))!!
        assertEquals(true, sites.single().mayRegister)
        assertEquals(listOf("Civil"), sites.single().departments)
        for (code in listOf("no_team", "other_department", "not_your_team", "already_marked", "no_department", "same_team", "supervisor_needed", "request_pending", "other_site", "site_disabled", "already_assigned", "own_request", "approver_unknown")) {
            assertTrue(code, code in Attendance.CODES)
            assertNotEquals(code, "server words", Attendance.refusal(code, "server words").sentence)
        }
        assertEquals("Another supervisor already marked this worker for this shift.", Attendance.refusal("already_marked", "x").sentence)
        // The entry says so too (L4), for the project manager's Inbox and the marker's records.
        val page = Attendance.entryPage(mapOf("name" to "FAE-1", "employee_name" to "Worker One", "site" to "S1", "attendance_date" to "2026-12-01", "state" to "Submitted",
            "other_team_mark" to 1, "responsible_supervisor" to "sup@example.com"))!!
        assertEquals(true, page.otherTeamMark)
        assertEquals("sup@example.com", page.responsibleSupervisor)
        assertTrue(Attendance.OTHER_TEAM in Approvals.cautions(page))
    }

    /** O24, O39 (b101): "Turn on location" only when something is to be switched on; location on without a fix: nothing more. */
    @Test
    fun o24_turnOnLocationOnlyWhenItIsOffNotWhenThereIsNoFixYet() {
        assertNull(Attendance.locationNeeded(NoPlace.NO_FIX, Doing.CHECK_IN))
        assertNull(Attendance.locationNeeded(NoPlace.NO_FIX, Doing.CHECK_OUT))
        assertEquals("Turn on location to check in.", Attendance.locationNeeded(NoPlace.LOCATION_OFF, Doing.CHECK_IN))
        assertEquals("Turn on location to check out.", Attendance.locationNeeded(NoPlace.LOCATION_OFF, Doing.CHECK_OUT))
        assertEquals("Turn on location to check in.", Attendance.locationNeeded(NoPlace.PERMISSION_REFUSED, Doing.CHECK_IN))
        assertEquals("Turn on location to check in.", Attendance.locationNeeded(NoPlace.CHOSEN, Doing.CHECK_IN))
    }

    /** O24 (ead47fb): a site that is not a Poor GPS site says plainly to turn the location on, in and out. */
    @Test
    fun o24_withoutAPoorGpsSiteTheLocationMustBeOn() {
        assertEquals(AttendanceRefusal("Turn on location to check in.", After.PHONE_SETTINGS), Attendance.refusal("location_needed", "x"))
        assertEquals(AttendanceRefusal("Turn on location to check out.", After.PHONE_SETTINGS), Attendance.refusal("location_needed", "x", doing = Doing.CHECK_OUT))
        assertEquals(AttendanceRefusal("Turn on location to mark.", After.PHONE_SETTINGS), Attendance.refusal("location_needed", "x", doing = Doing.MARK))
        // O27: sent without a location at a site the phone took for a Poor GPS site, and refused: never offered again.
        assertEquals(AttendanceRefusal("Turn on location to check in.", After.PHONE_SETTINGS), Attendance.refusal("location_needed", "x", noLocation = true, sentWithout = true))
        assertFalse(site.noLocationAllowed)
        // `bootstrap` at ead47fb: both flags read as the server sends them; an older answer without them: not allowed.
        val boot = mapOf(
            "check_in_sites" to listOf(
                mapOf("name" to "SITE-P", "label" to "Poor GPS", "shifts" to emptyList<Any>(), "self_photo_required" to false, "own_face_required" to false,
                    "no_location_allowed" to true, "no_location_face_required" to true),
                mapOf("name" to "SITE-N", "label" to "Normal", "shifts" to emptyList<Any>(), "self_photo_required" to false),
            ),
        )
        val (poor, normal) = Attendance.checkInSites(boot)!!
        assertTrue(poor.noLocationAllowed && poor.noLocationFaceRequired)
        assertFalse(normal.noLocationAllowed || normal.noLocationFaceRequired)
    }

    /** O25 (ead47fb): at a Poor GPS site a check-in without a location always takes the selfie with the live face check. */
    @Test
    fun o25_aPoorGpsCheckInWithoutALocationTakesTheFaceCheck() {
        val poor = site.copy(selfPhotoRequired = false, ownFaceRequired = false, noLocationAllowed = true, noLocationFaceRequired = true)
        assertTrue(Attendance.needsSelfie(poor, noLocation = true, asked = false))
        assertTrue(Attendance.ownFaceCheck(poor, noLocation = true))
        assertFalse("with a location the site's own settings decide", Attendance.needsSelfie(poor, noLocation = false, asked = false))
        assertFalse(Attendance.ownFaceCheck(poor, noLocation = false))
        assertTrue("the server asked (`photo_needed`)", Attendance.needsSelfie(poor, noLocation = false, asked = true))
        assertFalse("a normal site offers no check-in without a location at all", Attendance.ownFaceCheck(site.copy(ownFaceRequired = false), noLocation = true))
        // Either flag is enough: allowed without the face flag still takes the face check (second review of 04187cb).
        val allowedOnly = poor.copy(noLocationFaceRequired = false)
        assertTrue(Attendance.needsSelfie(allowedOnly, noLocation = true, asked = false))
        assertTrue(Attendance.ownFaceCheck(allowedOnly, noLocation = true))
    }

    /** O26 (4.6, ead47fb): only a check-out that itself waits for HR says so. */
    @Test
    fun o26_aCheckOutSaysItWaitsForHrOnlyWhenItDoes() {
        assertEquals("Checked out at 18:00.", Attendance.checkedOut(mapOf("check_out_time" to "2026-12-02 18:00:00", "hr_confirmation_required" to "false")))
        assertEquals("Checked out at 18:00. Waiting for HR to confirm (you were outside the site).",
            Attendance.checkedOut(mapOf("check_out_time" to "2026-12-02 18:00:00", "hr_confirmation_required" to "true", "outside_fence" to "true")))
    }

    /** Review of 9086411: re-registration from My team fails closed: only the row's own supervisor, by the user ID. */
    @Test
    fun mayAskReregistration_failsClosed() {
        val row = TeamWorker("W1", "Worker One", supervisor = "Sup@Example.com")
        assertTrue("the case of a user ID does not matter", Attendance.mayAskReregistration(row, "sup@example.com", supervises))
        assertFalse("nobody known", Attendance.mayAskReregistration(row, null, supervises))
        assertFalse("a blank user", Attendance.mayAskReregistration(row, " ", supervises))
        assertFalse("a row that names no supervisor", Attendance.mayAskReregistration(row.copy(supervisor = null), "sup@example.com", supervises))
        assertFalse("another supervisor's worker", Attendance.mayAskReregistration(row, "other@example.com", supervises))
        assertFalse("another team's worker of no department of mine", Attendance.mayAskReregistration(row.copy(otherTeam = true), "sup@example.com", supervises))
    }

    private val supervises = TeamSite("SITE-A", "Site A", true, false, false, emptyList(), null, emptyList(), departments = listOf("Civil"))

    /** 5.9 (ead47fb): who may ask, as the team row and the site tell it; still fail-closed. */
    @Test
    fun mayAskReregistration_5_9_whoTheServerTakes() {
        val row = TeamWorker("W1", "Worker One", supervisor = "sup@example.com", department = "Civil")
        assertTrue("the own supervisor, or the engineer who leads the team", Attendance.mayAskReregistration(row, "sup@example.com", supervises))
        val engineer = supervises.copy(supervisor = false, verifier = true)
        // S3 (3da0443): the engineer case is the server's `may_ask_reregistration`; without it the row cannot tell: no.
        assertFalse("without the server's flag", Attendance.mayAskReregistration(row, "eng@example.com", engineer))
        assertTrue("the server's flag", Attendance.mayAskReregistration(row.copy(mayAskReregistration = true), "eng@example.com", engineer))
        assertFalse("the server's no wins over the row", Attendance.mayAskReregistration(row.copy(mayAskReregistration = false), "sup@example.com", supervises))
        assertTrue("their own team's worker, also for whom team lists everyone", Attendance.mayAskReregistration(row, "sup@example.com", supervises.copy(mayRequestTeam = true)))
        assertTrue("another team of the worker's department, flagged by the server", Attendance.mayAskReregistration(row.copy(otherTeam = true, supervisor = "other@example.com"), "sup@example.com", supervises))
        assertFalse("another team of another department", Attendance.mayAskReregistration(row.copy(otherTeam = true, department = "Electrical", supervisor = "other@example.com"), "sup@example.com", supervises))
        assertFalse("a plain supervisor and someone else's worker", Attendance.mayAskReregistration(row.copy(supervisor = "other@example.com"), "sup@example.com", supervises))
        assertFalse("a project manager (G1)", Attendance.mayAskReregistration(row, "sup@example.com", supervises.copy(approver = true)))
        assertFalse("no site known", Attendance.mayAskReregistration(row, "sup@example.com", null))
        assertFalse("an engineer, a row without a supervisor", Attendance.mayAskReregistration(row.copy(supervisor = null), "eng@example.com", engineer))
    }

    /** Walk R13: the team in natural order (a run of digits is one number), whatever order the server sent. */
    @Test
    fun t23_theTeamIsInNaturalOrder() {
        assertTrue(Attendance.natural("fake-staff2", "fake-staff10") < 0)
        assertTrue(Attendance.natural("fake-staff10", "fake-staff9") > 0)
        assertTrue("letters without case", Attendance.natural("anil", "Asha") < 0)
        assertTrue("leading zeros count as the number", Attendance.natural("w007", "w8") < 0)
        assertEquals(0, Attendance.natural("Worker 1", "Worker 1"))
        assertTrue("a shorter name with the same start first", Attendance.natural("Ravi", "Ravi Kumar") < 0)
        fun row(name: String) = mapOf("employee" to name.uppercase(), "employee_name" to name, "state" to Attendance.NOT_RECORDED)
        val sheet = Attendance.teamSheet(mapOf("workers" to listOf("fake-staff1", "fake-staff10", "fake-staff2", "fake-staff3").map(::row), "total" to 4, "missing" to 4))!!
        assertEquals(listOf("fake-staff1", "fake-staff2", "fake-staff3", "fake-staff10"), sheet.workers.map { it.employeeName })
    }

    /** Walk R9 (T21): My sent records holds the team's entries only, the newest day first. */
    @Test
    fun t21_mySentRecordsAreTheTeamsNewestDayFirst() {
        fun record(name: String, employee: String, date: LocalDate, state: String = "Submitted") = SentRecord(name, employee, "Name $employee", "SITE-A", "SHIFT-DAY", date, state)
        val mine = record("FAE-1", "ME", today.minusDays(1), "Approved")
        val records = listOf(record("FAE-2", "W1", today.minusDays(5), "Approved"), mine, record("FAE-3", "W3", today.minusDays(2), "Rejected"), record("FAE-4", "W2", today.minusDays(2)), record("FAE-5", "W4", today))
        assertEquals(listOf("FAE-5", "FAE-3", "FAE-4", "FAE-2"), Attendance.sentRecords(records, "ME")!!.map { it.name })
        assertEquals("nobody known: nothing is left out", 5, Attendance.sentRecords(records, null)!!.size)
        assertNull("unreadable stays unreadable", Attendance.sentRecords(null, "ME"))
    }

    /** Walk R7: no fix in time, with the location allowed and on, is "try again", with no blame on the settings. */
    @Test
    fun o3_noFixInTimeSaysTryAgainInPlainWords() {
        assertEquals("No location yet. Go outside or near a window, then try again.", NoPlace.NO_FIX.line)
    }

    /** Walk R10: one word per state; My attendance and My sent records say the same. */
    @Test
    fun o15_oneWordPerStateAcrossTheApp() {
        for (state in listOf("Submitted", "Verified", "Approved")) assertEquals(EntryState.of(state).word, Attendance.ownWord(state, unapprovedWaiting = true).second)
        assertEquals("Waiting for approval", EntryState.SUBMITTED.word)
        assertEquals("Approved", EntryState.APPROVED.word)
    }

    /** S3: `team` rows' `may_ask_reregistration` as the server sends it; a row without it: null (the app's fallback). */
    @Test
    fun s3_teamRowsCarryTheServersReregistrationFlag() {
        fun row(extra: Map<String, Any?>) = mapOf("employee" to "W1", "employee_name" to "Worker One", "state" to "Not recorded", "can_capture" to true) + extra
        val sheet = Attendance.teamSheet(mapOf(
            "workers" to listOf(row(mapOf("may_ask_reregistration" to true)), row(mapOf("employee" to "W2", "may_ask_reregistration" to "false")), row(mapOf("employee" to "W3"))),
            "total" to 3, "truncated" to false, "attendance_date" to "2026-12-02", "missing" to 0,
        ))!!
        assertEquals(listOf(true, false, null), sheet.workers.sortedBy { it.employee }.map { it.mayAskReregistration })
    }

    /** O28 (S1, S2): a place older than `location_max_age_minutes` is read again; `location_old` says the same. */
    @Test
    fun o28_aPlaceTooOldIsReadAgain() {
        val now = java.time.LocalDateTime.of(2026, 12, 2, 9, 0)
        val fix = { minutes: Long -> PlaceRead.Fix(17.0, 78.0, 8.0, now.minusMinutes(minutes)) }
        assertFalse(Attendance.placeTooOld(fix(5), now, 5))
        assertTrue(Attendance.placeTooOld(fix(6), now, 5))
        assertFalse("a longer setting", Attendance.placeTooOld(fix(6), now, 10))
        assertTrue("a place from the future", Attendance.placeTooOld(fix(-2), now, 5))
        assertFalse("no place is not old", Attendance.placeTooOld(PlaceRead.Missing(NoPlace.NO_FIX), now, 5))
        assertEquals(AttendanceRefusal(Attendance.PLACE_TOO_OLD, After.READ_PLACE), Attendance.refusal("location_old", "x"))
        assertEquals("The place is too old. Read the place again.", Attendance.PLACE_TOO_OLD)
        assertTrue(Attendance.refusal("closed_automatically", "x").sentence.contains("checked out automatically"))
    }

    // ---- The signed check-in (P172, P173; O29-O37).

    private val photo = "data:image/jpeg;base64,AAAA"
    private val zeros = "709e80c88487a2411e1ee4dfb9f22a861492d20c4765150c0c794abd70f8147c" // SHA-256 of three zero bytes (Python's hashlib)

    private fun cueReply(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = fields.toMap())

    @Test
    fun o29_theStepIsReadStrictly_andWithoutOneNothingIsSent() {
        assertEquals(CueAnswer(ServerCue("cue-1", Cue.TURN_LEFT, 30), null), Attendance.cueAnswer(cueReply("cue_id" to "cue-1", "cue" to "turn_left", "expires_in_s" to "30")))
        for (damaged in listOf(
            cueReply("cue" to "blink", "expires_in_s" to "30"),
            cueReply("cue_id" to " ", "cue" to "blink", "expires_in_s" to "30"),
            cueReply("cue_id" to "cue-1", "cue" to "nod", "expires_in_s" to "30"),
            cueReply("cue_id" to "cue-1", "cue" to "Blink", "expires_in_s" to "30"),
            cueReply("cue_id" to "cue-1", "cue" to "blink", "expires_in_s" to "30.5"),
            cueReply("cue_id" to "cue-1", "cue" to "blink", "expires_in_s" to "0"),
            cueReply("cue_id" to "cue-1", "cue" to "blink"),
            Reply.NoConnection("timeout"),
        )) {
            assertEquals(damaged.toString(), CueAnswer(null, AttendanceRefusal(Attendance.NO_STEP, After.BACK)), Attendance.cueAnswer(damaged))
        }
        val refused = Attendance.cueAnswer(Reply.Answer(417, "Only from the key phone.", mapOf("code" to "phone_only")))
        assertNull(refused.cue)
        assertEquals(Attendance.refusal("phone_only", "x"), refused.refusal)
        // S3: a refusal without a known code shows the server's sentence only when a person can read it, else the fixed one.
        val sentence = Attendance.cueAnswer(Reply.Answer(403, "<p>Your account is on hold.</p>", emptyMap()))
        assertEquals(AttendanceRefusal("Your account is on hold.", After.BACK), sentence.refusal)
        for (raw in listOf("Traceback (most recent call last): File \"api.py\"", "frappe.exceptions.ValidationError", "{\"exc\": \"x\"}", "", null)) {
            assertEquals(raw.toString(), AttendanceRefusal(Attendance.NO_STEP, After.BACK), Attendance.cueAnswer(Reply.Answer(500, raw, emptyMap())).refusal)
        }
        // Signed out (401, or a redirect to the sign-in page): the app's own sign-in-again sentence, never the server's page.
        for (status in listOf(401, 302, 303)) {
            val out = Attendance.cueAnswer(Reply.Answer(status, "<html>Login</html>", emptyMap()))
            assertNull(out.cue)
            assertEquals(AttendanceRefusal(Why.SIGNED_OUT.sentence, After.BACK), out.refusal)
        }
    }

    /** A frame every 33 ms (30 a second), on the frames' clock. */
    private class Frames(val judge: CueJudge) {
        var ms = 0L
        val box = FaceBox(0.5, 0.6, 0.4, 0.15)
        fun next(faces: Int = 1, blink: Double = 0.0, turn: Double = 0.5, box: FaceBox? = if (faces == 1) this.box else null): Boolean {
            ms += 33
            return judge.frame(faces, blink, turn, ms, box)
        }
        fun straight(frames: Int = CueJudge.START_FRAMES) = repeat(frames) { assertFalse(next()) }
        fun held() = judge.holds(ms)

        /** The straight start, then a blink: passed. */
        fun blinked(): Frames = apply {
            straight()
            next(blink = 0.9)
            assertTrue(next(blink = 0.1))
            assertTrue(held())
        }
    }

    /** The round scan's picture: the lean reaches 1 exactly where the turn passes, from the person's own straight start. */
    @Test
    fun o30_theLeanDrawnIsTheTurnJudged() {
        for ((cue, side) in listOf(Cue.TURN_LEFT to 1.0, Cue.TURN_RIGHT to -1.0)) for (own in listOf(0.45, 0.5, 0.55)) {
            val f = Frames(CueJudge(cue))
            assertEquals("before the start: from the middle", (own - 0.5) / CueJudge.TURN_GOAL, f.judge.lean(own), 1e-9)
            repeat(CueJudge.START_FRAMES) { f.next(turn = own) }
            assertEquals(0.0, f.judge.lean(own), 1e-9)
            assertEquals(side / 2, f.judge.lean(own + side * CueJudge.TURN_GOAL / 2), 1e-9)
            assertFalse(f.next(turn = own + side * (CueJudge.TURN_GOAL - 0.001)))
            assertTrue(f.next(turn = own + side * (CueJudge.TURN_GOAL + 0.001)))
            assertTrue("asking the lean changes nothing", f.held())
        }
    }

    @Test
    fun o30_aStepCountsOnlyWhenSeenAfterAStraightStart() {
        // A blink: eyes closed, then open again.
        Frames(CueJudge(Cue.BLINK)).let { f ->
            f.straight()
            assertFalse("closed is not yet a blink", f.next(blink = 0.9))
            assertTrue(f.next(blink = 0.1))
            assertTrue(f.held())
        }
        // Eyes closed from the start prove nothing: no straight start, so no step.
        Frames(CueJudge(Cue.BLINK)).let { f ->
            repeat(10) { f.next(blink = 0.9) }
            assertFalse(f.next(blink = 0.1))
            assertFalse(f.held())
        }
        // A turn: the person's own left raises `turn` by the goal; the other way never counts.
        Frames(CueJudge(Cue.TURN_LEFT)).let { f ->
            f.straight()
            assertFalse("the other way", f.next(turn = 0.3))
            assertFalse("not far enough", f.next(turn = 0.6))
            assertTrue(f.next(turn = 0.63))
        }
        Frames(CueJudge(Cue.TURN_RIGHT)).let { f ->
            f.straight()
            assertFalse(f.next(turn = 0.63))
            assertTrue(f.next(turn = 0.37))
        }
        // A head already turned at the start proves nothing.
        Frames(CueJudge(Cue.TURN_LEFT)).let { f ->
            repeat(10) { f.next(turn = 0.7) }
            assertFalse(f.held())
        }
        // Before the pass a short loss of the face is allowed (a turn can lose it); too long, or a second face, starts again.
        Frames(CueJudge(Cue.BLINK)).let { f ->
            f.straight()
            repeat(CueJudge.LOST_MAX) { f.next(faces = 0) }
            f.next(blink = 0.9)
            assertTrue("a short loss before the pass", f.next(blink = 0.1))
        }
        Frames(CueJudge(Cue.BLINK)).let { f ->
            f.straight()
            f.next(faces = 2)
            f.next(blink = 0.9)
            assertFalse("a second face starts again from the straight start", f.next(blink = 0.1))
        }
        // An unfinished step: never passed, so the camera gives no photo and nothing is sent.
        Frames(CueJudge(Cue.TURN_RIGHT)).let { f ->
            f.straight()
            repeat(50) { f.next(turn = 0.45) }
            assertFalse(f.held())
        }
    }

    /** S1 (security review): the pass holds only while the same face stays in view without a break. */
    @Test
    fun o30_thePassEndsAtOneFrameWithoutTheFace() {
        val f = Frames(CueJudge(Cue.BLINK)).blinked()
        assertFalse(f.next(faces = 0))
        assertFalse(f.held())
        assertFalse("and does not come back with the face", f.next())
        // A second face after the pass ends it too.
        val g = Frames(CueJudge(Cue.BLINK)).blinked()
        assertFalse(g.next(faces = 2))
        assertFalse(g.held())
    }

    @Test
    fun o30_thePassEndsAfterThreeSecondsWithoutAPhoto() {
        val f = Frames(CueJudge(Cue.BLINK)).blinked()
        val passed = f.ms
        while (f.ms - passed < 3_000 - 33) assertTrue(f.next())
        assertTrue(f.held())
        f.ms = passed + 3_100 - 33
        assertFalse("3.1 s after the pass", f.next())
        assertFalse(f.held())
        // Asked without a new frame, the time alone ends it too.
        val g = Frames(CueJudge(Cue.BLINK)).blinked()
        assertFalse(g.judge.holds(g.ms + 3_100))
    }

    @Test
    fun o30_thePassEndsWhenTheFacesSizeChanges() {
        // A 25 % bigger face than at the straight start, reached in small steps (no single jump): cancelled.
        val f = Frames(CueJudge(Cue.BLINK)).blinked()
        var width = f.box.width
        repeat(5) {
            width *= 1.05
            f.next(box = f.box.copy(width = width))
        }
        assertFalse(f.held())
        // An eye gap 25 % smaller: cancelled.
        val g = Frames(CueJudge(Cue.BLINK)).blinked()
        assertFalse(g.next(box = g.box.copy(eyeGap = g.box.eyeGap * 0.75)))
        // One frame's jump of the box's centre by more than a fifth of the face's width: cancelled.
        val h = Frames(CueJudge(Cue.BLINK)).blinked()
        assertFalse(h.next(box = h.box.copy(centreX = h.box.centreX + 0.25 * h.box.width)))
        // One frame's jump in size of more than 20 %, even back within 20 % of the start: cancelled.
        val k = Frames(CueJudge(Cue.BLINK)).blinked()
        assertTrue(k.next(box = k.box.copy(width = k.box.width * 1.15)))
        assertFalse(k.next(box = k.box.copy(width = k.box.width * 0.9)))
    }

    /** SF3: without a box nothing counts. */
    @Test
    fun o30_withoutTheFacesBoxTheStepNeverArmsAndThePassEnds() {
        // A straight start whose frames carry no box never arms the step.
        val f = Frames(CueJudge(Cue.BLINK))
        repeat(20) { assertFalse(f.next(box = null)) }
        f.next(blink = 0.9, box = null)
        assertFalse(f.next(blink = 0.1, box = null))
        assertFalse(f.held())
        // After the pass, one frame with one face but no box ends it.
        val g = Frames(CueJudge(Cue.BLINK)).blinked()
        assertFalse(g.next(box = null))
        assertFalse(g.held())
        // A frame that could not be read at all (the camera's call): a break after the pass.
        val h = Frames(CueJudge(Cue.BLINK)).blinked()
        assertFalse(h.judge.frame(0, 0.0, 0.5, h.ms + 33, null))
        assertFalse(h.judge.holds(h.ms + 33))
    }

    /** SF2: the photo belongs to the pass it was taken for, never a later one. */
    @Test
    fun o30_thePhotoNeedsTheSamePass() {
        val f = Frames(CueJudge(Cue.BLINK)).blinked()
        val token = f.judge.passedAt
        assertNotNull(token)
        assertTrue(f.judge.holds(f.ms, token))
        f.next(faces = 0)
        f.blinked()
        assertNotEquals(token, f.judge.passedAt)
        assertTrue("a new pass holds", f.judge.holds(f.ms))
        assertFalse("but not for the old token", f.judge.holds(f.ms, token))
    }

    /** SF1: the photo itself must show exactly one face, the same as the last judged frame. */
    @Test
    fun o30_thePhotoItselfMustShowTheSameFace() {
        val f = Frames(CueJudge(Cue.BLINK)).blinked()
        assertTrue(f.judge.still(f.box.copy(centreX = f.box.centreX + 0.1 * f.box.width, width = f.box.width * 1.1)))
        assertTrue(f.held())
        for (other in listOf(
            null, // no face, two faces, or not measured
            f.box.copy(centreX = f.box.centreX + 0.25 * f.box.width),
            f.box.copy(width = f.box.width * 1.25),
            f.box.copy(eyeGap = f.box.eyeGap * 0.75),
        )) {
            val g = Frames(CueJudge(Cue.BLINK)).blinked()
            assertFalse(other.toString(), g.judge.still(other))
            assertFalse("the pass ends", g.held())
        }
        // Without a pass, no photo is the same face.
        assertFalse(CueJudge(Cue.BLINK).still(f.box))
        // Close to the last frame but, step by step, 25 % bigger than at the straight start: not the same face.
        val k = Frames(CueJudge(Cue.BLINK)).blinked()
        val grown = k.box.copy(width = k.box.width * 1.15)
        assertTrue(k.next(box = grown))
        assertFalse(k.judge.still(grown.copy(width = k.box.width * 1.25)))
        assertFalse(k.held())
    }

    /** SF1 + SF2: the camera hands a photo on only when it showed the same face and that same pass still holds. */
    @Test
    fun o30_thePhotoIsHandedOnOnlyForTheSamePassAndFace() {
        val f = Frames(CueJudge(Cue.BLINK)).blinked()
        val token = f.judge.passedAt
        assertTrue(f.judge.photoFits(true, token, f.ms))
        assertFalse("the photo showed another face", f.judge.photoFits(false, token, f.ms))
        assertFalse("no pass when the shot was asked", f.judge.photoFits(true, null, f.ms))
        assertFalse("the pass ran out", f.judge.photoFits(true, token, f.ms + CueJudge.HOLD_MS + 1))
        f.next(faces = 0)
        f.blinked()
        assertFalse("a later pass", f.judge.photoFits(true, token, f.ms))
        assertTrue(f.judge.photoFits(true, f.judge.passedAt, f.ms))
    }

    @Test
    fun o30_aSteadyFaceStillAllowsThePhoto() {
        val f = Frames(CueJudge(Cue.TURN_LEFT))
        f.straight()
        assertTrue(f.next(turn = 0.63))
        // Back to straight on, small natural moves: the pass holds until the photo.
        repeat(30) { i -> assertTrue(f.next(box = f.box.copy(centreX = f.box.centreX + (i % 3) * 0.005, width = f.box.width * (1 + (i % 2) * 0.03)))) }
        assertTrue(f.held())
    }

    @Test
    fun o31_theSignedBytesAndTheSignatureInput_matchAKnownVector() {
        val fields = Attendance.checkInFields("SITE-A", inside, photo, "req-0000000000000001", clockOffsetS = 120, cue = CueSeen(Cue.BLINK, "cue-1"))
        val signed = Attendance.signed("a@example.com", fields)!!
        // Written with Python's json and base64 (the server's language): the same fields, no padding.
        assertEquals(
            "eyJ1c2VyIjoiYUBleGFtcGxlLmNvbSIsInNpdGUiOiJTSVRFLUEiLCJyZXF1ZXN0X2lkIjoicmVxLTAwMDAwMDAwMDAwMDAwMDEiLCJsYXRpdHVkZSI6MTcuMCwibG9uZ2l0dWRlIjo3OC4wLCJhY2N1cmFjeV9tIjoxMi4wLCJwaG90b19zaGEyNTYiOiI3MDllODBjODg0ODdhMjQxMWUxZWU0ZGZiOWYyMmE4NjE0OTJkMjBjNDc2NTE1MGMwYzc5NGFiZDcwZjgxNDdjIiwiY3VlX2lkIjoiY3VlLTEiLCJjdWUiOiJibGluayIsImN1ZV9yZXN1bHQiOiJwYXNzZWQiLCJncHNfY2FwdHVyZWRfYXQiOiIyMDI2LTExLTMwIDA4OjU5OjAzIn0",
            signed,
        )
        val json = String(java.util.Base64.getUrlDecoder().decode(signed), Charsets.UTF_8)
        assertEquals(
            """{"user":"a@example.com","site":"SITE-A","request_id":"req-0000000000000001","latitude":17.0,"longitude":78.0,"accuracy_m":12.0,""" +
                """"photo_sha256":"$zeros","cue_id":"cue-1","cue":"blink","cue_result":"passed","gps_captured_at":"2026-11-30 08:59:03"}""",
            json,
        )
        // Each signed field is written exactly as in the payload sent.
        val payload = Attendance.payload(fields).getValue("payload")!!
        for (key in listOf("site", "request_id", "latitude", "longitude", "accuracy_m", "cue_id", "cue", "cue_result", "gps_captured_at")) {
            val part = Regex("\"" + key + "\":(\"[^\"]*\"|[^,}]*)")
            assertEquals(key, part.find(payload)!!.value, part.find(json)!!.value)
        }
        assertFalse("not signed: the photo itself; absent, not null or false: the mark and the offline fields", "data:image" in json || "mock_location" in json || "clock_offset_s" in json || "null" in json)
        // CI-2 (the owner, 6 Dec): the prefix, then the decoded JSON bytes (o31_ci2_*), never the ASCII of `signed`.
        assertEquals("unformat-check-in-v1\n$json", String(Attendance.signatureInput(signed)!!, Charsets.UTF_8))
        assertEquals(Attendance.CHECK_IN_PREFIX, "unformat-check-in-v1\n")
        // The payload as sent: the fields, `signed` and the signature in base64url without padding.
        val sent = Attendance.signedFields(fields, signed, byteArrayOf(0x30, 0x45, -1))
        assertEquals(signed, sent["signed"])
        assertEquals("MEX_", sent["signature"])
        assertEquals(photo, sent["photo"])
        // Without a location at a Poor GPS site: `no_location` true is signed too, and no coordinates.
        val without = Attendance.checkInFields("SITE-A", PlaceRead.Missing(NoPlace.CHOSEN), photo, "req-0000000000000001", 0, CueSeen(Cue.BLINK, "cue-1"))
        val noPlace = String(java.util.Base64.getUrlDecoder().decode(Attendance.signed("a@example.com", without)!!), Charsets.UTF_8)
        assertTrue(noPlace.contains("\"no_location\":true"))
        assertFalse(noPlace.contains("latitude"))
        assertFalse("no place, no place time", noPlace.contains("gps_captured_at"))
        // CI-7 (owner, 6 Dec; round 8): a made-up place's mark and the offline clock offset are signed too, as sent.
        val mocked = Attendance.checkInFields("SITE-A", PlaceRead.Fix(17.0, 78.0, 12.0, at, mock = true), photo, "req-0000000000000001", 0, CueSeen(Cue.BLINK, "cue-1"))
        assertTrue(String(java.util.Base64.getUrlDecoder().decode(Attendance.signed("a@example.com", mocked)!!), Charsets.UTF_8).endsWith(""""cue_result":"passed","mock_location":true,"gps_captured_at":"2026-11-30 08:57:03"}"""))
        val offline = Attendance.offlineCheckInFields("SITE-A", inside, photo, "req-0000000000000001", -45, Cue.BLINK, at)
        val offlineJson = String(java.util.Base64.getUrlDecoder().decode(Attendance.signed("a@example.com", offline)!!), Charsets.UTF_8)
        assertTrue(offlineJson, offlineJson.contains(""""offline":true,"device_captured_at":"2026-11-30 08:57:03","""))
        assertTrue(offlineJson, offlineJson.endsWith(""""gps_captured_at":"2026-11-30 08:57:03","clock_offset_s":-45}"""))
        assertEquals("the same as in the payload", "-45", Regex("\"clock_offset_s\":(-?[0-9]+)").find(Attendance.payload(offline).getValue("payload")!!)!!.groupValues[1])
    }

    /**
     * CI-2 (the owner, 6 Dec): the server decodes `signed` and verifies over the prefix and those JSON bytes, for every signed
     * document (the prefix names the kind). A signature over the ASCII of `signed` (the old rule) must never verify.
     */
    @Test
    fun o31_ci2_theKeySignsThePrefixAndTheDecodedJsonBytes_neverTheAsciiOfSigned() {
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        fun sign(bytes: ByteArray) = java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(bytes) }.sign()
        fun verifies(bytes: ByteArray, signature: ByteArray) =
            java.security.Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update(bytes) }.verify(signature)
        val checkIn = Attendance.signed("a@example.com", Attendance.checkInFields("SITE-A", inside, photo, "req-0000000000000001", 0, CueSeen(Cue.BLINK, "cue-1")))!!
        // The boundary document's own JSON, with a letter outside ASCII so its UTF-8 bytes matter.
        val boundary = java.util.Base64.getUrlEncoder().withoutPadding().encodeToString("""{"site":"Café-1"}""".toByteArray(Charsets.UTF_8))
        for ((prefix, signed) in listOf(Attendance.CHECK_IN_PREFIX to checkIn, "unformat-boundary-v1\n" to boundary)) {
            val signature = sign(Attendance.signatureInput(signed, prefix)!!)
            assertTrue(prefix, verifies(prefix.toByteArray(Charsets.UTF_8) + java.util.Base64.getUrlDecoder().decode(signed), signature))
            assertFalse("$prefix: never the ASCII of `signed`", verifies((prefix + signed).toByteArray(Charsets.US_ASCII), signature))
        }
        // Only `signed` as written here: no padding, nothing outside base64url, no stray bits.
        for (bad in listOf("eyJhIjoxfQ==", "eyJhIjoxfQ+", "eyJhIjoxfR", "not base64!")) assertNull(bad, Attendance.signatureInput(bad))
        assertNotNull(Attendance.signatureInput("eyJhIjoxfQ"))
    }

    @Test
    fun o32_thePhotoHashIsOverTheBytesAsSent() {
        assertEquals(zeros, Attendance.photoSha256(photo))
        assertEquals("the same bytes as png", zeros, Attendance.photoSha256("data:image/png;base64,AAAA"))
        assertNotEquals(zeros, Attendance.photoSha256("data:image/jpeg;base64,AAAB"))
        assertNull("no data URL", Attendance.photoSha256("AAAA"))
        assertNull("not base64", Attendance.photoSha256("data:image/jpeg,AAAA"))
        assertNull("damaged base64", Attendance.photoSha256("data:image/jpeg;base64,A*AA"))
        // No photo, or one that cannot be hashed: nothing is signed.
        assertNull(Attendance.signed("a@example.com", Attendance.checkInFields("SITE-A", inside, null, "req-0000000000000001", 0, CueSeen(Cue.BLINK, "cue-1"))))
        assertNull(Attendance.signed("a@example.com", Attendance.checkInFields("SITE-A", inside, "AAAA", "req-0000000000000001", 0, CueSeen(Cue.BLINK, "cue-1"))))
    }

    @Test
    fun o44_anOnlineSignedCheckIn_carriesItsOwnTime_signed_withoutOffline() {
        val phone = LocalDateTime.of(2026, 12, 10, 9, 1, 2)
        val fields = Attendance.checkInFields("SITE-A", inside, photo, "req-0000000000000001", 45, CueSeen(Cue.BLINK, "cue-1")) + Attendance.onlineTimeFields(phone, 45)
        assertFalse("online: never `offline`", "offline" in fields)
        assertEquals("2026-12-10 09:01:02", fields["device_captured_at"])
        assertEquals(45L, fields["clock_offset_s"])
        val json = String(java.util.Base64.getUrlDecoder().decode(Attendance.signed("a@example.com", fields)!!), Charsets.UTF_8)
        assertTrue(json, json.contains("\"device_captured_at\":\"2026-12-10 09:01:02\""))
        assertTrue(json, json.endsWith(",\"clock_offset_s\":45}"))
        assertTrue("the payload sends the same", Attendance.payload(fields).getValue("payload")!!.contains("\"device_captured_at\":\"2026-12-10 09:01:02\""))
    }

    @Test
    fun o33_offline_theAppsOwnStepWithoutCueId() {
        val steps = (0 until 200).map { Cue.random(java.util.Random(it.toLong())) }.toSet()
        assertEquals("every step can come", Cue.entries.toSet(), steps)
        val phone = LocalDateTime.of(2026, 12, 6, 7, 30, 0)
        val fields = Attendance.offlineCheckInFields("SITE-A", inside, photo, "req-0000000000000001", clockOffsetS = 120, cue = Cue.TURN_RIGHT, capturedAt = phone)
        assertFalse("no cue_id offline", "cue_id" in fields)
        assertEquals("turn_right", fields["cue"])
        assertEquals(Attendance.PASSED, fields["cue_result"])
        assertEquals(true, fields["offline"])
        assertEquals("2026-12-06 07:30:00", fields["device_captured_at"])
        assertEquals(120L, fields["clock_offset_s"])
        assertEquals("the place's time on the phone's clock: the server adds the difference", "2026-11-30 08:57:03", fields["gps_captured_at"])
        val json = String(java.util.Base64.getUrlDecoder().decode(Attendance.signed("a@example.com", fields)!!), Charsets.UTF_8)
        assertTrue(json.contains("\"offline\":true,\"device_captured_at\":\"2026-12-06 07:30:00\""))
        assertFalse(json.contains("cue_id"))
        assertTrue("CI-7: signed since round 8", json.endsWith(",\"clock_offset_s\":120}"))
        // Online the step carries the server's cue_id.
        assertEquals(mapOf("cue_id" to "cue-9", "cue" to "turn_left", "cue_result" to "passed"), Attendance.cueFields(CueSeen(Cue.TURN_LEFT, "cue-9")))
        // Offline a step the camera did not see goes as it was: `failed`, for the approver (API.md `self_check_in`).
        assertEquals(Attendance.FAILED, Attendance.offlineCheckInFields("SITE-A", inside, photo, "req-0000000000000001", 0, Cue.BLINK, phone, passed = false)["cue_result"])
        // A check-out without signal (b35): the same times, no photo, no step.
        val out = Attendance.offlineCheckOutFields("FAE-1", inside, "req-0000000000000002", -30, phone)
        assertEquals(
            mapOf("name" to "FAE-1", "request_id" to "req-0000000000000002", "latitude" to 17.0, "longitude" to 78.0, "accuracy_m" to 12.0, "gps_captured_at" to "2026-11-30 08:57:03", "offline" to true, "device_captured_at" to "2026-12-06 07:30:00", "clock_offset_s" to -30L),
            out,
        )
    }

    @Test
    fun o34_everyCueKeyAndFaceRefusalHasItsOwnSentence() {
        val codes = listOf(
            "phone_only", "signature_needed", "signature_invalid", "signature_mismatch", "key_check_unavailable",
            "cue_invalid", "cue_expired", "cue_failed", "cue_needed", "offline_check_in_off", "own_face_not_matched", "not_live", "no_clear_face",
        )
        for (code in codes) {
            assertTrue(code, code in Attendance.CODES)
            val said = Attendance.refusal(code, "the server's words")
            assertNotEquals(code, "the server's words", said.sentence)
            assertEquals(code, After.BACK, said.after)
        }
        assertTrue(Attendance.refusal("cue_expired", "x").sentence.contains("new step"))
        assertTrue(Attendance.refusal("phone_only", "x").sentence.contains("sign-in key"))
    }

    @Test
    fun o36_aCheckOutIsUnchanged_noPhotoNoSignatureNoStep() {
        val out = Attendance.checkOutFields("FAE-1", inside, "req-0000000000000002", 0)
        assertEquals(setOf("name", "request_id", "latitude", "longitude", "accuracy_m", "gps_captured_at"), out.keys)
    }

    private fun homeSites(vararg extra: Pair<String, Any?>) = Attendance.checkInSites(mapOf(
        "check_in_sites" to listOf(mapOf("name" to "SITE-A", "label" to "Site A", "latitude" to 17.0, "longitude" to 78.0, "radius_m" to 100.0, "shifts" to emptyList<Any>(),
            "self_photo_required" to false, "own_face_required" to false, "work_from_home_today" to true, *extra)),
    ))!!.single()

    /** O38 (P174): on an approved day of work from home no fence is claimed; a made-up or inexact place still is. */
    @Test
    fun o38_aWorkFromHomeDaySaysSoInsteadOfTheFence() {
        assertTrue(homeSites().workFromHomeToday)
        assertFalse("an older answer without it: a normal day", Attendance.checkInSites(mapOf("check_in_sites" to listOf(mapOf("name" to "S", "shifts" to emptyList<Any>()))))!!.single().workFromHomeToday)
        assertEquals(PlaceLine(PlaceKind.WORK_FROM_HOME, "Work from home today (approved)."), Attendance.placeLine(fence, "Site A", outside, workFromHome = true))
        assertEquals(PlaceKind.WORK_FROM_HOME, Attendance.placeLine(fence, "Site A", inside, workFromHome = true).kind)
        assertEquals(PlaceKind.MADE_UP, Attendance.placeLine(fence, "Site A", outside.copy(mock = true), workFromHome = true).kind)
        assertEquals(PlaceKind.INEXACT, Attendance.placeLine(fence, "Site A", outside.copy(accuracyM = 500.0), workFromHome = true).kind)
        // The place still goes, as on any day.
        assertEquals(outside.latitude, Attendance.checkInFields("SITE-A", outside, null, "req-0000000000000001", 0)["latitude"])
    }

    /** O39 (P174): a real location is needed, at a Poor GPS site too. */
    @Test
    fun o39_aWorkFromHomeDayNeverGoesWithoutALocation() {
        val home = homeSites("no_location_allowed" to true, "no_location_face_required" to true)
        assertTrue("the server's flag as sent", home.noLocationAllowed)
        assertFalse(home.withoutLocation)
        assertTrue(home.copy(workFromHomeToday = false).withoutLocation)
        assertEquals(PlaceKind.MISSING, Attendance.placeLine(fence, "Site A", PlaceRead.Missing(NoPlace.LOCATION_OFF), workFromHome = true).kind)
        assertEquals(AttendanceRefusal("Turn on location to check in.", After.PHONE_SETTINGS), Attendance.refusal("location_needed", "x"))
    }

    /** O40 (P174): the selfie always, checked against one's own face with the live check. */
    @Test
    fun o40_aWorkFromHomeDayTakesTheOwnFaceSelfie() {
        val home = homeSites()
        assertTrue(Attendance.needsSelfie(home, noLocation = false, asked = false))
        assertTrue(Attendance.ownFaceCheck(home, noLocation = false))
        assertFalse(Attendance.ownFaceCheck(home.copy(workFromHomeToday = false), noLocation = false))
    }

    /** O41 (P174): a supervisor has no work from home. */
    @Test
    fun o41_wfhNotForSupervisorsHasItsSentence() {
        assertTrue("wfh_not_for_supervisors" in Attendance.CODES)
        assertEquals(AttendanceRefusal("Work from home is not for supervisors. Check in at your site.", After.BACK), Attendance.refusal("wfh_not_for_supervisors", "x"))
    }

    /** O42 (P174): the answer's `work_from_home` is said on the result line. */
    @Test
    fun o42_theAnswersWorkFromHomeIsSaid() {
        assertEquals("Checked in at 09:00. Work from home. Waiting for approval.",
            Attendance.checkedIn(mapOf("check_in_time" to "2026-12-02 09:00:00", "state" to "Submitted", "work_from_home" to "true"), unapprovedWaiting = true))
        assertEquals("Checked in at 09:00. Waiting for approval.",
            Attendance.checkedIn(mapOf("check_in_time" to "2026-12-02 09:00:00", "state" to "Submitted", "work_from_home" to "false"), unapprovedWaiting = true))
    }

    // b136 (O45-O49): the smooth signed check-in.

    private fun step(seconds: Int = 30, asked: Long = 1_000, got: Long = 1_200) = HeldStep(ServerCue("cue-1", Cue.BLINK, seconds), asked, got)

    @Test
    fun o45_theStepIsAskedOnlyAfterASteadyFace() {
        val watch = StepWatch()
        // No face, or a face that is not good, never asks.
        assertFalse(watch.frame(false, 0))
        assertFalse(watch.frame(true, 100))
        assertFalse(watch.frame(true, 400))
        // A break starts the half second again.
        assertFalse(watch.frame(false, 500))
        assertFalse(watch.frame(true, 600))
        assertFalse(watch.frame(true, 1_000))
        assertTrue("asked after 0.5 s steady", watch.frame(true, 1_100))
        assertTrue(watch.asking)
        // Asked once: the next frames wait for the answer.
        assertFalse(watch.frame(true, 1_200))
        assertNull("no step, no photo", watch.hands(1_150, 1_200))
    }

    @Test
    fun o46_theStepsTimeRunsFromTheAsk() {
        val held = step(seconds = 30, asked = 1_000, got = 3_000)
        assertEquals(30_000L, held.leftMs(1_000))
        assertEquals(28_000L, held.leftMs(3_000))
        assertTrue(held.usable(1_000 + 27_999))
        assertFalse("2 s or less left: not used", held.usable(1_000 + 28_000))
        // O49: the slim line only under 10 s left.
        assertNull(held.slowShare(1_000 + 20_000))
        assertEquals(0.5f, held.slowShare(1_000 + 25_000)!!, 0.001f)
        assertEquals(0f, held.slowShare(1_000 + 40_000)!!, 0.001f)
    }

    @Test
    fun o47_o48_anExpiredStepGivesANewStepAndANewPhoto_atMostTwice_neverAnOlderPhoto() {
        val renewals = StepRenewals()
        val watch = StepWatch()
        var t = 0L
        val sent = mutableListOf<Pair<String, Long>>()
        var gaveUp = false
        // The screen's ask: a step of 10 s each time, until the tap's steps are used up.
        fun ask() {
            if (!renewals.ask()) { gaveUp = true; watch.got(null); return }
            watch.got(HeldStep(ServerCue("cue-${renewals.asked}", Cue.BLINK, 10), t, t + 200))
        }
        // The face is steady: the first step.
        while (!watch.frame(true, t)) t += 100
        ask()
        t += 300
        val first = watch.held!!
        val oldPhoto = t
        // The step runs out before a photo is handed on: a new step is asked by itself.
        while (!watch.frame(true, t)) t += 100
        assertTrue(t - first.askedAtMs >= 8_000)
        assertNull("the old step is dropped", watch.held)
        ask()
        assertEquals("cue-2", watch.held!!.step.id)
        assertNull("a photo older than the new step is never sent", watch.hands(oldPhoto, t + 300))
        t += 300
        // A new photo after the new step goes with the new step.
        val photo = t
        t += 100
        watch.hands(photo, t)?.let { sent += it.step.id to photo }
        assertEquals(listOf("cue-2" to photo), sent)
        // It runs out once more, then once more: the third new step is never asked.
        while (!watch.frame(true, t)) t += 100
        ask()
        assertEquals("cue-3", watch.held!!.step.id)
        while (!watch.frame(true, t)) t += 100
        ask()
        assertTrue("at most 2 new steps per tap", gaveUp)
        assertEquals(3, renewals.asked)
        assertNull(watch.held)
        assertNull(watch.hands(t, t))
    }

    /** Review 5: a short server window is never counted as run out at once: the margin is a fifth of it under 10 s. */
    @Test
    fun o46_aShortWindowIsNotRunOutAtOnce() {
        val three = HeldStep(ServerCue("cue-1", Cue.BLINK, 3), 0, 200)
        assertEquals(600L, three.marginMs)
        assertTrue("usable at its answer", three.usable(200))
        assertTrue(three.usable(2_399))
        assertFalse(three.usable(2_400))
        val two = HeldStep(ServerCue("cue-1", Cue.BLINK, 2), 0, 200)
        assertTrue("2 s: usable at its answer (a 2 s margin would never be)", two.usable(200))
        assertEquals(2_000L, step(seconds = 30).marginMs)
    }
}
