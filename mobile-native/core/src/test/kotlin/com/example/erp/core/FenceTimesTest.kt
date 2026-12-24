package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in FenceTimes.kt, named by the row; answers shaped as the owner's `fence_times.py` makes them. */
class FenceTimesTest {
    private val contract = FenceTimes.CONTRACTS.first()
    private val on = AppSettings.parse(mapOf("fence_times" to "yes")).settings
    private val zone: ZoneId = ZoneOffset.ofHoursMinutes(5, 30)
    private val day = SiteShift("Day", "Day", "09:00", "18:00", null)
    private val night = SiteShift("Night", "Night", "21:00", "06:00", null)

    private fun site(name: String = "SITE-A", lat: Double? = 12.9, lon: Double? = 77.6, radius: Double? = 150.0, shifts: List<SiteShift> = listOf(day)) =
        CheckInSite(name, "Site A", Fence(lat, lon, radius, 50.0), shifts, null, true)

    private fun plan(vararg sites: CheckInSite = arrayOf(site()), settings: AppSettings = on) = FenceTimes.plan("me@example.com", contract, settings, sites.toList(), 60, true)

    private fun ms(text: String) = LocalDateTime.parse(text).atZone(zone).toInstant().toEpochMilli()

    @Test
    fun f1_aPlanOnlyWhenTheServerTakesItItIsOnAndASiteHasACircleAndAShift() {
        val plan = plan()
        assertNotNull(plan)
        assertEquals(listOf("SITE-A"), plan!!.sites.map { it.name })
        assertEquals(30, plan.marginMinutes)
        assertEquals(45, plan.keepDays)
        assertEquals(60L, plan.offsetS)
        assertNull("switched off", plan(settings = AppSettings.DEFAULTS))
        assertNull("an older server", FenceTimes.plan("me@example.com", "ca1b57b0b8a3", on, listOf(site()), 0, true))
        assertNull("nobody", FenceTimes.plan(null, contract, on, listOf(site()), 0, true))
        assertNull("no sites", FenceTimes.plan("me@example.com", contract, on, null, 0, true))
        assertNull("the start answer says no (agreement version 6 not accepted)", FenceTimes.plan("me@example.com", contract, on, listOf(site()), 0, false))
        for (bad in listOf(site(lat = null), site(lon = null), site(radius = 0.0), site(radius = null), site(lat = 91.0), site(shifts = emptyList()),
            site(shifts = listOf(SiteShift("X", null, "late", "18:00", null))))) assertNull(bad.toString(), plan(bad))
        // Only the usable sites are watched.
        assertEquals(listOf("SITE-B"), plan(site(radius = 0.0), site("SITE-B"))!!.sites.map { it.name })
    }

    @Test
    fun f2_theShiftWindowWithItsMargin() {
        val shifts = listOf(LocalTime.of(9, 0) to LocalTime.of(18, 0))
        fun at(h: Int, m: Int = 0) = FenceTimes.inShift(LocalDateTime.of(2026, 12, 17, h, m), shifts, 30)
        assertTrue(at(8, 30) && at(12) && at(18, 30))
        assertFalse(at(8, 29) || at(18, 31) || at(3))
        val nights = listOf(LocalTime.of(21, 0) to LocalTime.of(6, 0))
        fun n(h: Int, m: Int = 0) = FenceTimes.inShift(LocalDateTime.of(2026, 12, 17, h, m), nights, 30)
        assertTrue(n(20, 30) && n(23) && n(2) && n(6, 30))
        assertFalse(n(20, 29) || n(6, 31) || n(12))
        assertFalse(FenceTimes.inShift(LocalDateTime.of(2026, 12, 17, 8, 59), shifts, 0))
        assertFalse(FenceTimes.inShift(LocalDateTime.of(2026, 12, 17, 8, 59), shifts, -5))
    }

