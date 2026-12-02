package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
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
        assertEquals("Checked in at 08:57, checked out at 17:57. Present.", done.line)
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
        assertEquals(After.WITHOUT_LOCATION, leads["location_needed"])
        assertEquals(After.WITHOUT_LOCATION, leads["location_invalid"])
        assertEquals(After.REASON, leads["reason_needed"])
        assertEquals(After.REASON, leads["remarks_too_long"])
        assertEquals(After.REFRESH, leads["closed_automatically"])
        assertEquals(After.REFRESH, leads["rejected_final"])
        assertEquals(After.BACK, leads["supervisor_records"])
        assertEquals(29, Attendance.CODES.toSet().size)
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
        assertEquals(OwnAction.CORRECT, action("Returned"))
        assertNull("a rejection is final", action("Rejected"))
        assertNull("an unknown word allows nothing", action("Archived"))
        assertNull(action("Pending Verification"))
        assertEquals("Your check-in was returned to correct. Reason: Photo unclear", Attendance.ownNow(site, listOf(entry("Returned", remarks = "Photo unclear"))).line)
        assertTrue(Attendance.ownNow(site, listOf(entry("Rejected", remarks = "Photo unclear"))).line.startsWith("Your check-in was rejected. A rejection is final"))
        // Closed by the system, not by the person: said so.
        assertEquals("Checked in at 08:57, checked out at 20:57 by the system. Present.", Attendance.ownNow(site, listOf(entry("Approved", out = at.plusHours(12), method = "Automatic (12 hours)"))).line)
        // No shift now: nothing to do, said plainly.
        assertNull(Attendance.ownNow(site.copy(shiftNow = null), emptyList()).action)
    }

    @Test
    fun o15_aCheckInNotYetApproved_isWaitingOrPresentAsTheSettingSays() {
        assertEquals(Tone.WAITING to "Waiting for approval", Attendance.ownWord("Submitted", unapprovedWaiting = true))
        assertEquals(Tone.GOOD to "Present", Attendance.ownWord("Submitted", unapprovedWaiting = false))
        for (waiting in listOf(true, false)) {
            assertEquals(Tone.GOOD to "Present", Attendance.ownWord("Approved", waiting))
            assertEquals(Tone.WRONG to "Rejected", Attendance.ownWord("Rejected", waiting))
            assertEquals(Tone.WRONG to "Returned", Attendance.ownWord("Returned", waiting))
            assertEquals(Tone.CARE to "Unknown", Attendance.ownWord("Archived", waiting))
        }
    }

    @Test
    fun o16_aCorrection_carriesTheEntryItsRevisionWhatWasCorrectedAndAFreshPlace() {
        val sent = Attendance.correctFields(entry("Returned"), "  Stood at the gate  ", inside, null, "req-0000000000000001", 0)
        assertEquals("FAE-1", sent["name"])
        assertEquals(3, sent["revision"])
        assertEquals("Stood at the gate", sent["remarks"])
        assertEquals(17.0, sent["latitude"])
        assertFalse("photo" in sent)
        assertEquals("data:x", Attendance.correctFields(entry("Returned"), "r", inside, "data:x", "req-0000000000000001", 0)["photo"])
        assertEquals(After.REASON, Attendance.refusal("reason_needed", "x").after)
        assertEquals(After.REFRESH, Attendance.refusal("not_returned", "x").after)
    }

    @Test
    fun o17_theResult_isWhatTheServerAnswered() {
        assertEquals("Checked in at 08:57. With the approver: waiting for approval.", Attendance.checkedIn(mapOf("state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03.123456", "location_missing" to "false"), true))
        assertEquals("Checked in at 08:57. With the approver.", Attendance.checkedIn(mapOf("state" to "Submitted", "check_in_time" to "2026-11-30 08:57:03"), false))
        assertEquals("Checked in at 08:57. Approved.", Attendance.checkedIn(mapOf("state" to "Approved", "check_in_time" to "2026-11-30 08:57:03"), true))
        // A repeated request answers the name and the state only.
        assertEquals("Checked in. Approved.", Attendance.checkedIn(mapOf("name" to "FAE-1", "state" to "Approved"), true))
        assertEquals("Checked in. The server answered a state this app does not know.", Attendance.checkedIn(mapOf("name" to "FAE-1"), true))
        assertEquals("Checked out at 18:04.", Attendance.checkedOut(mapOf("check_out_time" to "2026-11-30 18:04:00", "checkout_method" to "Self check-out")))
        assertEquals("Checked out at 18:04. No location was recorded.", Attendance.checkedOut(mapOf("check_out_time" to "2026-11-30 18:04:00", "checkout_method" to "Self check-out, no location")))
        assertEquals("Sent again. With the approver: waiting for approval.", Attendance.corrected(mapOf("state" to "Submitted"), true))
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
        assertEquals("T12", WorkerAction.CHANGE to "Returned to you to correct.", Attendance.workerAction(worker("W1", "Returned", "FAE-9", edit = true), "ME"))
        assertEquals("a returned entry I may not edit is only opened", WorkerAction.OPEN to null, Attendance.workerAction(worker("W1", "Returned", "FAE-9"), "ME"))
        assertEquals("T13: even if the server said can_edit", WorkerAction.OPEN to "Rejected: final. The day is not counted.", Attendance.workerAction(worker("W1", "Rejected", "FAE-9", edit = true), "ME"))
        assertEquals("T14", null to "The server gave a state this app does not know.", Attendance.workerAction(worker("W1", "Archived", "FAE-9", edit = true), "ME"))
    }

    @Test
    fun t5toT8_aMark_sendsWhatTheCallNeedsAndSaysWhatIsMissing() {
        val helper = worker("W1")
        val driver = worker("W2", machine = true)
        assertEquals("Choose Present or Absent.", Attendance.markProblem(MarkForm(), helper, teamSite, inside, false))
        // T5 and T6: a photo where the site wants one.
        assertEquals("Take the worker's photo.", Attendance.markProblem(MarkForm(present = true), helper, teamSite, inside, false))
        assertNull(Attendance.markProblem(MarkForm(present = true), helper, teamSite, inside, true))
        assertNull("a site that wants none", Attendance.markProblem(MarkForm(present = true), helper, teamSite.copy(photoForPresent = false), inside, false))
        val present = Attendance.markFields("SITE-A", "SHIFT-DAY", helper, MarkForm(present = true), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals("Present", present["attendance_status"])
        assertEquals("data:x", present["photo"])
        assertEquals("Not applicable", present["work_mode"])
        assertEquals("by_hand", present["chosen_by"])
        assertEquals(listOf("req-0000000000000001", "cap-0000000000000001"), listOf(present["request_id"], present["capture_id"]))
        assertFalse("a new entry names none", "name" in present || "revision" in present || "asset" in present)
        // T7: absent needs a reason and carries no photo and no machine.
        assertEquals("Add the reason for the absence.", Attendance.markProblem(MarkForm(present = false, remarks = "  "), driver, teamSite, inside, true))
        val absent = Attendance.markFields("SITE-A", "SHIFT-DAY", driver, MarkForm(present = false, operating = true, asset = "AST-1", remarks = "Sick"), inside, "data:x", "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals(listOf("Absent", "Not applicable", "Sick"), listOf(absent["attendance_status"], absent["work_mode"], absent["remarks"]))
        assertFalse("photo" in absent || "asset" in absent)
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

    @Test
    fun t10_sending_namesTheEntryWithItsOwnRequestIdAndSaysWhereItWent() {
        assertEquals(mapOf<String, String?>("name" to "FAE-2", "request_id" to "req-0000000000000002"), Attendance.submitArgs("FAE-2", "req-0000000000000002"))
        assertEquals("the engineer's check, where the site has it", Tone.WAITING to "with the engineer, who checks it first", Attendance.sent("Pending Verification"))
        assertEquals(Tone.WAITING to "with the approver", Attendance.sent("Submitted"))
        assertEquals(Tone.WAITING to "with the approver", Attendance.sent("Verified"))
        assertEquals(Tone.GOOD to "approved", Attendance.sent("Approved"))
        assertEquals(Tone.CARE, Attendance.sent(null).first)
    }

    @Test
    fun t12_aCorrection_carriesTheEntryAndTheRevisionLastSeen() {
        val returned = worker("W1", "Returned", "FAE-9", edit = true)
        val sent = Attendance.markFields("SITE-A", "SHIFT-DAY", returned, MarkForm(present = true), inside, null, "req-0000000000000001", "cap-0000000000000001", 0)
        assertEquals(listOf<Any?>("FAE-9", 2), listOf(sent["name"], sent["revision"]))
        assertFalse("the entry keeps its photo", "photo" in sent)
        assertNull("no new photo is needed to correct", Attendance.markProblem(MarkForm(present = true), returned, teamSite, inside, false))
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
        assertEquals(TeamSite("SITE-A", "Site A", supervisor = true, approver = false, verifier = false, shifts = emptyList(), shiftNow = null, assets = listOf(SiteAsset("AST-1", "Excavator 1")), faceOn = true), sites)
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
}
