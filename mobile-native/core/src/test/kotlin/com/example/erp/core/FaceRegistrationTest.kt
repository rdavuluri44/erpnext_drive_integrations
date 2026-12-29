package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * One test per row of the path table in FaceRegistration.kt (R rows). The expected `face_enrol` arguments below are
 * also run through the server's own validators (`face.validate_consent`, `face.validate_live_step`, the minimum of
 * angles and the points' rule) by `tests/test_mobile_native.py`, which reads them from this file between the
 * ENROL-FIXTURE marks: keep them as raw strings.
 */
class FaceRegistrationTest {
    private val five = listOf(10.0 to 20.0, 30.0 to 20.0, 20.0 to 30.0, 12.0 to 40.0, 28.0 to 40.0)
    private fun shots(n: Int) = (1..n).map { EnrolShot("data:image/jpeg;base64,A$it==", five) }
    private val agreement = Agreement("v2", "The agreement.")

    // ENROL-FIXTURE-BEGIN
    private val photos = """["data:image/jpeg;base64,A1==","data:image/jpeg;base64,A2==","data:image/jpeg;base64,A3=="]"""
    private val points = """[[[10.0,20.0],[30.0,20.0],[20.0,30.0],[12.0,40.0],[28.0,40.0]],[[10.0,20.0],[30.0,20.0],[20.0,30.0],[12.0,40.0],[28.0,40.0]],[[10.0,20.0],[30.0,20.0],[20.0,30.0],[12.0,40.0],[28.0,40.0]]]"""
    private val consent = """{"accepted":true,"identity_checked":true,"agreement_version":"v2","language":"English"}"""
    private val liveStep = """{"challenge":["blink","turn_left"],"passed":true}"""
    // ENROL-FIXTURE-END

    private fun args(n: Int = 3, accepted: Boolean = true, idChecked: Boolean = true) =
        FaceRegistration.enrolArgs("EMP-1", shots(n), agreement, accepted, idChecked, "req-000000000000001", listOf("blink", "turn_left"), passed = true)

    @Test
    fun r1_theStraightOnFramesWithTheirPoints_neverFewerThanTheServersMinimum() {
        val a = args()!!
        assertEquals(mapOf("employee" to "EMP-1", "photos" to photos, "points" to points, "straight_on" to "true", "consent" to consent, "live_step" to liveStep, "request_id" to "req-000000000000001"), a)
        // Fewer than 3 frames, or a frame without its five points, is never sent; at most 5 go.
        assertNull(args(2))
        assertNull(FaceRegistration.enrolArgs("EMP-1", listOf(EnrolShot("a", five), EnrolShot("b", five), EnrolShot("c", five.take(4))), agreement, true, true, "r", emptyList(), true))
        assertEquals(5, Regex("data:").findAll(args(7)!!["photos"]!!).count())
        assertFalse("no move asked: no live step", "live_step" in FaceRegistration.enrolArgs("EMP-1", shots(3), agreement, true, true, "r", emptyList(), true)!!)
    }

    @Test
    fun r2_waitingOnlyWhenTheServerSaysSo() {
        val waiting = FaceRegistration.answered(Reply.Answer(200, fields = mapOf("employee" to "EMP-1", "awaiting_confirmation" to "true", "kind" to "first")))
        assertEquals(Enrolled.Done(true, "first"), waiting)
        assertEquals("Sent. Waiting for the project manager.", FaceRegistration.sentence(waiting as Enrolled.Done))
        val used = FaceRegistration.answered(Reply.Answer(200, fields = mapOf("employee" to "EMP-1", "awaiting_confirmation" to "false")))
        assertEquals("Registered.", FaceRegistration.sentence(used as Enrolled.Done))
    }

