package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in OfflineCopies.kt (OC rows). The app's store is tested in KeptCopiesTest. */
class OfflineCopiesTest {
    private val good = Reply.Answer(200, fields = mapOf("ok" to "true", "today" to "2026-12-06", "server_now" to "2026-12-06 10:42:00"))
    private val copy = Copy(1_000L, mapOf("ok" to "true", "today" to "2026-12-05", "server_now" to "2026-12-05 09:00:00", "server_now_utc" to "2026-12-05T03:30:00+00:00"))

    @Test
    fun oc1_aGoodAnswerOfAListedCallIsKept() {
        for (method in listOf(Tasks.MINE, Tasks.BOARD, Tasks.PEOPLE, Tasks.TASK, Approvals.WAITING, Approvals.ENTRY, Cockpit.CARDS, SignIn.BOOTSTRAP, HrRead.BALANCES, HrRead.REQUESTS, HrRead.HOLIDAYS, Sessions.LIST)) {
            assertTrue(method, OfflineCopies.keeps(method, emptyMap()))
        }
        assertEquals(good.fields, OfflineCopies.keepable(good))
        assertEquals(emptyMap<String, String?>(), OfflineCopies.keepable(Reply.Answer(204)))
        // Not a listed call: never kept, whatever it answered.
        assertFalse(OfflineCopies.keeps(Tasks.ACT, emptyMap()))
        assertFalse(OfflineCopies.keeps("erpnext_drive_integrations.custom_hr.api.anything_else", emptyMap()))
        // Whose personal record is asked for, and why: read live, never kept.
        assertFalse(OfflineCopies.keeps(PersonalRecords.LIST, emptyMap()))
    }

    @Test
    fun oc2_aRefusalAFailureOrNoConnectionIsNotKept() {
        for (reply in listOf(Reply.Answer(401), Reply.Answer(403, fields = mapOf("code" to "not_allowed")), Reply.Answer(404), Reply.Answer(500), Reply.Answer(502), Reply.NoConnection("no route"), Reply.NoConnection("timeout", sent = true))) {
            assertNull(reply.toString(), OfflineCopies.keepable(reply))
        }
        // An answer the screen could not read, or part of a read, is never written: the app's batch writes only a whole,
        // good read (KeptCopiesTest, OfflineReads.read's `good`).
    }

    @Test
    fun oc3_withoutAConnectionTheKeptCopyIsShownWithItsTime() {
        val (shown, at) = OfflineCopies.answer(Reply.NoConnection("no route"), copy, hidden = false)
        assertEquals(1_000L, at)
        assertEquals(200, (shown as Reply.Answer).status)
        assertEquals("2026-12-05", shown.fields["today"])
        val now = LocalDateTime.of(2026, 12, 6, 12, 0)
        assertEquals("No connection. Shown as of today, 10:42.", OfflineCopies.line(LocalDateTime.of(2026, 12, 6, 10, 42), now))
        assertEquals("No connection. Shown as of yesterday, 17:02.", OfflineCopies.line(LocalDateTime.of(2026, 12, 5, 17, 2), now))
        assertEquals("No connection. Shown as of 03-Dec, 08:57.", OfflineCopies.line(LocalDateTime.of(2026, 12, 3, 8, 57), now))
        // An Inbox row from the copy while HR's part of the live list could not be read: the line says that instead.
        assertEquals(
            "Check-ins waiting for HR could not be read. Shown as of today, 10:42.",
            OfflineCopies.line(LocalDateTime.of(2026, 12, 6, 10, 42), now, OfflineCopies.Why.HR_NOT_READ),
        )
        // No copy: the no-connection answer itself, never an empty list.
        val none = Reply.NoConnection("no route")
        assertEquals(none to null, OfflineCopies.answer(none, null, hidden = false))
        // A live answer: the live answer, and no time.
        assertEquals(good to null, OfflineCopies.answer(good, copy, hidden = false))
        // Refused as not safe: the live answer, never the kept copy (that is no "no connection").
        val unsafe = Reply.Unsafe("SSLHandshakeException")
        assertEquals(unsafe to null, OfflineCopies.answer(unsafe, copy, hidden = false))
    }

