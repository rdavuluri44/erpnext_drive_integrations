package com.example.erp.core

import com.example.erp.core.Screen.ALERTS
import com.example.erp.core.Screen.CHAT
import com.example.erp.core.Screen.COCKPIT
import com.example.erp.core.Screen.DISPLAY
import com.example.erp.core.Screen.FACES
import com.example.erp.core.Screen.INBOX
import com.example.erp.core.Screen.MAIL
import com.example.erp.core.Screen.MORE
import com.example.erp.core.Screen.MY_ATTENDANCE
import com.example.erp.core.Screen.MY_HR
import com.example.erp.core.Screen.MY_TEAM
import com.example.erp.core.Screen.PHONE
import com.example.erp.core.Screen.TASKS
import com.example.erp.core.Screen.TRACE
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** One test per row of the path table in Access.kt. */
class AccessTest {
    private val all = AppSettings.MODULE_NAMES.toSet()
    private val base = setOf(COCKPIT, TASKS, INBOX, CHAT, MORE, ALERTS, DISPLAY, PHONE)

    private fun answer(vararg extra: Pair<String, Any?>): Map<String, Any?> = mapOf("user" to "a@example.com", *extra)
    private fun site(vararg flags: String) = mapOf("name" to "S1", "label" to "Site A") + flags.associateWith { true }
    private fun seen(answer: Map<String, Any?>, faceFiles: Boolean = false, modules: Set<String> = all) =
        Access.screens(Access.facts(answer), faceFiles, modules)

    @Test
    fun r1_staffSeeTheirAttendanceAndHr() =
        assertEquals(base + MY_ATTENDANCE + MY_HR, seen(answer("employee" to "E1", "check_in_sites" to listOf(site()))))

    @Test
    fun r2_aSupervisorMarksTheTeamAndNoLongerRegistersFaces() {
        // P159: supervisors and engineers mark; the site's HR Exec, the HR Head or the admin registers.
        val a = answer("employee" to "E1", "sites" to listOf(site("supervisor")))
        assertEquals(base + MY_HR + MY_TEAM, seen(a))
        assertEquals(base + MY_HR + MY_TEAM, seen(a, faceFiles = true))
        // A supervisor who is also the site's HR Exec registers there.
        assertEquals(base + MY_HR + MY_TEAM + FACES, seen(answer("employee" to "E1", "sites" to listOf(site("supervisor", "hr_exec", "may_register"))), faceFiles = true))
    }

    @Test
    fun r3_anEngineerToo() =
        assertEquals(base + MY_HR + MY_TEAM, seen(answer("employee" to "E1", "sites" to listOf(site("verifier"))), faceFiles = true))

    @Test
    fun r4_aProjectManagerNeitherMarksNorRegistersFaces() {
        // #218 c27242c1 (G1): a PM marks nobody and registers no face; they approve in Inbox.
        val a = answer("employee" to "E1", "sites" to listOf(site("approver")))
        assertEquals(base + MY_HR, seen(a))
        assertEquals("even if face files were on the phone", base + MY_HR, seen(a, faceFiles = true))
    }

    @Test
    fun r5_whoMayRegisterRegistersFacesWithTheFiles() {
        // P159: `sites[].may_register` decides, not the HR role: an HR Exec at their project's sites.
        val a = answer("employee" to "E1", "roles" to listOf("Employee", "HR User"), "sites" to listOf(site("hr_exec", "may_register")))
        assertEquals(base + MY_HR, seen(a))
        assertEquals(base + MY_HR + FACES, seen(a, faceFiles = true))
        assertEquals("HR without a site to register at", base + MY_HR, seen(answer("employee" to "E1", "roles" to listOf("HR Manager")), faceFiles = true))
    }

    @Test
    fun r6_anAdminSeesTheTeamFacesAndTheDataTrace() =
        assertEquals(base + MY_HR + MY_TEAM + FACES + TRACE, seen(answer("employee" to "E1", "manager" to true, "sites" to listOf(site("managed", "may_register"))), faceFiles = true))

    @Test
    fun r7_managementWithoutASiteRoleSeesTheFivePlacesOnly() =
        assertEquals(base, seen(answer("roles" to listOf("Management", "Employee"))))