    @Test
    fun r3_aRuleRefusalSaysWhy() {
        assertEquals(Enrolled.Refused("hr_identity_check_needed", FaceRegistration.AFTER_DELETION),
            FaceRegistration.answered(Reply.Answer(403, "x", mapOf("code" to "hr_identity_check_needed"))))
        assertEquals(Enrolled.Refused("not_live", "Not live."), FaceRegistration.answered(Reply.Answer(417, "Not live.", mapOf("code" to "not_live"))))
        // An unreadable server text is never shown.
        assertEquals("The company system did not accept this.", (FaceRegistration.answered(Reply.Answer(417, "<html>Traceback (most recent call last)</html>")) as Enrolled.Refused).sentence)
        assertEquals("The company system asks for more photos than this phone takes. Ask your admin.", FaceRegistration.refusal("angles_missing", "x"))
    }

    @Test
    fun r4_nothingFinal_tryAgainWithTheSameId() {
        for (reply in listOf(Reply.NoConnection("x"), Reply.Answer(409, "x", mapOf("code" to "in_progress")), Reply.Answer(500), Reply.Answer(503), Reply.Answer(401), Reply.Answer(302), Reply.Answer(200)))
            assertTrue("$reply", FaceRegistration.answered(reply) is Enrolled.TryAgain)
        assertEquals(Enrolled.TryAgain(FaceRegistration.NEEDS_SERVER), FaceRegistration.answered(Reply.NoConnection("x")))
        assertTrue((FaceRegistration.answered(Reply.Answer(500)) as Enrolled.TryAgain).sentence.startsWith("The company system has a problem right now."))
    }

    /** The owner's texts of 29 December 2026: the reason once; "Trying..." only while the app's own tries run. */
    @Test
    fun whatTheFacesPageSaysWhenSomethingDidNotLoad() {
        val both = "${FaceRegistration.NO_WORKERS} ${FaceRegistration.NO_AGREEMENT}"
        val noSignal = Unread(Why.NO_CONNECTION, retry = true)
        assertEquals("Workers didn't load. Agreement didn't load. Check your connection.", noSignal.sentence(both))
        assertEquals("Workers didn't load. Check your connection.", noSignal.sentence(FaceRegistration.NO_WORKERS, slow = true))
        for (why in listOf(Why.SERVER_FAILED, Why.SLOW_DOWN)) {
            assertEquals("Agreement didn't load. Trying...", Unread(why, retry = true).sentence(FaceRegistration.NO_AGREEMENT))
            assertEquals("Agreement didn't load.", Unread(why, retry = true).sentence(FaceRegistration.NO_AGREEMENT, slow = true))
            assertEquals("nothing is tried without a network", "Agreement didn't load. Check your connection.", Unread(why, retry = true).sentence(FaceRegistration.NO_AGREEMENT, offline = true))
        }
        assertEquals("the button alone", "Workers didn't load.", Unread(Why.SLOW_DOWN, retry = false).sentence(FaceRegistration.NO_WORKERS))
        assertEquals("Workers didn't load. ${Why.NOT_ALLOWED.sentence}", Unread(Why.NOT_ALLOWED, retry = false).sentence(FaceRegistration.NO_WORKERS))
    }

    @Test
    fun r5_theWorkersFromFaceSitesAndFacePeople() {
        val workers = listOf(
            mapOf("employee" to "W1", "employee_name" to "Worker One", "face_state" to "registered", "may_enrol" to true),
            mapOf("employee" to "W2", "face_state" to "waiting", "may_enrol" to true),
            mapOf("employee" to "W3", "face_state" to "none", "may_enrol" to false),
        )
        assertEquals(listOf(FacePerson("W1", "Worker One", WorkerFace.REGISTERED, true), FacePerson("W2", null, WorkerFace.WAITING_FOR_PM, true), FacePerson("W3", null, WorkerFace.NOT_REGISTERED, false)), FaceRegistration.people(workers))
        assertNull("not readable", FaceRegistration.people("[]"))
        assertEquals(listOf("S1", "S2"), FaceRegistration.sites(listOf(mapOf("name" to "S1"), mapOf("name" to "S2", "site_name" to "Site B"))))
        assertEquals(Agreement("v3", "Text."), FaceRegistration.agreement(mapOf("version" to " v3 ", "texts" to mapOf("English" to "Text.", "Other" to "x"))))
        assertEquals("no English text", Agreement("v3", ""), FaceRegistration.agreement(mapOf("version" to "v3", "texts" to emptyMap<String, String>())))
        assertNull(FaceRegistration.agreement(mapOf("version" to "")))
    }

