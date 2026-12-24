package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Zones.kt; answers shaped as `site_zones` of our server PR S8 (P215). */
class ZonesTest {
    private val fields = mapOf(
        "ok" to "true", "site" to "SITE-A", "zone_approver" to "project_manager", "outside_zones" to "review",
        "zone_max_distance_km" to "30.0", "may_decide" to "true", "margin_m" to "10", "max_zones" to "8",
    )

    private fun zone(vararg more: Pair<String, Any?>): Map<String, Any?> = mapOf(
        "name" to "FSZ-1", "zone_label" to "Camp", "shape" to "Circle", "status" to "Proposed", "center_latitude" to 12.97,
        "center_longitude" to 77.59, "radius_m" to 150.0, "area_m2" to 70685.8, "points" to emptyList<Any>(), "proposed_by" to "pm@example.com",
        "proposed_by_name" to "Meena", "proposed_by_role_word" to "Project manager", "proposed_on" to "2026-12-10 09:00:00",
        "decided_by" to null, "decided_on" to null,
    ) + more

    private val now = LocalDateTime.of(2026, 12, 11, 10, 0)

    @Test
    fun z1TheZonesAnswer() {
        val read = Zones.site(fields, listOf(zone(), zone("name" to "FSZ-2", "zone_label" to "Plant", "shape" to "Polygon", "status" to "Approved", "points" to listOf(listOf(1, 2), listOf(3, 4), listOf(5, 6)))), listOf(listOf(12.9, 77.5)))!!
        assertEquals("SITE-A", read.site)
        assertEquals(2, read.zones.size)
        assertTrue(read.mayDecide)
        assertTrue(read.walked)
        assertEquals(8, read.maxZones)
        assertEquals(ZoneSettings(ZoneApprover.PROJECT_MANAGER, OutsideRule.REVIEW, BigDecimal("30.0")), read.settings)
        val camp = read.zones[0]
        assertTrue(camp.circle)
        assertEquals("Meena (Project manager)", camp.proposedBy)
        assertTrue(Zones.line(camp, now), Zones.line(camp, now).startsWith("Circle of 150 m around its centre\nProposed by Meena (Project manager), "))
        assertEquals("Walked, 3 points", Zones.line(read.zones[1], now).lines().first())
        assertFalse("no walked boundary", Zones.site(fields, emptyList<Any>())!!.walked)
        // Damaged: no list, a row without name, label or status, a number or a name that is not one, the flag not true/false.
        assertNull(Zones.site(fields, null))
        assertNull(Zones.site(fields, "x"))
        assertNull(Zones.site(fields, listOf(zone() - "name")))
        assertNull(Zones.site(fields, listOf(zone() - "zone_label")))
        assertNull(Zones.site(fields, listOf(zone() - "status")))
        assertNull(Zones.site(fields, listOf(zone("radius_m" to "wide"))))
        assertNull(Zones.site(fields, listOf(zone("proposed_by_name" to 7))))
        assertNull(Zones.site(fields, listOf(zone("proposed_on" to "yesterday"))))
        assertNull(Zones.site(fields + ("may_decide" to "perhaps"), emptyList<Any>()))
        assertNull(Zones.site(fields + ("zone_max_distance_km" to "far"), emptyList<Any>()))
        assertNull(Zones.site(fields - "site", emptyList<Any>()))
        assertNull(Zones.site(fields, emptyList<Any>(), "x"))
        assertEquals("a mail address is never a name", null, Zones.site(fields, listOf(zone("proposed_by_name" to "pm@example.com")))!!.zones.single().proposedBy)
    }

    /** 2026-12-24 10:15:00 at +05:30. */
    private fun approval(reason: String = " New camp opened ", offset: Long? = -3) =
        ZoneApproval("  Camp   north ", reason, 1_798_087_500_000, java.time.ZoneId.of("Asia/Kolkata"), offset)

