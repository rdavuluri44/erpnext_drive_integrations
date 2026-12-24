package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The admin's start page, one test per row of AdminConsole's path table. */
class AdminConsoleTest {
    private val now = LocalDateTime.of(2026, 12, 22, 12, 0)
    private val all = AdminQueue.entries

    private fun read(vararg since: LocalDateTime?): Part<Queued> = Part.Shown(Queued(since.toList()))

    @Test
    fun ac1EightGroupsWithEachJobOnce() {
        assertEquals(8, AdminGroup.entries.size)
        assertEquals(AdminJob.entries.toSet(), AdminGroup.entries.flatMap { it.jobs }.toSet())
        assertEquals(AdminJob.entries.size, AdminGroup.entries.sumOf { it.jobs.size })
        assertTrue("a queue leads to a job the app has", all.all { it.job.ready })
    }

    @Test
    fun ac2WhatWaitsOldestFirst() {
        val rows = AdminConsole.needsYou(
            all,
            mapOf(
                AdminQueue.ACCESS to read(now.minusHours(19), now.minusHours(2), null),
                AdminQueue.ZONES to read(null),
                AdminQueue.EXCEPTIONS to read(now.minusDays(3)),
                AdminQueue.REMOVED to read(now.minusDays(5), now.minusDays(6)),
            ),
            now,
        )
        assertEquals(listOf(AdminQueue.REMOVED, AdminQueue.EXCEPTIONS, AdminQueue.ACCESS, AdminQueue.ZONES), rows.map { it.queue })
        assertEquals(listOf("2 removed, the oldest for 6 days", "1 waiting for 3 days", "3 waiting, the oldest for 19 h", "1 waiting"), rows.map { it.words })
        assertEquals("only just now", "2 waiting", AdminQueue.ACCESS.words(2, now, now))
    }

    /** The server's own limits: sign-ups 500, zones none (`waiting` is never cut), attendance problems 200, face phones 500. */
    @Test
    fun ac2AListTheServerCutIsNeverCountedAsWhole() {
        assertEquals(listOf(500, null, 200, 500), all.map { it.most })
        for (queue in all) {
            fun of(size: Int, mine: (Int) -> Boolean = { true }) = queue.of(List(size) { it }, at = { null }, mine = mine)
            fun words(read: Queued) = AdminConsole.needsYou(listOf(queue), mapOf(queue to Part.Shown(read)), now).single().words
            val word = if (queue == AdminQueue.REMOVED) "removed" else "waiting"
            val most = queue.most
            if (most == null) {
                assertEquals("5000 $word", words(of(5000)))
                continue
            }
            assertEquals("${most - 1} $word", words(of(most - 1)))
            assertEquals("$most or more $word", words(of(most)))
            // Cut before the ones that count were picked: still "or more", and never none.
            assertEquals("3 or more $word", words(of(most) { it < 3 }))
            assertEquals(AdminConsole.TOO_MANY, words(of(most) { false }))
            assertFalse(AdminConsole.nothing(AdminConsole.needsYou(listOf(queue), mapOf(queue to Part.Shown(of(most) { false })), now)))
        }
    }

    @Test
    fun ac2WhereTheOldestIs() {
        val items = listOf("B" to now.minusDays(1), "A" to now.minusDays(4), "C" to null)
        val read = AdminQueue.ZONES.of(items, at = { it.second }, site = { it.first })
        assertEquals("A", AdminConsole.needsYou(listOf(AdminQueue.ZONES), mapOf(AdminQueue.ZONES to Part.Shown(read)), now).single().site)
    }

    @Test
    fun ac3NotReadableIsNeverNone() {
        val rows = AdminConsole.needsYou(all, all.associateWith { if (it == AdminQueue.ZONES) Part.Missing(Why.NO_CONNECTION) else read() }, now)
        assertEquals(AdminQueue.ZONES to QueueState.UNREADABLE, rows.first().let { it.queue to it.state })
        assertEquals("Could not be read", rows.first().words)
        assertFalse(AdminConsole.nothing(rows))
        // After what waits, before what is empty.
        val mixed = AdminConsole.needsYou(all, mapOf(AdminQueue.ACCESS to Part.Missing(Why.UNREADABLE), AdminQueue.ZONES to read(), AdminQueue.EXCEPTIONS to read(now)), now)
        assertEquals(listOf(QueueState.WAITING, QueueState.UNREADABLE, QueueState.READING, QueueState.NONE), mixed.map { it.state })
    }

    @Test
    fun ac4NothingWaiting() {
        val rows = AdminConsole.needsYou(all, all.associateWith { read() }, now)
        assertTrue(AdminConsole.nothing(rows))
        assertEquals(listOf("None waiting for you", "None waiting for you", "None waiting for you", "None removed"), rows.map { it.words })
        assertFalse("still being read", AdminConsole.nothing(AdminConsole.needsYou(all, all.associateWith { read() } - AdminQueue.ACCESS, now)))
        assertFalse("no queue at all", AdminConsole.nothing(emptyList()))
    }

    @Test
    fun ac5AGroupsCount() {
        val reads = mapOf(AdminQueue.ACCESS to read(now, now), AdminQueue.EXCEPTIONS to read(), AdminQueue.REMOVED to read(now))
        assertEquals("2 waiting", AdminConsole.waitingIn(AdminGroup.PEOPLE, all, reads))
        assertNull("none", AdminConsole.waitingIn(AdminGroup.APPROVALS, all, reads))
        assertEquals("a cut list", "2 or more waiting", AdminConsole.waitingIn(AdminGroup.APPROVALS, all, mapOf(AdminQueue.EXCEPTIONS to Part.Shown(Queued(listOf(now, now), cut = true)))))
        assertNull("not read yet", AdminConsole.waitingIn(AdminGroup.SITES, all, reads))
        assertNull("not readable", AdminConsole.waitingIn(AdminGroup.SITES, all, mapOf(AdminQueue.ZONES to Part.Missing(Why.UNREADABLE))))
        assertNull("a removed phone waits for nobody", AdminConsole.waitingIn(AdminGroup.PHONES, all, reads))
    }

    @Test
    fun ac6TheSearch() {
        assertEquals(listOf(AdminJob.PEOPLE), AdminConsole.search(" ROLE  block "))
        assertTrue(AdminJob.RECEIVERS in AdminConsole.search("receiver"))
        assertEquals(emptyList<AdminJob>(), AdminConsole.search("  "))
        assertEquals(emptyList<AdminJob>(), AdminConsole.search("bulldozer"))
    }
}