    @Test
    fun r6_withoutAnEmployeeRecord_theServerDecides() {
        // Second review, 5: the HR Head or the admin without an Employee record registers; the server refuses one's own face.
        assertEquals(null, FaceRegistration.blocked(null, "W1", deletedBefore = false, hrOrAdmin = true))
        assertEquals(null, FaceRegistration.blocked(" ", "W1", deletedBefore = false, hrOrAdmin = true))
        // 6fb435cb (decision 8): a face registered again after a model change waits for the PM, and says why.
        assertEquals("Sent. The face model changed, so the project manager confirms this face first.", FaceRegistration.sentence(Enrolled.Done(true, "model_change")))
        assertNull(FaceRegistration.blocked("SUP", "W1", deletedBefore = false, hrOrAdmin = false))
    }

    @Test
    fun r7_neverOnesOwnFace_hrAndTheAdminIncluded() {
        assertEquals("You cannot register your own face. HR registers it.", FaceRegistration.blocked("EMP-HR", "emp-hr", deletedBefore = false, hrOrAdmin = true))
        assertEquals(listOf("W1"), FaceRegistration.people(listOf(mapOf("employee" to "W1"), mapOf("employee" to "EMP-HR")), me = " emp-hr ")?.map { it.employee })
    }

    @Test
    fun r8_afterADelete_onlyHrOrTheAdminRegisterAgain() {
        assertEquals(FaceRegistration.AFTER_DELETION, FaceRegistration.blocked("SUP", "W1", deletedBefore = true, hrOrAdmin = false))
        assertNull(FaceRegistration.blocked("EMP-HR", "W1", deletedBefore = true, hrOrAdmin = true))
    }

    @Test
    fun r9_theProjectManagersCalls() {
        val waiting = FaceRegistration.pending(listOf(mapOf("employee" to "W1", "employee_name" to "Worker One", "site" to "S1", "registered_by" to "sup@example.com", "version" to 3, "may_decide" to true)))
        assertEquals(listOf(WaitingRegistration("W1", "Worker One", "S1", "sup@example.com", "3", true)), waiting)
        assertEquals(mapOf("employee" to "W1", "decision" to "Confirm", "version" to "3", "request_id" to "req-000000000000001"), FaceRegistration.decideArgs("W1", true, "ignored", "3", "req-000000000000001"))
        assertTrue("SD11: the revision shown is in the signed body", "\"version\":\"3\"" in SignedDecision.body(FaceRegistration.decideArgs("W1", true, "ignored", "3", "req-000000000000001")!!))
        assertEquals("Not the same person", FaceRegistration.decideArgs("W1", false, " Not the same person ", null, "req-000000000000001")!!["reason"])
        assertEquals("This worker has no site yet. Ask your admin to assign one.", FaceRegistration.refusal("worker_has_no_site", "x"))
    }

    @Test
    fun r16_thePmsListSaysEachKindInWords() {
        val rows = FaceRegistration.pending(listOf(
            mapOf("employee" to "W1", "registered_at" to "2026-12-03 08:15:00", "kind" to "reregistration", "replaces_a_face" to true, "request_reason" to " Injury ", "may_decide" to false),
        ))!!
        assertEquals(java.time.LocalDateTime.of(2026, 12, 3, 8, 15), rows[0].registeredAt)
        assertEquals("reregistration", rows[0].kind)
        assertTrue(rows[0].replacesAFace)
        assertEquals("Injury", rows[0].requestReason)
        assertFalse("may_decide false: no buttons", rows[0].mayDecide)
        assertEquals(
            listOf("First registration", "Second registration", "Looks like another worker; registered with an override", "Registered again", "Registered again after it was removed",
                "Registered again after the face system changed; the old face could not be matched", null),
            listOf("first", "second", "look_alike", "reregistration", "after_deletion", "model_change", "new_kind").map(FaceRegistration::kindWords),
        )
        assertNull("a row without its employee: unreadable", FaceRegistration.pending(listOf(mapOf("employee" to "W1"), mapOf("site" to "S1"))))
        assertNull("a time that is not one", FaceRegistration.pending(listOf(mapOf("employee" to "W1", "registered_at" to "soon"))))
        assertNull("no list", FaceRegistration.pending("x"))
        assertNull("a yes/no that is neither", FaceRegistration.pending(listOf(mapOf("employee" to "W1", "may_decide" to "maybe"))))
        assertNull("a yes/no that is neither (replaces)", FaceRegistration.pending(listOf(mapOf("employee" to "W1", "replaces_a_face" to 2))))
        assertFalse("may_decide missing: no buttons", FaceRegistration.pending(listOf(mapOf("employee" to "W1")))!!.single().mayDecide)
    }