    @Test
    fun z14OneFingerprintForANewZoneAndItsApproval() {
        assertEquals(
            "the name with its spaces joined, the reason trimmed, the time with its zone",
            listOf("label" to "Camp north", "reason" to "New camp opened", "signed_at" to "2026-12-24T10:15:00+05:30", "clock_offset_s" to -3L),
            approval().fields.toList(),
        )
        assertFalse("no difference known: left out, as in a signed decision", "clock_offset_s" in approval(offset = null).fields)
        // The question names all of it, the area before the approval, the whole reason last and never shortened.
        val long = "Line one\nline \"two\" " + "x".repeat(970)
        val asked = approval(long).question("Site A", 24_000.0).lines()
        assertEquals(listOf("Zone \"Camp north\" at Site A", "Area: About 2.4 hectares", "You approve it now."), asked.take(3))
        assertTrue(asked[3], asked[3].startsWith("Time: ") && asked[3].endsWith(Format.time(java.time.LocalTime.of(10, 15))) && Format.date(java.time.LocalDate.of(2026, 12, 24)) in asked[3])
        assertEquals("Why: $long", asked.drop(4).joinToString("\n"))
        // Only a server that says so takes such a signature; one that does not say: false, never unreadable.
        assertTrue(Zones.site(fields + ("approve_signed" to "true"), emptyList<Any>())!!.approveSigned)
        assertFalse(Zones.site(fields, emptyList<Any>())!!.approveSigned)
        assertFalse(Zones.site(fields + ("approve_signed" to "perhaps"), emptyList<Any>())!!.approveSigned)
    }

    @Test
    fun z15TheSentenceForAZoneOnlySavedByAPersonWhoMayApproveIt() {
        assertEquals("Saved. The zone is not in use yet. Approve it in the list of zones.", Zones.APPROVE_IT)
        for (yes in listOf("true", "1")) assertEquals(Zones.APPROVE_IT, Zones.approveIt("Proposed", yes))
        for (no in listOf("false", "0", null, "", "perhaps")) assertNull("$no", Zones.approveIt("Proposed", no))
        for (state in listOf("Approved", "Rejected", "Retired", "Other", null)) assertNull("$state", Zones.approveIt(state, "true"))
        assertEquals("the circle's words stay", "Saved. The zone waits for approval.", Zones.answered(mapOf("status" to "Proposed", "may_decide" to "true")))
    }

    @Test
    fun z2AZonesState() {
        assertEquals(ZoneState.PROPOSED to Tone.WAITING, ZoneState.of("Proposed").let { it to it.tone })
        assertEquals("In use", ZoneState.of("Approved").word)
        assertEquals("Declined", ZoneState.of("Rejected").word)
        assertEquals("No longer used", ZoneState.of("Retired").word)
        assertEquals(ZoneState.UNKNOWN, ZoneState.of("Paused"))
        assertEquals(ZoneState.UNKNOWN, ZoneState.of(null))
    }

    @Test
    fun z3TheStepsFollowMayDecideAndTheState() {
        val read = Zones.site(fields, listOf(zone()))!!.zones.single()
        assertEquals(listOf(ZoneStep.APPROVE, ZoneStep.DECLINE, ZoneStep.RETIRE), Zones.steps(read, true))
        assertEquals(listOf(ZoneStep.RETIRE), Zones.steps(read.copy(state = ZoneState.APPROVED), true))
        assertEquals(emptyList<ZoneStep>(), Zones.steps(read, false))
        for (state in listOf(ZoneState.REJECTED, ZoneState.RETIRED, ZoneState.UNKNOWN)) assertEquals(state.name, emptyList<ZoneStep>(), Zones.steps(read.copy(state = state), true))
    }

    @Test
    fun z4TheSettingsInWords() {
        assertEquals(
            listOf("Who approves a new zone: Project manager", "A check-in outside every zone: kept, and the approver checks it", "A zone may be up to 30 km from the site"),
            Zones.settingsLines(ZoneSettings(ZoneApprover.PROJECT_MANAGER, OutsideRule.REVIEW, BigDecimal("30.0"))),
        )
        assertEquals(
            listOf("Who approves a new zone: Not known", "A check-in outside every zone: Not known", "A zone may be up to Not known from the site"),
            Zones.settingsLines(ZoneSettings(null, null, null)),
        )
        assertEquals("refused", Zones.outsideWords(OutsideRule.REFUSE))
        assertEquals(ZoneApprover.ADMIN, Zones.site(fields + ("zone_approver" to "admin"), emptyList<Any>())!!.settings.approver)
    }