    @Test
    fun oc4_aRefusalIsNeverAnsweredWithTheCopy() {
        for (refusal in listOf(Reply.Answer(401), Reply.Answer(403, fields = mapOf("code" to "not_allowed")), Reply.Answer(403, fields = mapOf("code" to "no_access")), Reply.Answer(500), Reply.Answer(502))) {
            assertEquals(refusal to null, OfflineCopies.answer(refusal, copy, hidden = false))
        }
    }

    @Test
    fun oc5_pastTheOfflineHoursNoCopyIsShown() {
        val none = Reply.NoConnection("no route")
        assertEquals(none to null, OfflineCopies.answer(none, copy, hidden = true))
        // The hours are the lock's own (B46): from the last start answer, on the clock since the phone started.
        val answer = UseMark(serverMs = 0L, wallMs = 0L, sinceBootMs = 1_000L, boot = 4)
        val hours = 12
        assertFalse(LockRules.offlineDue(answer, UseMark(null, 0L, 1_000L + LockRules.offlineMs(hours), 4), null, autoTime = true, hours = hours))
        assertTrue(LockRules.offlineDue(answer, UseMark(null, 0L, 1_001L + LockRules.offlineMs(hours), 4), null, autoTime = true, hours = hours))
        // No start answer at all: due (nothing kept is shown).
        assertTrue(LockRules.offlineDue(null, UseMark(null, 0L, 5L, 4), null, autoTime = true))
    }

    @Test
    fun oc6_shownAgainOnlyAfterAFreshStartAnswer() {
        val now = UseMark(null, wallMs = 50 * 3_600_000L, sinceBootMs = 50 * 3_600_000L, boot = 4)
        val old = UseMark(serverMs = 0L, wallMs = 0L, sinceBootMs = 0L, boot = 4)
        assertTrue(LockRules.offlineDue(old, now, null, autoTime = true))
        // The phone's clock alone (a restart, the clock set back to the answer's time) never makes it shown again.
        val restarted = UseMark(null, wallMs = 1L, sinceBootMs = 1L, boot = 5)
        assertTrue(LockRules.offlineDue(UseMark(null, 0L, 0L, 4), restarted, null, autoTime = true))
        assertTrue(LockRules.offlineDue(old, restarted, lastUseWall = 50 * 3_600_000L, autoTime = true))
        assertTrue(LockRules.offlineDue(old, restarted, null, autoTime = false))
        // A fresh start answer: the hours count again from it, and the copy is shown again.
        val fresh = UseMark(serverMs = now.wallMs, wallMs = 0L, sinceBootMs = now.sinceBootMs, boot = 4)
        assertFalse(LockRules.offlineDue(fresh, now, null, autoTime = true))
        assertEquals(1_000L, OfflineCopies.answer(Reply.NoConnection("x"), copy, hidden = false).second)
    }

    @Test
    fun oc7_theCopiesAreWipedWithEverythingElse() {
        // The wipes are the app's and are tested there: Safe.wipe and KeptCopies.wipe, also during a write (KeptCopiesTest
        // oc7_*); the server's ending during a write and a read answered after a refused account (AccountTest oc7_*).
        // Here: a copy names nobody.
        assertFalse(OfflineCopies.name("ravi@example.com", Tasks.MINE, emptyMap()).contains("ravi"))
        assertFalse(OfflineCopies.name("ravi@example.com", Tasks.TASK, mapOf("name" to "TASK-1")).contains("TASK"))
    }

    @Test
    fun oc8_eachUsersCopyHasItsOwnName() {
        val mine = OfflineCopies.name("ravi@example.com", Tasks.TASK, mapOf("name" to "TASK-1"))
        assertEquals(mine, OfflineCopies.name(" Ravi@Example.com ", Tasks.TASK, mapOf("name" to "TASK-1")))
        assertNotEquals(mine, OfflineCopies.name("sita@example.com", Tasks.TASK, mapOf("name" to "TASK-1")))
        assertNotEquals(mine, OfflineCopies.name("ravi@example.com", Tasks.TASK, mapOf("name" to "TASK-2")))
        assertNotEquals(mine, OfflineCopies.name("ravi@example.com", Tasks.MINE, mapOf("name" to "TASK-1")))
        // The arguments' order does not matter; a missing value is not an empty one.
        assertEquals(OfflineCopies.name("u", "m", mapOf("a" to "1", "b" to "2")), OfflineCopies.name("u", "m", mapOf("b" to "2", "a" to "1")))
        assertNotEquals(OfflineCopies.name("u", "m", mapOf("a" to null)), OfflineCopies.name("u", "m", mapOf("a" to "")))
        assertTrue(mine.matches(Regex("copy-[0-9a-f]{64}")))
    }