    @Test
    fun f3_anEventOnlyForAWatchedSiteInsideItsWindowOnTheCorrectedClock() {
        val plan = plan()!!
        val kept = FenceTimes.event(plan, "SITE-A", true, ms("2026-12-17T08:29:30"), zone, 18.4f, "fence-0000000000000001", 1L)
        assertNotNull("08:29:30 plus the 60 s difference is 08:30:30, inside the margin", kept)
        assertEquals("2026-12-17T08:29:30+05:30", kept!!.at)
        assertNull(FenceTimes.event(plan, "SITE-A", true, ms("2026-12-17T08:28:00"), zone, 18.4f, "fence-x", 1L))
        assertNull("a made-up location", FenceTimes.event(plan, "SITE-A", true, ms("2026-12-17T12:00:00"), zone, 18.4f, "fence-x", 1L, mock = true))
        assertNull("not a watched site", FenceTimes.event(plan, "SITE-B", true, ms("2026-12-17T12:00:00"), zone, 18.4f, "fence-x", 1L))
        assertNull("the night is outside the day shift", FenceTimes.event(plan, "SITE-A", false, ms("2026-12-17T23:00:00"), zone, null, "fence-x", 1L))
    }

    @Test
    fun f4_exactlyWhatIsSentAndNeverAPosition() {
        val event = FenceTimes.event(plan()!!, "SITE-A", false, ms("2026-12-17T12:00:00"), zone, 18.44f, "fence-0000000000000002", 5L)!!
        assertEquals(
            mapOf("site" to "SITE-A", "kind" to "left", "at" to "2026-12-17T12:00:00+05:30", "clock_offset_s" to "60", "accuracy_m" to "18.4", "request_id" to "fence-0000000000000002", "mock" to "0"),
            FenceTimes.args(event),
        )
        val unknown = FenceTimes.event(plan()!!, "SITE-A", true, ms("2026-12-17T12:00:00"), zone, Float.NaN, "fence-3", 5L)!!
        assertNull(FenceTimes.args(unknown)["accuracy_m"])
        assertNull(FenceTimes.args(FenceTimes.event(plan()!!, "SITE-A", true, ms("2026-12-17T12:00:00"), zone, -1f, "fence-4", 5L)!!)["accuracy_m"])
        assertFalse(FenceTimes.args(event).keys.any { it in setOf("latitude", "longitude", "location") })
        assertEquals("0", FenceTimes.args(event)["mock"])
    }

    @Test
    fun f5_whatAnAnswerMeansForTheKeptEvent() {
        fun answer(status: Int, code: String? = null) = Reply.Answer(status, fields = if (code == null) emptyMap() else mapOf("code" to code))
        assertEquals(FenceTimes.Step.DONE, FenceTimes.step(answer(200)))
        for (code in listOf("outside_shift", "fence_times_off", "not_your_site", "too_old_to_save", "request_id_mismatch")) assertEquals(code, FenceTimes.Step.DONE, FenceTimes.step(answer(417, code)))
        for (code in listOf("send_token_invalid", "phone_only", "key_suspended")) assertEquals(code, FenceTimes.Step.TOKEN_ENDED, FenceTimes.step(answer(403, code)))
        assertEquals(FenceTimes.Step.TOKEN_ENDED, FenceTimes.step(answer(401)))
        for (reply in listOf(answer(429), answer(502), answer(417, "in_progress"), answer(417, "key_check_unavailable"), answer(404), Reply.NoConnection("no signal"), Reply.Unsafe("pin"))) {
            assertEquals(reply.toString(), FenceTimes.Step.KEEP, FenceTimes.step(reply))
        }
    }

    @Test
    fun f6_pastTheLateSaveDaysItGoesUnsent() {
        val event = FenceTimes.Event("fence-1", "me@example.com", "SITE-A", true, "2026-12-17T08:45+05:30", 0, null, 0)
        assertFalse(FenceTimes.tooOld(event, 7 * 86_400_000L, 7))
        assertTrue(FenceTimes.tooOld(event, 7 * 86_400_000L + 1, 7))
    }

    @Test
    fun f7_theKeptListHoldsEachIdOnceAndDropsTheOldestPastItsSize() {
        fun e(i: Int) = FenceTimes.Event("fence-$i", "me@example.com", "SITE-A", true, "x", 0, null, i.toLong())
        var kept = emptyList<FenceTimes.Event>()
        for (i in 1..FenceTimes.MOST_KEPT + 5) kept = FenceTimes.add(kept, e(i))
        assertEquals(FenceTimes.MOST_KEPT, kept.size)
        assertEquals("fence-6", kept.first().id)
        assertEquals(kept, FenceTimes.add(kept, e(FenceTimes.MOST_KEPT + 5)))
    }

