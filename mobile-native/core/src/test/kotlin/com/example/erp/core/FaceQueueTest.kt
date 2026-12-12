package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The face queue's path table (FaceQueue Q1 to Q7), one test per row. Synthetic rows only. */
class FaceQueueTest {
    private val row = mapOf(
        "name" to "FFC-1", "state" to "Needs review", "site" to "S1", "shift" to "Morning", "attendance_date" to "2026-12-03",
        "captured_by" to "sup@example.com", "captured_by_name" to "Sam Supervisor", "captured_at" to "2026-12-03 08:15:00.123", "captured_offline" to 1,
        "accuracy_m" to 12.4, "photo" to "/private/files/face-FFC-1.jpg", "decision" to "uncertain", "candidates" to emptyList<Any>(),
        "note" to "Two faces in the photo.", "suggested_employee" to "W1", "suggested_employee_name" to "Worker One", "can_approve" to true, "remarks" to "",
    )

    private fun one(vararg change: Pair<String, Any?>) = FaceQueue.captures(listOf(row + change))!!.single()

    @Test
    fun q1_theRowsAreRead_andTheSiteIsAlwaysSent() {
        val c = one()
        assertEquals("FFC-1", c.name)
        assertEquals(FaceQueue.WAITING, c.state)
        assertEquals("Morning", c.shift)
        assertEquals(LocalDate.of(2026, 12, 3), c.attendanceDate)
        assertEquals("Sam Supervisor", c.capturedByName)
        assertEquals(LocalDateTime.of(2026, 12, 3, 8, 15), c.capturedAt)
        assertTrue(c.capturedOffline)
        assertEquals(12.4, c.accuracyM!!, 0.0)
        assertTrue(c.hasPhoto)
        assertEquals("W1", c.suggested)
        assertEquals("Worker One", c.suggestedName)
        assertTrue(c.canApprove)
        assertEquals("Two faces in the photo.", c.note)
        assertFalse(one("captured_offline" to 0).capturedOffline)
        assertEquals(mapOf("site" to "S1"), FaceQueue.pendingArgs("S1"))
        assertEquals(mapOf("S1" to "Site A", "S3" to "S3"), FaceQueue.approverSites(listOf(
            mapOf("name" to "S1", "label" to "Site A", "approver" to true), mapOf("name" to "S2", "supervisor" to true), mapOf("name" to "S3", "approver" to true),
        )))
        assertNull("a site without its name", FaceQueue.approverSites(listOf(mapOf("approver" to true))))
        assertNull("no list", FaceQueue.approverSites(null))
        assertEquals("erpnext_drive_integrations.custom_hr.api.face_queue_pending", FaceQueue.PENDING)
        assertEquals("erpnext_drive_integrations.custom_hr.api.face_queue_resolve", FaceQueue.RESOLVE)
        assertEquals("erpnext_drive_integrations.custom_hr.api.face_queue_reject", FaceQueue.REJECT)
    }

    @Test
    fun q2_anyDamageMakesTheWholeListUnreadable() {
        assertNull("no name", FaceQueue.captures(listOf(row, row - "name")))
        assertNull("no state", FaceQueue.captures(listOf(row - "state")))
        assertNull("a time that is not one", FaceQueue.captures(listOf(row + ("captured_at" to "soon"))))
        assertNull("a day that is not one", FaceQueue.captures(listOf(row + ("attendance_date" to "3/12"))))
        assertNull("not a row", FaceQueue.captures(listOf(row, "x")))
        assertNull("a yes/no that is neither", FaceQueue.captures(listOf(row + ("can_approve" to "maybe"))))
        assertNull("a yes/no that is neither (offline)", FaceQueue.captures(listOf(row + ("captured_offline" to 2))))
        assertNull("an accuracy that is no number", FaceQueue.captures(listOf(row + ("accuracy_m" to "near"))))
        assertFalse("can_approve missing: no", FaceQueue.captures(listOf(row - "can_approve"))!!.single().canApprove)
        assertNull("no list", FaceQueue.captures(mapOf("x" to 1)))
        assertEquals(emptyList<QueuedCapture>(), FaceQueue.captures(emptyList<Any>()))
    }