    @Test
    fun r8_noEmployeeRecordMeansNoAttendanceAndNoHr() =
        assertEquals(base, seen(answer("check_in_sites" to listOf(site()))))

    @Test
    fun r9_mailOnlyWithAMailbox() {
        assertEquals(base + MAIL, seen(answer("has_mailbox" to true)))
        assertEquals("only a real true counts", base, seen(answer("has_mailbox" to "yes")))
        // b74: the addresses for the mail sign-in's own check; anything that is no address text is left out.
        assertEquals(listOf("office@example.com"), Access.facts(answer("mailboxes" to listOf("office@example.com", 7, "", null)))?.mailboxes)
        assertEquals(emptyList<String>(), Access.facts(answer("mailboxes" to "office@example.com"))?.mailboxes)
    }

    @Test
    fun r10_aSupervisorWithoutTheFaceFilesMarksByHandAndHasNoFacesScreen() {
        val got = seen(answer("employee" to "E1", "sites" to listOf(site("supervisor"))), faceFiles = false)
        assertEquals(true, MY_TEAM in got)
        assertEquals(false, FACES in got)
    }

    @Test
    fun r12_aProjectManagerAnywhereHasNoFaceWorkAnywhere() {
        // Ravi supervises site A and is the project manager of site B (MD, Q1, 1 Dec): no face work and no marking at A
        // either. The server now sends `supervisor` false for him everywhere; an older answer that still says true at A
        // changes nothing.
        val ravi = answer("employee" to "E1", "sites" to listOf(site("supervisor"), mapOf("name" to "S2", "label" to "Site B", "approver" to true)))
        assertEquals(base + MY_HR, seen(ravi, faceFiles = true))
        val asSent = answer("employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "supervisor" to false, "verifier" to false), mapOf("name" to "S2", "approver" to true)))
        assertEquals(base + MY_HR, seen(asSent, faceFiles = true))
        assertEquals(false, Access.faceWork(Access.facts(ravi)!!))
        // An engineer elsewhere, the same.
        val engineer = answer("employee" to "E1", "sites" to listOf(site("verifier"), mapOf("name" to "S2", "label" to "Site B", "approver" to true)))
        assertEquals(false, Access.faceWork(Access.facts(engineer)!!))
    }

    @Test
    fun r13_hrOrTheAdminWhoIsAlsoAProjectManager_hasNoFaceWorkEither() {
        // #218 c27242c1 (G1): "whatever other roles they hold, HR and admin included".
        val hr = answer("employee" to "E1", "roles" to listOf("HR Manager"), "sites" to listOf(site("approver")))
        assertEquals(base + MY_HR, seen(hr, faceFiles = true))
        // The admin keeps My team (HR and the admin move workers), but marks nobody there (TeamFacts.marks).
        val admin = answer("employee" to "E1", "manager" to true, "sites" to listOf(site("approver")))
        assertEquals(base + MY_HR + MY_TEAM + TRACE, seen(admin, faceFiles = true))
        // Since P158 the admin's sites say what the admin really is: an admin who is nobody's PM keeps face work.
        assertEquals(true, FACES in seen(answer("employee" to "E1", "manager" to true, "sites" to listOf(mapOf("name" to "S1", "managed" to true, "may_register" to true))), faceFiles = true))
    }

    @Test
    fun r5_hrAsTheServerSendsIt_theYesNoFieldHr() {
        // `bootstrap` at 39177a27 (P159, API.md "bootstrap"): the HR Head, no `roles`, no employee record, every enabled
        // site with `may_register`, no team role there.
        val site = mapOf("name" to "S1", "label" to "Site A", "supervisor" to false, "approver" to false, "verifier" to false, "managed" to false,
            "hr_exec" to false, "may_register" to true, "may_request_team" to true, "may_approve_team" to true, "departments" to emptyList<Any>())
        val server = mapOf("user" to "hr@example.com", "full_name" to "HR A", "employee" to null, "manager" to false, "hr" to true, "hr_head" to true,
            "sites" to listOf(site), "check_in_sites" to emptyList<Any>(), "contract" to "f146733e58b8")
        val facts = Access.facts(server)!!
        assertEquals(true, facts.hr)
        assertEquals(true, facts.hrHead)
        assertEquals(true, facts.registers)
        assertEquals(base + FACES, seen(server, faceFiles = true))
        assertEquals("hr false is no HR", false, Access.facts(server + ("hr" to false))!!.hr)
        // `hr` decides alone when it is there; `roles` only when it is not.
        assertEquals(false, Access.facts(server + mapOf("hr" to false, "roles" to listOf("HR Manager")))!!.hr)
        assertEquals(true, Access.facts(server - "hr" + ("roles" to listOf("HR Manager")))!!.hr)
    }

    @Test
    fun r15_faceWorkWithdrawn_wipesTheFacesOnThePhone() {
        assertEquals(true, Access.faceWithdrawn(Access.facts(answer("employee" to "E1", "sites" to listOf(site("approver"))))))
        assertEquals(true, Access.faceWithdrawn(Access.facts(answer("employee" to "E1", "hr" to true, "sites" to listOf(site("approver"))))))
        assertEquals(true, Access.faceWithdrawn(Access.facts(answer("employee" to "E1"))))
        assertEquals(false, Access.faceWithdrawn(Access.facts(answer("employee" to "E1", "sites" to listOf(site("supervisor"))))))
        // 6fb435cb: face files only for supervisors, engineers, HR Execs, the HR Head and the admin.
        assertEquals("an HR user who registers nowhere", true, Access.faceWithdrawn(Access.facts(answer("hr" to true))))
        assertEquals(false, Access.faceWithdrawn(Access.facts(answer("hr" to true, "hr_head" to true))))
        // M3: face work for an engineer alone and for the admin alone.
        assertEquals(true, Access.faceWork(Access.facts(answer("employee" to "E1", "sites" to listOf(site("verifier"))))!!))
        assertEquals(true, Access.faceWork(Access.facts(answer("manager" to true))!!))
        assertEquals(false, Access.faceWithdrawn(Access.facts(answer("hr" to true, "sites" to listOf(site("hr_exec", "may_register"))))))
        assertEquals("nobody known: nothing is wiped on a guess", false, Access.faceWithdrawn(null))
    }

    @Test
    fun r16_accessRequestsAlwaysForTheAdminAProjectManagerAndHr() {
        fun sees(vararg extra: Pair<String, Any?>) = Access.accessRequests(Access.facts(answer(*extra)))
        assertEquals("the admin", true, sees("manager" to true))
        assertEquals("a project manager", true, sees("employee" to "E1", "sites" to listOf(site("approver"))))
        assertEquals("the HR Head (b104: a recorded confirmer of a new phone)", true, sees("employee" to "E1", "hr" to true, "hr_head" to true))
        assertEquals("an HR Exec", true, sees("employee" to "E1", "hr" to true))
        assertEquals("staff", false, sees("employee" to "E1", "check_in_sites" to listOf(site())))
        assertEquals("a supervisor", false, sees("employee" to "E1", "sites" to listOf(site("supervisor"))))
        assertEquals("nobody known", false, Access.accessRequests(null))
    }

    @Test
    fun r17_phonesAndReceiversForTheAdminOnly() {
        fun sees(vararg extra: Pair<String, Any?>) = Access.adminLists(Access.facts(answer(*extra)))
        assertEquals("the admin", true, sees("manager" to true))
        assertEquals("a project manager", false, sees("employee" to "E1", "sites" to listOf(site("approver"))))
        assertEquals("the HR Head", false, sees("employee" to "E1", "hr" to true, "hr_head" to true))
        assertEquals("a supervisor", false, sees("employee" to "E1", "sites" to listOf(site("supervisor"))))
        assertEquals("nobody known", false, Access.adminLists(null))
    }

    @Test
    fun r18_attendanceExceptionsForTheAdminHrAndAProjectManager() {
        fun sees(vararg extra: Pair<String, Any?>) = Access.exceptions(Access.facts(answer(*extra)))
        assertEquals("the admin", true, sees("manager" to true))
        assertEquals("the HR Head", true, sees("employee" to "E1", "hr" to true, "hr_head" to true))
        assertEquals("an HR Exec", true, sees("employee" to "E1", "hr" to true))
        assertEquals("a project manager", true, sees("employee" to "E1", "sites" to listOf(site("approver"))))
        assertEquals("staff", false, sees("employee" to "E1", "check_in_sites" to listOf(site())))
        assertEquals("a supervisor", false, sees("employee" to "E1", "sites" to listOf(site("supervisor"))))
        assertEquals("an engineer", false, sees("employee" to "E1", "sites" to listOf(site("verifier"))))
        assertEquals("nobody known", false, Access.exceptions(null))
    }

    @Test
    fun r19_facesToCheckForAProjectManagerOnly() {
        fun sees(vararg extra: Pair<String, Any?>) = Access.faceChecks(Access.facts(answer(*extra)))
        assertEquals("a project manager", true, sees("employee" to "E1", "sites" to listOf(site("approver"))))
        assertEquals("the admin as such (P159)", false, sees("manager" to true))
        assertEquals("HR as such", false, sees("employee" to "E1", "hr" to true))
        // P290: the HR Head decides the first face of a site's only project manager; the server lists only that.
        assertEquals("the HR Head", true, sees("employee" to "E1", "hr" to true, "hr_head" to true))
        assertEquals("a supervisor", false, sees("employee" to "E1", "sites" to listOf(site("supervisor"))))
        assertEquals("an engineer", false, sees("employee" to "E1", "sites" to listOf(site("verifier"))))
        assertEquals("nobody known", false, Access.faceChecks(null))
    }

    @Test
    fun r20_teamsForWhoAsksForTeams() {
        fun sees(vararg extra: Pair<String, Any?>) = Access.teams(Access.facts(answer(*extra)))
        assertEquals("the site's HR Exec, the HR Head, the admin", true, sees("employee" to "E1", "sites" to listOf(site("may_request_team"))))
        assertEquals("a supervisor", false, sees("employee" to "E1", "sites" to listOf(site("supervisor"))))
        assertEquals("a project manager", false, sees("employee" to "E1", "sites" to listOf(site("approver"))))
        assertEquals("nobody known", false, Access.teams(null))
    }

    @Test
    fun r14_nobodyRemovesAFace() {
        // P159: `face_withdraw` is refused `no_manual_removal` for everyone; the app has no way to ask it.
        assertEquals("A face cannot be removed by hand. It goes when the worker leaves the company.", FaceRegistration.refusal("no_manual_removal", "x"))
    }

    @Test
    fun r11_aDamagedAnswerShowsOnlyThePhonesOwnScreens() {
        assertNull(Access.facts(mapOf("user" to "Guest", "manager" to true)))
        assertNull(Access.facts(emptyMap()))
        assertEquals(Access.PHONE_ONLY, Access.screens(null, faceFiles = true, modules = all))
        // Flags of the wrong kind are not taken as yes.
        assertEquals(base, seen(answer("manager" to "true", "sites" to listOf(mapOf("supervisor" to "1")), "roles" to "HR User")))
    }

    @Test
    fun aModuleSwitchedOffIsNotShownButThePhonesOwnScreensStay() {
        val a = answer("employee" to "E1", "check_in_sites" to listOf(site()), "sites" to listOf(site("supervisor")), "has_mailbox" to true)
        assertEquals(setOf(MORE, ALERTS, DISPLAY, PHONE, COCKPIT), seen(a, faceFiles = true, modules = setOf("cockpit")))
    }

    private val receiver = mapOf("module" to "number_receiver", "state" to "testing")
    private val boundary = mapOf("module" to "site_boundary", "site" to "SITE-A", "site_label" to "Site A", "expires_at" to "2026-12-06 18:00:00", "expires_in_s" to 3600)

    @Test
    fun g1_g2_g3_whatTheAdminGaveIsReadStrictly() {
        assertEquals(
            listOf(Grant.NumberReceiver("testing"), Grant.SiteBoundary("SITE-A", "Site A", java.time.LocalDateTime.of(2026, 12, 6, 18, 0), 3600L)),
            Access.granted(listOf(receiver, boundary)),
        )
        assertEquals(listOf(Grant.NumberReceiver("confirmed")), Access.granted(listOf(receiver + ("state" to "confirmed"))))
        assertEquals(emptyList<Grant>(), Access.granted(emptyList<Any>()))
        // A long count of seconds; no label: none, the rest stays.
        assertEquals(Grant.SiteBoundary("SITE-A", null, java.time.LocalDateTime.of(2026, 12, 6, 18, 0), 0L), Access.granted(listOf(boundary + ("expires_in_s" to 0L) + ("site_label" to null))).single())
        // G3: a module this app does not know yet is left out, never guessed.
        assertEquals(listOf(Grant.NumberReceiver("testing")), Access.granted(listOf(mapOf("module" to "drive_space", "x" to 1), receiver)))
    }

    @Test
    fun g4_aDamagedListIsEmptyAndNeverGranted() {
        val bad = listOf(
            receiver + ("state" to "on"), receiver - "state", receiver + ("state" to 1),
            boundary - "site", boundary + ("site" to " "), boundary + ("site" to "A\nB"), boundary + ("site_label" to 5),
            boundary - "expires_at", boundary + ("expires_at" to "tomorrow"), boundary - "expires_in_s",
            boundary + ("expires_in_s" to -1), boundary + ("expires_in_s" to 1.5), boundary + ("expires_in_s" to "3600"),
            mapOf("state" to "testing"), mapOf("module" to 7), "number_receiver",
        )
        for (one in bad) assertEquals(one.toString(), emptyList<Grant>(), Access.granted(listOf(receiver, one)))
        for (value in listOf(null, "[]", mapOf("module" to "number_receiver", "state" to "testing"), 1)) assertEquals(emptyList<Grant>(), Access.granted(value))
    }

    @Test
    fun r22_oneRecordOnlyForWhoTheServerNames() {
        assertEquals(true, Access.personalRecords(Access.facts(answer("answers_personal_records" to true))))
        for (no in listOf(false, null, "yes", "true", 1)) assertEquals("$no", false, Access.personalRecords(Access.facts(answer("answers_personal_records" to no))))
        // An older server does not send it; no role stands in for it, not even the HR Head's or the admin's.
        assertEquals(false, Access.personalRecords(Access.facts(answer("hr_head" to true, "hr" to true, "manager" to true))))
        assertEquals(false, Access.personalRecords(null))
    }

    @Test
    fun r23_mailboxesOnlyForWhoTheServerNames() {
        assertEquals(true, Access.decidesMailboxes(Access.facts(answer("decides_mailboxes" to true))))
        for (no in listOf(false, null, "yes", "true", 1)) assertEquals("$no", false, Access.decidesMailboxes(Access.facts(answer("decides_mailboxes" to no))))
        // An older server does not send it; no role stands in for it, not even the HR Head's or the admin's.
        assertEquals(false, Access.decidesMailboxes(Access.facts(answer("hr_head" to true, "hr" to true, "manager" to true, "answers_personal_records" to true))))
        assertEquals(false, Access.decidesMailboxes(null))
    }

    @Test
    fun r24_headsAndAdministratorsOnlyForWhoTheServerNames() {
        assertEquals(true, Access.choosesHeads(Access.facts(answer("chooses_heads" to true))))
        for (no in listOf(false, null, "yes", "true", 1)) assertEquals("$no", false, Access.choosesHeads(Access.facts(answer("chooses_heads" to no))))
        // An older server does not send it; no role stands in for it, the administrator's neither.
        assertEquals(false, Access.choosesHeads(Access.facts(answer("hr_head" to true, "hr" to true, "manager" to true, "decides_mailboxes" to true))))
        assertEquals(false, Access.choosesHeads(null))
    }

    @Test
    fun siteZonesForTheAdminAndTheProjectManagerOnly() {
        assertEquals(true, Access.zones(Facts(manager = true)))
        assertEquals(true, Access.zones(Facts(approves = true)))
        assertEquals(false, Access.zones(Facts(employee = true, checkIn = true, supervises = true, verifies = true, hr = true)))
        assertEquals(false, Access.zones(Facts()))
        // A stand-in sign-in (no facts yet): nothing.
        assertEquals(false, Access.zones(null))
    }
}