    @Test
    fun r17_aRejectNeedsAReasonOf1To500_andEveryDecideCodeHasItsSentence() {
        assertNull("none", FaceRegistration.decideArgs("W1", false, "  ", null, "r"))
        assertEquals("x", FaceRegistration.decideArgs("W1", false, "x", null, "r")!!["reason"])
        assertEquals(500, FaceRegistration.decideArgs("W1", false, "x".repeat(500), null, "r")!!["reason"]!!.length)
        assertNull("501", FaceRegistration.decideArgs("W1", false, "x".repeat(501), null, "r"))
        assertNull("an emoji is one", FaceRegistration.reasonProblem(String(Character.toChars(0x1F600)).repeat(500)))
        assertEquals(FaceRegistration.CHANGED, FaceRegistration.decideRefusal("changed", null))
        for (code in listOf("decided", "already_decided")) assertEquals("This registration no longer waits. The list has been read again.", FaceRegistration.decideRefusal(code, null))
        assertEquals("Write why you reject it.", FaceRegistration.decideRefusal("reason_needed", null))
        assertEquals("This registration no longer waits. The list has been read again.", FaceRegistration.decideRefusal("not_registered", "There is no second registration of this worker to confirm."))
        assertTrue(FaceRegistration.decideRefusal("not_allowed", "x").startsWith("Only the project manager"))
        assertEquals("This worker has no site yet. Ask your admin to assign one.", FaceRegistration.decideRefusal("worker_has_no_site", null))
        assertEquals("Decide this on your key phone.", FaceRegistration.decideRefusal("phone_only", null))
        assertEquals("Check in for today first, then decide.", FaceRegistration.decideRefusal("no_check_in", null))
        assertEquals(Requests.sentence("request_id_used"), FaceRegistration.decideRefusal("request_id_used", null))
        assertEquals(Requests.sentence("request_id_mismatch"), FaceRegistration.decideRefusal("request_id_mismatch", null))
        assertEquals(Requests.sentence("request_id_invalid"), FaceRegistration.decideRefusal("request_id_invalid", null))
        assertEquals(Requests.sentence("in_progress"), FaceRegistration.decideRefusal("in_progress", null))
        assertEquals("Not this one.", FaceRegistration.decideRefusal("refused", "Not this one."))
    }

    @Test
    fun r10_bothTicksForTheRegistration_theIdentityCheckOnlyWithItsOwn() {
        assertNull("no acceptance", args(accepted = false))
        assertNull("no identity check", args(idChecked = false))
        assertEquals("I checked the original ID document.", FaceRegistration.ID_TICK)
        assertEquals("English", FaceRegistration.LANGUAGE)
    }

    @Test
    fun r11_aReRegistrationIsAskedWithAReason() {
        assertEquals(mapOf("employee" to "W1", "reason" to "The face changed after an injury.", "request_id" to "r1"), FaceRegistration.reregistrationArgs("W1", " The face changed after an injury. ", "r1"))
        assertNull(FaceRegistration.reregistrationArgs("W1", "too short", "r1"))
        assertNull(FaceRegistration.reregistrationArgs("W1", "x".repeat(301), "r1"))
    }