    @Test
    fun q3_onlyTheServersSuggestion_onAWaitingPhoto_neverOneThePersonTook() {
        assertEquals(mapOf("name" to "FFC-1", "employee" to "W1", "request_id" to "r1"), FaceQueue.resolveArgs(one(), "pm@example.com", "r1"))
        assertNull("can_approve false", FaceQueue.resolveArgs(one("can_approve" to false), "pm@example.com", "r1"))
        assertNull("no suggestion", FaceQueue.resolveArgs(one("suggested_employee" to null), "pm@example.com", "r1"))
        assertNull("decided already", FaceQueue.resolveArgs(one("state" to "Resolved"), "pm@example.com", "r1"))
        assertNull("the person took it", FaceQueue.resolveArgs(one(), "sup@example.com", "r1"))
        assertNull("nobody known", FaceQueue.resolveArgs(one(), null, "r1"))
        assertEquals("Yes, it is Worker One", FaceQueue.approveWords(one()))
        assertEquals("Saved. Worker One is marked present for this shift.", FaceQueue.approved(one()))
    }

    @Test
    fun q4_aRejectNeedsAReasonOf1To500() {
        assertEquals(mapOf("name" to "FFC-1", "reason" to "Not our worker.", "request_id" to "r1"), FaceQueue.rejectArgs(one(), "pm@example.com", " Not our worker. ", "r1"))
        assertEquals("also without a suggestion", "FFC-1", FaceQueue.rejectArgs(one("suggested_employee" to null, "can_approve" to false), "pm@example.com", "x", "r1")!!["name"])
        assertNull("no reason", FaceQueue.rejectArgs(one(), "pm@example.com", "   ", "r1"))
        assertEquals(500, FaceQueue.rejectArgs(one(), "pm@example.com", "x".repeat(500), "r1")!!["reason"]!!.length)
        assertNull("501", FaceQueue.rejectArgs(one(), "pm@example.com", "x".repeat(501), "r1"))
        assertNull("the person took it", FaceQueue.rejectArgs(one(), "sup@example.com", "Not our worker.", "r1"))
        assertNull("decided already", FaceQueue.rejectArgs(one("state" to "Rejected"), "pm@example.com", "Not our worker.", "r1"))
    }

    @Test
    fun q5_whatThePageSays() {
        assertEquals("Taken by Sam Supervisor, ${Format.dayTime(LocalDateTime.of(2026, 12, 3, 8, 15))}. Shift: Morning.", FaceQueue.taken(one()))
        assertEquals("never the user ID", "Taken, ${Format.dayTime(LocalDateTime.of(2026, 12, 3, 8, 15))}. Shift: Morning.", FaceQueue.taken(one("captured_by_name" to null)))
        assertEquals("Place measured to within about 12 m.", FaceQueue.placeWords(one()))
        assertNull(FaceQueue.placeWords(one("accuracy_m" to null)))
        assertEquals("Face match: Worker One.", FaceQueue.matchWords(one()))
        assertEquals(FaceQueue.NO_MATCH, FaceQueue.matchWords(one("suggested_employee" to null)))
    }

    @Test
    fun q6_everyCodeHasItsSentence() {
        for (code in listOf("no_suggestion", "not_suggested", "not_allowed", "already_marked", "attendance_exists", "no_team", "other_department", "not_your_team", "employee_inactive", "not_found", "decided", "already_decided", "reason_needed")) {
            val said = FaceQueue.refusal(code, "server words")
            assertTrue(code, said != "server words" && !said.contains("server"))
        }
        assertEquals(FaceRegistration.CHANGED, FaceQueue.refusal("changed", null))
        assertEquals("Decide this on your key phone.", FaceQueue.refusal("phone_only", null))
        assertEquals("You are absent or on leave today, so you cannot decide this.", FaceQueue.refusal("away_today", null))
        for (code in listOf("request_id_used", "request_id_mismatch", "request_id_invalid", "in_progress")) assertEquals(Requests.sentence(code), FaceQueue.refusal(code, null))
        assertEquals("already decided: no code, the server's readable words", "This capture has already been decided.", FaceQueue.refusal(null, "This capture has already been decided."))
        assertEquals("This was not accepted. The list has been read again.", FaceQueue.refusal("refused", "Traceback frappe.x"))
    }