    @Test
    fun f8_whatThisPhoneSays() {
        assertEquals(FenceTimes.State.ON, FenceTimes.state(allowed = true, canKeep = true, playServices = true))
        assertEquals(FenceTimes.State.NOT_ALLOWED, FenceTimes.state(allowed = false, canKeep = true, playServices = true))
        assertEquals(FenceTimes.State.CANNOT_KEEP, FenceTimes.state(allowed = true, canKeep = false, playServices = true))
        assertEquals(FenceTimes.State.NO_PLAY_SERVICES, FenceTimes.state(allowed = true, canKeep = true, playServices = false))
        for (state in FenceTimes.State.entries) if (state != FenceTimes.State.ON) assertTrue(state.line, "nothing is noted" in state.line)
        val words = FenceTimes.explanation(30, 45).joinToString(" ")
        assertTrue("30 minutes" in words && "45 days" in words && "Allow all the time" in words && "never noted" in words)
    }

    @Test
    fun f9_theClaimsDaysSkipOwnCheckInsThatStand() {
        val today = LocalDate.of(2026, 12, 17)
        fun entry(day: Int, state: String) = OwnEntry("FAE-$day", "SITE-A", "Day", LocalDate.of(2026, 12, day), state)
        val days = FenceTimes.claimDays(today, listOf(entry(17, "Submitted"), entry(15, "Rejected"), entry(14, "Approved")), 45)
        assertEquals(listOf(16, 15, 13, 12, 11), days.map { it.dayOfMonth })
        assertEquals(listOf(17, 16), FenceTimes.claimDays(today, null, 1).map { it.dayOfMonth })
    }

    @Test
    fun f10_theReason() {
        assertNull(FenceTimes.reasonProblem("  phone was\n off "))
        assertEquals("phone was off", FenceTimes.joined("  phone was\n off "))
        assertNotNull(FenceTimes.reasonProblem(" a  b "))
        assertNotNull(FenceTimes.reasonProblem("x".repeat(1001)))
        assertEquals(mapOf("day" to "2026-12-16", "reason" to "phone was off", "request_id" to "claim-1"), FenceTimes.claimArgs(LocalDate.of(2026, 12, 16), " phone  was off ", "claim-1"))
    }

    @Test
    fun f11_theClaimsAnswerInWords() {
        val seen = FenceTimes.seen(listOf(
            mapOf("site" to "SITE-A", "site_label" to "Site A", "kind" to "Entered", "at" to "2026-12-16 07:52:00", "accuracy_m" to 12.0),
            mapOf("site" to "SITE-A", "site_label" to null, "kind" to "Left", "at" to "2026-12-16 18:40:00", "accuracy_m" to null),
        ))!!
        assertEquals(listOf("Your phone noted on that day:", "Entered Site A at 07:52.", "Left SITE-A at 18:40."), FenceTimes.seenLines(seen))
        assertEquals(listOf("Your phone noted no entry or exit at your site on that day."), FenceTimes.seenLines(emptyList()))
        assertNull(FenceTimes.seen(listOf(mapOf("kind" to "Inside", "at" to "2026-12-16 07:52:00", "site" to "S"))))
        assertNull(FenceTimes.seen("not a list"))
        assertEquals("You checked in on that day. Ask your approver to correct it instead.", FenceTimes.refusal("checked_in_that_day"))
        assertNull(FenceTimes.refusal("something_new"))
    }

    @Test
    fun theContractIsKnownWhereverTheAppAsksIt() {
        for ((name, known) in listOf(
            "SignIn" to SignIn.KNOWN_CONTRACTS, "AdminPhone" to AdminPhone.ADMIN_CONTRACTS, "BoundaryWalk" to BoundaryWalk.SEQ_CONTRACTS,
            "Zones" to Zones.ZONE_CONTRACTS, "LeaveSend" to LeaveSend.CONTRACTS, "HrWrites" to HrWrites.CONTRACTS,
        )) assertTrue(name, contract in known)
    }
}