    @Test
    fun z5OnlyChangedSettingsAreSent() {
        val now = ZoneSettings(ZoneApprover.PROJECT_MANAGER, OutsideRule.REFUSE, BigDecimal("30.0"))
        val why = "Camp opened"
        assertNull("nothing changed", Zones.settingsArgs("SITE-A", now, ZoneApprover.PROJECT_MANAGER, OutsideRule.REFUSE, "30", why))
        assertEquals(mapOf("site" to "SITE-A", "outside_zones" to "review", "reason" to why), Zones.settingsArgs("SITE-A", now, ZoneApprover.PROJECT_MANAGER, OutsideRule.REVIEW, "30", why))
        assertEquals(mapOf("site" to "SITE-A", "zone_approver" to "admin", "zone_max_distance_km" to "12.5", "reason" to why), Zones.settingsArgs("SITE-A", now, ZoneApprover.ADMIN, OutsideRule.REFUSE, " 12.5 ", " $why "))
        for (bad in listOf("0", "201", "1,5", "ten", "-3", "1.234")) assertNull(bad, Zones.settingsArgs("SITE-A", now, ZoneApprover.ADMIN, null, bad, why))
        assertEquals(BigDecimal("200"), Zones.kmTyped("200"))
        assertEquals(BigDecimal("1"), Zones.kmTyped("1"))
        assertEquals(
            "Change the zone settings of Site A: who approves: Admin, outside every zone: keep for review, up to 12.5 km",
            Zones.settingsQuestion("Site A", mapOf("zone_approver" to "admin", "outside_zones" to "review", "zone_max_distance_km" to "12.5")),
        )
    }

    @Test
    fun z6ACircleToSend() {
        assertEquals(
            mapOf("site" to "SITE-A", "label" to "North camp", "latitude" to "12.971599", "longitude" to "77.594566", "radius_m" to "150"),
            Zones.circleArgs("SITE-A", "  North   camp ", " 12.971599", "77.594566 ", "150"),
        )
        assertEquals("Give the zone a name.", Zones.circleProblem(" ", "12", "77", "150"))
        assertEquals("The name may have at most 60 letters.", Zones.circleProblem("x".repeat(61), "12", "77", "150"))
        assertTrue(Zones.circleProblem("Camp", "91", "77", "150")!!.contains("latitude"))
        assertTrue(Zones.circleProblem("Camp", "12,5", "77", "150")!!.contains("latitude"))
        assertTrue(Zones.circleProblem("Camp", "12", "181", "150")!!.contains("longitude"))
        assertEquals("Type the radius in whole metres.", Zones.circleProblem("Camp", "12", "77", "15.5"))
        assertEquals("Type the radius in whole metres.", Zones.circleProblem("Camp", "12", "77", "0"))
        assertNull(Zones.circleArgs("SITE-A", "Camp", "12", "77", "x"))
        assertNull(Zones.circleProblem("Camp", "-12.5", "-77.25", "40"))
        assertEquals("12.971599", Zones.typed(12.97159912))
        assertEquals("77.5", Zones.typed(77.5))
    }

    @Test
    fun z7EachRefusalItsSentence() {
        for (code in listOf(
            "not_allowed", "setting_invalid", "site_unknown", "circle_invalid", "area_too_small", "area_too_large", "zone_label_invalid",
            "zone_label_taken", "zone_limit_reached", "zone_too_far", "site_point_missing", "zone_unknown", "zone_not_open", "decision_invalid",
            "reason_needed", "phone_only", "no_check_in", "away_today", "key_suspended", "send_only", "query_too_short", "token_not_open", "token_already_open",
        )) assertTrue(code, Zones.refusal(code)!!.endsWith("."))
        assertEquals("This site already has a zone with this name. Choose another name.", Zones.refusal("zone_label_taken"))
        assertEquals("This drawing is larger than the limit set now. Ask for a smaller one, or raise the limit in the settings.", Zones.refusal("drawn_too_large"))
        assertNull(Zones.refusal("something_new"))
        assertNull(Zones.refusal(null))
        assertTrue(Zones.stale("zone_not_open"))
        assertFalse(Zones.stale("zone_label_taken"))
    }

