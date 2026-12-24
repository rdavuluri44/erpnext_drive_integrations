package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table of NewFaces (FaceRegistration.kt, N rows). */
class NewFacesTest {
    private val p290 = "d594da4ad1f9"
    private val base = mapOf<String, Any?>(
        "employee" to "HR-EMP-1", "employee_name" to "Worker One", "site" to "qndsirq6it", "site_label" to "Site A", "registered_at" to "2026-12-17 11:43:00",
        "registered_by" to "hr@example.com", "registered_by_name" to "Meena", "registered_by_role_word" to "HR Exec",
        "closest_other_score" to 0.4123, "state" to "waiting", "decided_by" to null, "decided_at" to null,
    )
    private val at = Format.dayTime(java.time.LocalDateTime.of(2026, 12, 17, 11, 43))

    @Test
    fun n1TheServerHasIt() {
        assertTrue(NewFaces.server(p290))
        assertTrue(SignIn.KNOWN_CONTRACTS.containsAll(NewFaces.CONTRACTS))
        assertTrue("newer: tried, the server decides", NewFaces.server("ffffffffffff"))
        assertFalse("the owner's main before P290", NewFaces.server("ca1b57b0b8a3"))
        // The owner's main after #407 (P284, 18 Dec 2026): everything of that main, but not P290's list.
        val p284 = "4eb884e227ec"
        assertFalse(NewFaces.server(p284))
        assertTrue(SignIn.KNOWN_CONTRACTS.contains(p284))
        assertTrue(p284 in BoundaryWalk.SEQ_CONTRACTS && p284 in Zones.ZONE_CONTRACTS && p284 in LeaveSend.CONTRACTS && p284 in AdminPhone.ADMIN_CONTRACTS && p284 in HrWrites.CONTRACTS)
        assertFalse("never released", "59aeb792f3be" in SignIn.KNOWN_CONTRACTS)
        assertFalse(NewFaces.server(null))
        // P290's server carries all of the owner's main 462bbf62: leave, seq, zones, the admin's jobs and HR's writes.
        assertTrue(BoundaryWalk.takesSeq(p290) && p290 in BoundaryWalk.SEQ_CONTRACTS)
        assertTrue(Zones.zonesServer(p290) && p290 in Zones.ZONE_CONTRACTS)
        assertTrue(LeaveSend.served(p290) && p290 in LeaveSend.CONTRACTS)
        assertTrue(AdminPhone.server(p290) && p290 in AdminPhone.ADMIN_CONTRACTS)
        assertTrue(HrWrites.server(p290) && p290 in HrWrites.CONTRACTS)
        assertEquals(mapOf("start" to "40", "limit" to DocLists.PAGE.toString()), NewFaces.args(40))
    }

    @Test
    fun n2ARow() {
        val row = NewFaces.row(base)!!
        assertEquals("HR-EMP-1", row.name)
        assertEquals("Worker One", row.title)
        assertEquals("◷ Waiting for the project manager · Site: Site A · Registered by Meena (HR Exec), $at · Closest other face: 0.4123", row.line)
        val decided = NewFaces.row(base + mapOf("state" to "confirmed", "decided_by_name" to "Ravi", "decided_by_role_word" to "Project Manager", "decided_at" to "2026-12-17 12:16:06"))!!
        val then = Format.dayTime(java.time.LocalDateTime.of(2026, 12, 17, 12, 16, 6))
        assertEquals("✓ Confirmed · Site: Site A · Registered by Meena (HR Exec), $at · Decided by Ravi (Project Manager) $then · Closest other face: 0.4123", decided.line)
        assertEquals("no name: the ID", "HR-EMP-1", NewFaces.row(base + ("employee_name" to null))!!.title)
        assertFalse("no site name: no site words, never the ID", NewFaces.row(base + ("site_label" to null))!!.line.contains("Site:"))
        assertFalse("never the site's ID", NewFaces.row(base)!!.line.contains("qndsirq6it"))
        assertEquals("never a user ID", false, NewFaces.row(base - "registered_by_name")!!.line.contains("@"))
    }

    @Test
    fun n3EveryStateInWordsNeverGuessed() {
        assertEquals("✗ Rejected", NewFaces.stateWords("rejected"))
        assertEquals("■ Stopped: registered again, or the person left", NewFaces.stateWords("stopped"))
        assertEquals("? State not known to this app", NewFaces.stateWords("archived"))
        assertEquals("? State not known to this app", NewFaces.stateWords(null))
    }

    @Test
    fun n4TheScore() {
        assertEquals("Closest other face: 0.4123", NewFaces.scoreWords(0.4123))
        assertEquals("Closest other face: 0.4150", NewFaces.scoreWords("0.415"))
        assertEquals("No other face to compare", NewFaces.scoreWords(null))
        assertNull(NewFaces.scoreWords(true))
        assertNull(NewFaces.scoreWords("high"))
        assertNull("a damaged score: the row", NewFaces.row(base + ("closest_other_score" to listOf(1))))
    }

    @Test
    fun n5ADamagedRowMakesThePageUnreadable() {
        val good = NewFaces.page(listOf(base), "true")!!
        assertTrue(good.more)
        assertEquals(1, good.rows.size)
        assertFalse(NewFaces.page(emptyList<Any>(), false)!!.more)
        for (bad in listOf(base - "employee", base + ("registered_at" to "yesterday"), base + ("decided_at" to "soon"), base + ("registered_by_name" to 4), base + ("employee_name" to 7), base + ("site_label" to 3))) {
            assertNull(bad.toString(), NewFaces.page(listOf(base, bad), true))
        }
        assertNull(NewFaces.page(listOf("text"), true))
        assertNull(NewFaces.page("not a list", true))
        assertNull(NewFaces.page(listOf(base), "maybe"))
    }
}