    @Test
    fun q7_thePhotoIsNeverFetched_onlyTheWebIsNamed() {
        assertEquals("Open the photo on the web", FaceQueue.OPEN_ON_WEB)
        assertFalse(one("photo" to null).hasPhoto)
        // Nothing in the rules reads or keeps the photo's address: only whether there is one.
        assertFalse(QueuedCapture::class.java.declaredFields.any { it.name.contains("photo", ignoreCase = true) && it.type == String::class.java })
    }

    @Test
    fun q8_approvingOnThePhoneOnlyWithTheAdminsSwitch() {
        assertFalse("the switch off (the default): no button", FaceQueue.approveShown(one(), "pm@example.com", onPhone = false))
        assertTrue("on: the button where the server allows it", FaceQueue.approveShown(one(), "pm@example.com", onPhone = true))
        assertFalse("on, but can_approve false", FaceQueue.approveShown(one("can_approve" to false), "pm@example.com", onPhone = true))
        assertFalse("on, but the person took it", FaceQueue.approveShown(one(), "sup@example.com", onPhone = true))
        assertFalse(AppSettings.DEFAULTS.faceApproveOnPhone)
        assertEquals("The photo is not shown in the app. Check it on a computer before you approve.", FaceQueue.CHECK_PHOTO_FIRST)
        assertTrue("on, a match, can_approve false: another approver", FaceQueue.anotherDecides(one("can_approve" to false), onPhone = true))
        assertFalse("off: the approve line instead", FaceQueue.anotherDecides(one("can_approve" to false), onPhone = false))
        assertFalse("no match: nothing to approve", FaceQueue.anotherDecides(one("can_approve" to false, "suggested_employee" to null), onPhone = true))
        assertFalse("may approve", FaceQueue.anotherDecides(one(), onPhone = true))
        assertEquals("Another approver decides this one.", FaceQueue.ANOTHER_DECIDES)
        // The server's refusal while the switch is off (approve_off, 403): its own sentence, never the server's words.
        assertEquals(
            "Approving faces on the phone is switched off. You can still reject, or approve on the computer if allowed.",
            FaceQueue.refusal("approve_off", "server words"),
        )
    }

    /** S4 (NM-1): who took it, with the role word; without one the name alone; never the user ID. */
    @Test
    fun s4_whoTookItWithTheRoleWord() {
        val at = Format.dayTime(LocalDateTime.of(2026, 12, 3, 8, 15))
        assertEquals("Taken by Sam Supervisor (Supervisor), $at. Shift: Morning.", FaceQueue.taken(one("captured_by_role_word" to "Supervisor")))
        assertEquals("Taken by Sam Supervisor, $at. Shift: Morning.", FaceQueue.taken(one("captured_by_role_word" to null)))
        assertEquals("Taken, $at. Shift: Morning.", FaceQueue.taken(one("captured_by_name" to null, "captured_by_role_word" to "Supervisor")))
        assertEquals("Taken, $at. Shift: Morning.", FaceQueue.taken(one("captured_by_name" to "sup@example.com")))
        assertNull("a role word that is not text: unreadable", FaceQueue.captures(listOf(row + ("captured_by_role_word" to 3))))
    }

    /** S10 (SD11): resolve and reject carry the capture's revision (else `modified`) inside the signed body. */
    @Test
    fun sd11_resolveAndRejectSendTheRevisionTheyShowed() {
        val modified = one("modified" to "2026-12-03 08:15:01.000001")
        assertEquals("2026-12-03 08:15:01.000001", FaceQueue.resolveArgs(modified, "pm@example.com", "r1")!!["version"])
        assertEquals("2026-12-03 08:15:01.000001", FaceQueue.rejectArgs(modified, "pm@example.com", "Not him.", "r1")!!["version"])
        val revised = one("revision" to 4, "modified" to "x")
        assertEquals("the revision first", "4", FaceQueue.resolveArgs(revised, "pm@example.com", "r1")!!["version"])
        assertTrue("\"version\":\"4\"" in SignedDecision.body(FaceQueue.rejectArgs(revised, "pm@example.com", "Not him.", "r1")!!))
        assertEquals("the row's version first", "v7", FaceQueue.resolveArgs(one("version" to "v7", "revision" to 4), "pm@example.com", "r1")!!["version"])
        assertFalse("none read: none sent", "version" in FaceQueue.resolveArgs(one(), "pm@example.com", "r1")!!)
    }