    @Test
    fun z8TheInvitations() {
        val row = mapOf(
            "name" to "FSBT-1", "site" to "SITE-A", "site_label" to "Site A", "issued_to" to "w@example.com", "issued_to_name" to "Ravi",
            "issued_to_role_word" to "Supervisor", "issued_by" to "admin@example.com", "issued_by_name" to "Asha", "issued_by_role_word" to "Admin",
            "expires_at" to "2026-12-12 10:00:00",
        )
        val read = Zones.invitations(listOf(row))!!.single()
        assertEquals(WalkInvitation("FSBT-1", "SITE-A", "Site A", "Ravi (Supervisor)", "Asha (Admin)", LocalDateTime.of(2026, 12, 12, 10, 0)), read)
        assertTrue(Zones.invitationLine(read, now).startsWith("Open until "))
        assertTrue(Zones.invitationLine(read, now).endsWith("Invited by Asha (Admin)"))
        assertEquals("no name: never the mail address", "Name not known", Zones.invitations(listOf(row - "issued_to_name"))!!.single().to)
        assertNull(Zones.invitations(null))
        assertNull(Zones.invitations(listOf(row - "name")))
        assertNull(Zones.invitations(listOf(row - "expires_at")))
        assertNull(Zones.invitations(listOf(row + ("issued_to_name" to 3))))
        assertEquals(emptyList<WalkInvitation>(), Zones.invitations(emptyList<Any>()))
    }

    @Test
    fun z9ThePeopleSearch() {
        assertNull(Zones.query(" a "))
        assertEquals("ra vi", Zones.query("  ra   vi "))
        assertEquals(mapOf("query" to "ra", "site" to "SITE-A"), Zones.peopleArgs("ra", "SITE-A"))
        val found = Zones.people(listOf(mapOf("user" to "w@example.com", "name" to "Ravi", "role_word" to "Supervisor"), mapOf("user" to "x@example.com", "name" to null, "role_word" to null)), "true")!!
        assertEquals(listOf(Invitee("w@example.com", "Ravi (Supervisor)"), Invitee("x@example.com", "Name not known")), found.people)
        assertTrue(found.more)
        assertFalse(Zones.people(emptyList<Any>(), "false")!!.more)
        assertNull(Zones.people(listOf(mapOf("name" to "Ravi")), "false"))
        assertNull(Zones.people(listOf(mapOf("user" to "w@example.com", "name" to 4)), "false"))
        assertNull(Zones.people(null, "false"))
        assertNull(Zones.people(emptyList<Any>(), "maybe"))
        // Same name and role, told apart by the department (null: the role word alone).
        val two = Zones.people(listOf(
            mapOf("user" to "a@example.com", "name" to "Ravi", "role_word" to "Supervisor", "department" to "Civil"),
            mapOf("user" to "b@example.com", "name" to "Ravi", "role_word" to "Supervisor", "department" to null),
            mapOf("user" to "c@example.com", "name" to "Ravi", "role_word" to null, "department" to "Plant"),
        ), "false")!!
        assertEquals(listOf("Ravi (Supervisor, Civil)", "Ravi (Supervisor)", "Ravi (Plant)"), two.people.map { it.shown })
        assertNull(Zones.people(listOf(mapOf("user" to "a@example.com", "name" to "Ravi", "department" to 3)), "false"))
        assertEquals(mapOf("site" to "SITE-A", "user" to "w@example.com"), Zones.inviteArgs("SITE-A", found.people[0]))
    }

    @Test
    fun z11AServerWithZonesByItsContract() {
        for (zones in listOf("dc161e3d7a9a", "5e492f859333", "89bdaff6678a", "d0428a2c64e4", "669353f820fe", "ec963aa6c1ef", "2fcbbe845df8", "11477f79132f")) assertTrue(zones, Zones.zonesServer(zones))
        // Known, older: no zones. Unknown or missing: may be newer, so strict.
        for (older in listOf("3b1c4c8c58ca", "ca5cbfaaff58", "c41365d957e6", "0290a0959b72", "2f46d81a615b", "af73aa097477", "08feda27490c", "1e27474ad5a5")) assertFalse(older, Zones.zonesServer(older))
        assertTrue(Zones.zonesServer("000000000000"))
        assertTrue(Zones.zonesServer(null))
        assertTrue(SignIn.KNOWN_CONTRACTS.containsAll(Zones.ZONE_CONTRACTS))
        // b111: P238 (approval_document, approval_amend) on the owner's main carries the zones.
        assertTrue(Zones.zonesServer("b584ec7f6d4e") && "b584ec7f6d4e" in Zones.ZONE_CONTRACTS)
        // b118 (14 Dec 2026): the owner's main after #364, #360 and #362 carries the zones (known, so the list decides).
        for (main in listOf("3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d", "a3beb9083b9d")) assertTrue(main, Zones.zonesServer(main) && main in Zones.ZONE_CONTRACTS && main in SignIn.KNOWN_CONTRACTS)
    }