    @Test
    fun oc9_eachCopyAndAllOfThemHaveACap() {
        assertTrue(OfflineCopies.fits(OfflineCopies.COPY_MAX))
        assertFalse(OfflineCopies.fits(OfflineCopies.COPY_MAX + 1))
        assertFalse(OfflineCopies.fits(0))
        val kept = mapOf("a" to (1L to 400), "b" to (3L to 400), "c" to (2L to 400), "new" to (4L to 400))
        // 1,600 in all, 1,000 allowed: the oldest go first (a, then c), never the one just written.
        assertEquals(listOf("a", "c"), OfflineCopies.drop(kept, keep = "new", max = 1_000))
        assertEquals(emptyList<String>(), OfflineCopies.drop(kept, keep = "new", max = 1_600))
        assertEquals(listOf("a", "c", "b"), OfflineCopies.drop(kept, keep = "new", max = 100))
    }

    @Test
    fun oc10_payslipsPayPhotosRequestStatesAndTokensAreNeverKept() {
        assertFalse(OfflineCopies.keeps(HrRead.LIST, mapOf("doctype" to "Salary Slip")))
        assertFalse(OfflineCopies.keeps(SignIn.BOOTSTRAP, mapOf("doctype" to " salary slip ")))
        assertFalse(OfflineCopies.keeps(HrRead.PAY, emptyMap()))
        for (method in listOf(Requests.STATUS, Requests.CAPTURE_STATES, FaceRegistration.PEOPLE, FaceRegistration.SITES, FaceRegistration.AGREEMENT, SignupChecks.DETAIL, SignupChecks.PENDING, NumberCheck.PENDING, NumberCheck.STATUS, Presence.LIST, OtherApprovals.LIST, OtherApprovals.ONE)) {
            assertFalse(method, OfflineCopies.keeps(method, emptyMap()))
        }
        for (name in listOf("token", "access_token", "refresh_token", "client_secret", "password", "otp_code")) {
            assertNull(name, OfflineCopies.keepable(Reply.Answer(200, fields = mapOf("ok" to "true", name to "x"))))
        }
    }

    @Test
    fun oc11_aCopyNeverHandsOnTheServersClock() {
        val (shown, _) = OfflineCopies.answer(Reply.NoConnection("x"), copy, hidden = false)
        val fields = (shown as Reply.Answer).fields
        for (clock in OfflineCopies.CLOCK_FIELDS) assertFalse(clock, clock in fields)
        // The day it was kept stays in the copy, but never sets the phone's day: the Tasks screen takes its day only
        // from a live read (OfflineCopiesScreensTest aCopyFromYesterdayNeverSetsTheDay).
        assertEquals("2026-12-05", fields["today"])
        // So a start answer from a copy gives no clock offset.
        assertNull(Attendance.clockOffset(fields, LocalDateTime.of(2026, 12, 6, 12, 0)))
    }

    /** Owner, 1 December 2026: "Alerts, the locked screen and the phone's stored copy carry no amounts" (P141). */
    @Test
    fun oc13_onlyAFigureThatIsCertainlyACountIsKept() {
        assertTrue(OfflineCopies.keeps(Cockpit.GET_RESULT, emptyMap(), "Count"))
        for (function in listOf("Sum", "Average", "Minimum", "Maximum", "", "count", "Count ", "Median", null)) {
            assertFalse("$function", OfflineCopies.keeps(Cockpit.GET_RESULT, emptyMap(), function))
        }
        // Asked without saying the function at all: not kept.
        assertFalse(OfflineCopies.keeps(Cockpit.GET_RESULT, emptyMap()))
    }

    @Test
    fun oc12_aReadPastItsTimeSaysNoAnswerInTimeNotNoConnection() {
        val at = LocalDateTime.of(2026, 12, 6, 10, 42)
        assertEquals("No answer in time.", OfflineCopies.LATE)
        val line = OfflineCopies.line(at, at.plusMinutes(5), OfflineCopies.Why.LATE)
        assertTrue(line, line.startsWith("No answer in time. Shown as of "))
        assertFalse(line, "No connection" in line)
    }
}