    @Test
    fun r13_faceOffIsRetired_stillReadPlainly() {
        // #218 c27242c1: no face switch; an older server's `face_off` still reads as a sentence, never "switched off".
        assertEquals(FaceRegistration.FACE_OFF, FaceRegistration.refusal("face_off", "x"))
        assertFalse("switched off" in FaceRegistration.FACE_OFF)
    }

    @Test
    fun r14_aProjectManagerAnywhere_readsTheServersSentence() {
        val pm = "A project manager approves and does not mark attendance or register faces, at any site."
        assertEquals(Enrolled.Refused("not_allowed", pm), FaceRegistration.answered(Reply.Answer(403, pm, mapOf("code" to "not_allowed"))))
        // No readable sentence: the app's own.
        assertEquals("You may not do this for this face. Ask HR.", FaceRegistration.refusal("not_allowed", "<html>Traceback</html>"))
    }

    @Test
    fun r15_noFacePartAndNoEngine() {
        assertEquals(Attendance.NO_FACE_PART, FaceRegistration.refusal("face_part_not_granted", "x"))
        assertEquals(Attendance.ENGINE_OFF, FaceRegistration.refusal("engine_off", "x"))
    }

    @Test
    fun theOneKeyOfASave() = assertEquals("m|W1", FaceRegistration.key("m", "W1"))

    @Test
    fun r12_nobodyRemovesAFace_aReplacedOrRemovedFaceIsSaidWithItsDateOnly() {
        // P159: `face_people` as the server sends it at 39177a27.
        val workers = listOf(
            mapOf("employee" to "W1", "employee_name" to "Worker One", "face_state" to "registered", "may_enrol" to true, "face_event" to "replaced", "face_event_at" to "2026-11-30 16:05:00"),
            mapOf("employee" to "W2", "employee_name" to "Worker Two", "face_state" to "registered", "may_enrol" to true, "face_event" to null, "face_event_at" to null),
        )
        val removed = listOf(
            mapOf("employee" to "W9", "employee_name" to "Worker Nine", "site" to "S1", "face_state" to "none", "face_event" to "removed", "code" to "employment_ended", "face_event_at" to "2026-11-28 09:00:00"),
            mapOf("employee" to "EMP-ME", "employee_name" to "Me", "face_event" to "removed", "face_event_at" to "2026-11-28 09:00:00"),
        )
        val people = FaceRegistration.people(workers)!! + FaceRegistration.removed(removed, me = "EMP-ME")
        assertEquals(listOf("face replaced on 30-Nov-26", "registered", "face removed on 28-Nov-26: the worker left the company"), people.map(FaceRegistration::stateWords))
        assertEquals("a removed face cannot be registered", false, people.last().mayEnrol)
        assertEquals("none when an older server sends no removed[]", emptyList<FacePerson>(), FaceRegistration.removed(null))
        assertEquals("A face cannot be removed by hand. It goes when the worker leaves the company.", FaceRegistration.refusal("no_manual_removal", null))
    }

    /** Drift check, 2 Dec: `agreement_outdated` (the worker accepted an older version; now version 4) says what to do. */
    @Test
    fun anOutdatedAgreementIsShownAndAcceptedAgain() {
        assertEquals(FaceRegistration.AGREEMENT_CHANGED, FaceRegistration.refusal("agreement_outdated", "Agreement version 3 is outdated."))
        assertTrue(FaceRegistration.agreementChanged("agreement_outdated"))
        assertFalse(FaceRegistration.agreementChanged("agreement_not_accepted"))
    }