    @Test
    fun z12ACircleCentreFromThePhoneOnlyWhenCloseEnough() {
        assertNull(Zones.centreTooRough(6.0))
        assertNull(Zones.centreTooRough(20.0))
        assertEquals(
            "This phone's place is only known within 35 m, not close enough for a centre (20 m). Wait for a better signal outdoors, or type the centre.",
            Zones.centreTooRough(35.4),
        )
    }

    @Test
    fun z10AStepsWords() {
        val camp = Zones.site(fields, listOf(zone()))!!.zones.single()
        assertEquals(mapOf("zone" to "FSZ-1", "decision" to "reject", "reason" to "Too far away"), Zones.stepArgs(ZoneStep.DECLINE, camp, " Too far away "))
        assertEquals(Zones.RETIRE, Zones.method(ZoneStep.RETIRE))
        assertEquals(Zones.DECIDE, Zones.method(ZoneStep.DECLINE))
        assertEquals("Decline the zone \"Camp\" at Site A", Zones.stepQuestion(ZoneStep.DECLINE, camp, "Site A"))
        assertEquals("Saved. The zone is in use now.", Zones.answered(mapOf("status" to "Approved")))
        assertEquals("Saved. The zone waits for approval.", Zones.answered(mapOf("status" to "Proposed")))
        assertNull(Zones.answered(emptyMap()))
    }

    @Test
    fun z13AStepsReason() {
        val camp = Zones.site(fields, listOf(zone()))!!.zones.single()
        // Sent as `reason` (never `remarks`), trimmed, for approve, decline and stop using.
        assertEquals(mapOf("zone" to "FSZ-1", "decision" to "approve", "reason" to "Checked on the map"), Zones.stepArgs(ZoneStep.APPROVE, camp, "  Checked on the map "))
        assertEquals(mapOf("zone" to "FSZ-1", "reason" to "Camp closed"), Zones.stepArgs(ZoneStep.RETIRE, camp, "Camp closed"))
        // Too short (spaces and invisible characters do not count), blank, or too long: never sent; the problem in words.
        for (bad in listOf("", " ", "abcd", "a b c d", "\u200B\u200B\u200B\u200B\u200B", "x".repeat(1001))) {
            assertNull(bad, Zones.stepArgs(ZoneStep.APPROVE, camp, bad))
            assertNull(bad, Zones.settingsArgs("SITE-A", ZoneSettings(ZoneApprover.ADMIN, OutsideRule.REFUSE, BigDecimal.TEN), ZoneApprover.PROJECT_MANAGER, null, "", bad))
        }
        assertEquals(Presence.REASON_SHORT, Presence.reasonProblem("abcd"))
        assertEquals(mapOf("zone" to "FSZ-1", "decision" to "approve", "reason" to "x".repeat(1000)), Zones.stepArgs(ZoneStep.APPROVE, camp, "x".repeat(1000)))
        // A circle's reason is optional: blank is none; typed too short, not sent.
        assertEquals("Camp opened", Zones.circleArgs("SITE-A", "Camp", "12", "77", "150", " Camp opened ")!!["reason"])
        assertFalse(Zones.circleArgs("SITE-A", "Camp", "12", "77", "150", "  ")!!.containsKey("reason"))
        assertNull(Zones.circleArgs("SITE-A", "Camp", "12", "77", "150", "ok"))
        assertEquals(Presence.REASON_SHORT, Zones.circleProblem("Camp", "12", "77", "150", "ok"))
        // The key-phone rule's codes, in the words of the other signed decisions.
        assertEquals(Presence.REASON_SHORT, Zones.refusal("reason_needed"))
        assertEquals("Decide this on your key phone.", Zones.refusal("phone_only"))
        for (code in listOf("no_check_in", "away_today", "key_suspended")) assertEquals(code, Presence.refusal(code), Zones.refusal(code))
        assertNull("a code that is gone", Zones.refusal("remarks_too_long"))
    }
}
