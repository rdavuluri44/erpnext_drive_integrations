package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** P325: the Inbox's "For my information", answers shaped as `team_tasks.inbox.items`' `inform`. */
class NoticesTest {
    private val now = LocalDateTime.of(2026, 12, 21, 18, 0)

    private fun row(key: String, at: String, reason: String? = Notices.SUPERVISOR_MISTAKE, doctype: String = "Field Attendance Exception", name: String? = key.substringAfter('/')) =
        mapOf("key" to key, "kind" to "notice", "subject" to "A rejected day was closed as the supervisor's mistake. If the worker worked that day, record it before payroll.",
            "doctype" to doctype, "name" to name, "reason" to reason, "at" to at, "unread" to true)

    @Test
    fun parsesNoticesAndLeavesOutAlertsAndDamagedRows() {
        val read = Notices.parse(listOf(
            row("log/N1", "2026-12-21T09:12:00"),
            mapOf("key" to "alert/A1", "kind" to "alert", "subject" to "Disk"),
            mapOf("kind" to "notice", "subject" to "no key"),
            "not a row",
            row("record/R2", "bad time", reason = null, doctype = "Field Site", name = "S-1"),
        ))!!
        assertEquals(listOf("log/N1", "record/R2"), read.map { it.key })
        assertEquals(LocalDateTime.of(2026, 12, 21, 9, 12), read[0].at)
        assertNull(read[1].at)
        assertNull(Notices.parse("not a list"))
    }

    @Test
    fun closedDaysOfOneDayFoldIntoOneRowWithTheCount() {
        val read = Notices.parse(listOf(
            row("log/N1", "2026-12-21T09:12:00"), row("log/N2", "2026-12-21T09:12:01"), row("log/N3", "2026-12-21T09:13:00"),
            row("log/N4", "2026-12-20T17:00:00"),
            row("log/N5", "2026-12-21T08:00:00", reason = null, doctype = "Field Site", name = "S-1"),
        ))!!
        val rows = Notices.fold(read)
        assertEquals(listOf(3, 1, 1), rows.map { it.size })
        assertEquals("the heading counts the rows shown, not the 5 notices", 3, Notices.count(read))
        assertEquals("3 rejected days were closed as the supervisor's mistake. Record the days the workers worked, before payroll.", Notices.title(rows[0]))
        assertEquals(Notices.EACH, Notices.line(rows[0], null, now))
        assertEquals("A rejected day was closed as the supervisor's mistake", Notices.title(rows[1]))
        assertEquals("If the worker worked on 12-Dec, record it before payroll.", Notices.line(rows[1], LocalDate.of(2026, 12, 12), now))
        assertEquals("If the worker worked that day, record it before payroll.", Notices.line(rows[1], null, now))
        assertEquals("another notice keeps the server's sentence", read[4].subject, Notices.title(rows[2]))
        assertEquals("Today, 08:00", Notices.line(rows[2], null, now))
    }

    @Test
    fun theSentenceAloneNeverMakesAClosedDay() {
        val other = Notices.parse(listOf(row("log/N1", "2026-12-21T09:12:00", reason = null)))!!
        assertEquals(1, Notices.fold(other + other.map { it.copy(key = "log/N2") }).first().size)
    }

    @Test
    fun aNoticeOpensItsProblemOrZonesAndAnUnknownOneNothing() {
        val read = Notices.parse(listOf(
            row("log/N1", "2026-12-21T09:12:00"),
            row("record/R2", "2026-12-21T09:12:00", reason = null, doctype = "Field Site Zone", name = "Z-1"),
            row("record/R3", "2026-12-21T09:12:00", reason = null, doctype = "Field Site", name = "S-1"),
            row("record/R4", "2026-12-21T09:12:00", reason = null, doctype = "Field Attendance Entry", name = "F-1"),
            row("log/N5", "2026-12-21T09:12:00", name = null),
        ))!!
        assertEquals(listOf(Lead.EXCEPTIONS, Lead.ZONES, null, null, null), read.map(Notices::opens))
    }
}