    /** S10 (P217): a row with `has_photo`. */
    private fun streamed(vararg change: Pair<String, Any?>) = FaceQueue.captures(listOf(row - "photo" + ("has_photo" to true) + change))!!.single()

    @Test
    fun q9_anS10RowsPhotoIsOfferedToItsProjectManager_onlyWithTheSwitchOn() {
        val c = streamed()
        assertTrue(c.hasPhoto)
        assertTrue(c.photoStreamed)
        assertFalse("has_photo false", streamed("has_photo" to false).hasPhoto)
        assertNull("has_photo that is neither: unreadable", FaceQueue.captures(listOf(row + ("has_photo" to "maybe"))))
        assertFalse("an older server's row: not streamed", one().photoStreamed)
        assertTrue(FaceQueue.photoOffered(c, "pm@example.com", onPhone = true))
        assertFalse("the switch off", FaceQueue.photoOffered(c, "pm@example.com", onPhone = false))
        assertFalse("the person took it", FaceQueue.photoOffered(c, "sup@example.com", onPhone = true))
        assertFalse("no photo kept", FaceQueue.photoOffered(streamed("has_photo" to false), "pm@example.com", onPhone = true))
        assertFalse("decided already", FaceQueue.photoOffered(streamed("state" to "Resolved"), "pm@example.com", onPhone = true))
        assertFalse("an older server's row: never fetched", FaceQueue.photoOffered(one(), "pm@example.com", onPhone = true))
        assertEquals("erpnext_drive_integrations.custom_hr.api.face_queue_photo", FaceQueue.PHOTO)
        assertEquals(mapOf("name" to "FFC-1"), FaceQueue.photoArgs(c))
    }

    @Test
    fun q10_approveWaitsUntilThePhotoWasOpened() {
        val c = streamed()
        assertFalse("not opened yet", FaceQueue.approveReady(c, photoSeen = false))
        assertTrue("opened on this page", FaceQueue.approveReady(c, photoSeen = true))
        assertFalse("no photo kept: never", FaceQueue.approveReady(streamed("has_photo" to false), photoSeen = true))
        assertTrue("an older server's row: as before (Q8)", FaceQueue.approveReady(one(), photoSeen = false))
        assertEquals("Open the photo first, then approve.", FaceQueue.refusal("photo_not_seen", "x"))
        assertEquals(FaceQueue.PHOTO_FIRST, "Open the photo first, then approve.")
    }

    @Test
    fun q11_aPhotoRefusalIsSaidInPlainWords() {
        assertEquals(FaceQueue.PHOTO_LIMIT, FaceQueue.photoRefusal(417, "limit_reached"))
        assertEquals(FaceQueue.PHOTO_LIMIT, FaceQueue.photoRefusal(429, null))
        assertEquals(FaceQueue.NO_PHOTO, FaceQueue.photoRefusal(404, "no_photo"))
        assertEquals(FaceQueue.APPROVE_OFF, FaceQueue.photoRefusal(403, "approve_off"))
        assertEquals("Decide this on your key phone.", FaceQueue.photoRefusal(403, "phone_only"))
        assertEquals(FaceQueue.refusal("not_allowed", null), FaceQueue.photoRefusal(403, "not_allowed"))
        assertEquals("no answer", FaceQueue.PHOTO_FAILED, FaceQueue.photoRefusal(null, null))
        assertEquals("an unknown code", FaceQueue.PHOTO_FAILED, FaceQueue.photoRefusal(500, "boom"))
    }
}