    /** 5.9 (ead47fb): a request for another team's worker of one's department is flagged `other_team` and said so. */
    @Test
    fun reregistration_5_9_anotherTeamsWorkerIsFlaggedForThePm() {
        val flagged = FaceRegistration.answered(Reply.Answer(200, fields = mapOf("request" to "FRR-1", "state" to "Open", "other_team" to "true")))
        assertEquals(Enrolled.Done(false, null, otherTeam = true), flagged)
        assertFalse((FaceRegistration.answered(Reply.Answer(200, fields = mapOf("request" to "FRR-2", "state" to "Open"))) as Enrolled.Done).otherTeam)
        assertTrue(FaceRegistration.REREGISTRATION_ASKED_OTHER_TEAM.contains("The project manager is told"))
        // Another department: refused, the server's own words or the app's.
        assertTrue(FaceRegistration.answered(Reply.Answer(417, "This worker belongs to another department.", mapOf("code" to "other_department"))) is Enrolled.Refused)
    }

    /** S3: a re-registration of a worker without a registered face has its own sentence. */
    @Test
    fun reregistration_notRegistered_isSaidPlainly() {
        val refused = FaceRegistration.answered(Reply.Answer(417, "x", mapOf("code" to "not_registered"))) as Enrolled.Refused
        assertTrue(refused.sentence.startsWith("This worker has no registered face"))
    }

    /** S4 (NP-8, NM-1): who registered it and who asked for it, "Name (Role)"; never the user ID. */
    @Test
    fun s4_whoRegisteredAndWhoAsked() {
        val base = mapOf("employee" to "W1", "employee_name" to "Worker One", "site" to "S1", "registered_by" to "hr@example.com", "version" to 3, "may_decide" to true,
            "registered_at" to "2026-12-03 18:04:00", "requested_by" to "pm@example.com")
        val r = FaceRegistration.pending(listOf(base + mapOf("registered_by_name" to "Meena", "registered_by_role_word" to "HR Exec",
            "requested_by_name" to "Ravi", "requested_by_role_word" to "Project Manager")))!!.single()
        val at = Format.dayTime(java.time.LocalDateTime.of(2026, 12, 3, 18, 4))
        assertEquals("Registered by Meena (HR Exec), $at.", FaceRegistration.registeredWords(r))
        assertEquals("New photo asked for by Ravi (Project Manager).", FaceRegistration.requestedWords(r))
        val noWord = FaceRegistration.pending(listOf(base + mapOf("registered_by_name" to "Meena")))!!.single()
        assertEquals("Registered by Meena, $at.", FaceRegistration.registeredWords(noWord))
        val noName = FaceRegistration.pending(listOf(base + mapOf("registered_by_role_word" to "HR Exec")))!!.single()
        assertEquals("no name: today's words", "Registered $at.", FaceRegistration.registeredWords(noName))
        assertNull(FaceRegistration.requestedWords(noName))
        assertNull(FaceRegistration.registeredWords(noName.copy(registeredAt = null)))
        assertNull("a name that is not text: unreadable", FaceRegistration.pending(listOf(base + ("registered_by_name" to 4))))
        assertNull("a role word that is not text: unreadable", FaceRegistration.pending(listOf(base + ("requested_by_role_word" to true))))
    }

    @Test
    fun p290_theSiteByItsName() {
        val row = mapOf<String, Any?>("employee" to "EMP-PM", "site" to "qndsirq6it", "may_decide" to true, "replaces_a_face" to false, "kind" to "first")
        assertEquals("Site One", FaceRegistration.pending(listOf(row + ("site_label" to " Site One ")))!!.single().siteLabel)
        assertNull("no name sent: none (the screen never shows the ID)", FaceRegistration.pending(listOf(row))!!.single().siteLabel)
        assertNull("a name that is not text: unreadable", FaceRegistration.pending(listOf(row + ("site_label" to 7))))
    }

    @Test
    fun p290_whyARegistrationHasNoButtons() {
        val r = WaitingRegistration("EMP-PM", "Only Manager", "S1", "head@x", "v1", mayDecide = false, kind = "first")
        assertEquals("Another HR person must register this face again so that you can confirm it.", FaceRegistration.cannotDecide(r, "head@x"))
        assertEquals("You cannot decide this one.", FaceRegistration.cannotDecide(r, "pm@x"))
        assertEquals("You cannot decide this one.", FaceRegistration.cannotDecide(r.copy(registeredBy = null), null))
    }
}
