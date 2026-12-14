package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in DocLists.kt, named by its number. Rows shaped as Frappe's `get_list` answers them. */
class DocListsTest {
    private fun card(doctype: String?, filters: Any? = listOf(listOf("Leave Application", "status", "=", "Open", false)), parent: String? = null) =
        Cockpit.list(mapOf("cards" to listOf(mapOf("name" to "c", "label" to "c", "type" to "Document Type", "function" to "Count", "call" to Cockpit.GET_RESULT,
            "args" to mapOf("doc" to mapOf("document_type" to doctype, "parent_document_type" to parent), "filters" to filters))), "skipped" to emptyList<Any>()))!!.cards.single()

    private val json: (Any?) -> String = { it.toString() }

    @Test
    fun l1_aCardsListIsItsDocumentTypeWithItsOwnFilters() {
        val filters = listOf(listOf("Payment Entry", "posting_date", "Timespan", "this month", false), listOf("Payment Entry", "docstatus", "=", 1, false))
        val list = DocLists.card(card("Payment Entry", filters))!!
        assertEquals("Payment Entry", list.doctype)
        // Exactly what the figure counts: never a wider list.
        assertEquals(filters, list.filters)
        assertEquals("modified desc, name desc", list.orderBy)
        // Filters as an object go on unchanged too (Opus review of 25f51599).
        val byField = mapOf("status" to "Open", "docstatus" to 1)
        assertEquals(byField, DocLists.card(card("Leave Application", byField))!!.filters)
        assertEquals(byField.toString(), DocLists.args(DocLists.card(card("Leave Application", byField))!!, 0, json)["filters"])
        // Never "no filters" in place of filters that cannot be read; never a child-table card; never a type with the app's own place.
        for (bad in listOf(card("Bad/Type"), card(null), card("Leave Application", "status=Open"), card("Leave Application", null), card("Leave Application", parent = "Purchase Order"),
            card(Approvals.ATTENDANCE), card(Approvals.PRESENCE))) {
            assertNull(bad.toString(), DocLists.card(bad))
            assertFalse(Cockpit.listable(bad))
        }
    }

    @Test
    fun l2_pagesAskOneMoreAndShowAPage() {
        val list = DocLists.card(card("Leave Application"))!!
        val args = DocLists.args(list, 40, json)
        assertEquals("40", args["limit_start"])
        assertEquals("${DocLists.PAGE + 1}", args["limit_page_length"])
        assertEquals("0", DocLists.args(list, -5, json)["limit_start"])
        assertFalse("or_filters" in args)
        val rows = List(DocLists.PAGE + 1) { mapOf("name" to "LA-$it", "docstatus" to 0, "modified" to "2026-12-01 08:00:00.000001") }
        val page = DocLists.page(list, rows)!!
        assertEquals(DocLists.PAGE, page.rows.size)
        assertTrue(page.more)
        assertFalse(DocLists.page(list, rows.take(3))!!.more)
        assertEquals(emptyList<ListRow>(), DocLists.page(list, emptyList<Any>())!!.rows)
    }

    @Test
    fun l3_aCardRowSaysItsStageAndNeverAShorterList() {
        val list = DocLists.card(card("Leave Application"))!!
        val row = DocLists.page(list, listOf(mapOf("name" to "LA-1", "docstatus" to 2, "modified" to "2026-12-01 08:00:00")))!!.rows.single()
        assertEquals("LA-1", row.name)
        assertTrue(row.line, row.line.startsWith("Cancelled · changed "))
        assertEquals("Draft", DocLists.page(list, listOf(mapOf("name" to "LA-1", "docstatus" to 0)))!!.rows.single().line)
        assertEquals("Submitted", DocLists.page(list, listOf(mapOf("name" to "LA-1", "docstatus" to 1.0)))!!.rows.single().line)
        for (bad in listOf(mapOf("docstatus" to 0), mapOf("name" to "x", "docstatus" to 3), mapOf("name" to "x", "docstatus" to "1"), mapOf("name" to "x", "docstatus" to 0, "modified" to "yesterday"))) {
            assertNull(bad.toString(), DocLists.page(list, listOf(mapOf("name" to "ok", "docstatus" to 1), bad)))
        }
        assertNull(DocLists.page(list, "[]"))
        assertNull(DocLists.page(list, listOf("x")))
    }

    @Test
    fun l4_peopleAreFoundByNameOrIdAndTheSearchIsNeverAWildcard() {
        val all = DocLists.people("")
        assertEquals(DocLists.EMPLOYEE, all.doctype)
        assertNull(all.orFilters)
        assertEquals("%50\\% off\\_x\\\\%", DocLists.like(" 50% off_x\\ "))
        assertNull(DocLists.like("   "))
        assertEquals(DocLists.SEARCH_MAX + 2, DocLists.like("a".repeat(200))!!.length)
        val found = DocLists.people("Ravi")
        assertEquals(listOf(listOf("Employee", "employee_name", "like", "%Ravi%"), listOf("Employee", "name", "like", "%Ravi%")), found.orFilters)
        assertTrue("or_filters" in DocLists.args(found, 0, json))
        val row = DocLists.page(found, listOf(mapOf("name" to "HR-EMP-1", "employee_name" to "A. Example", "department" to "Site", "designation" to null, "status" to "Active")))!!.rows.single()
        assertEquals("A. Example", row.title)
        assertEquals("HR-EMP-1 · Site · Active", row.line)
        // No name: the ID stands in.
        assertEquals("HR-EMP-2", DocLists.page(found, listOf(mapOf("name" to "HR-EMP-2")))!!.rows.single().title)
        assertNull(DocLists.page(found, listOf(mapOf("employee_name" to "A"))))
        assertNull(DocLists.page(found, listOf(mapOf("name" to "x", "department" to 5))))
    }

    @Test
    fun l5_aPersonsLeaveIsTheirsOnly() {
        val list = DocLists.leave("HR-EMP-1")
        assertEquals(listOf(listOf("Leave Application", "employee", "=", "HR-EMP-1")), list.filters)
        val row = mapOf("name" to "LA-1", "employee" to "HR-EMP-1", "leave_type" to "Casual Leave", "from_date" to "2026-12-01", "to_date" to "2026-12-02", "total_leave_days" to 2, "status" to "Approved", "docstatus" to 1)
        val shown = DocLists.page(list, listOf(row))!!.rows.single()
        assertEquals("Casual Leave", shown.title)
        assertTrue(shown.line, shown.line.endsWith(" · 2 days · Approved"))
        assertTrue(DocLists.page(list, listOf(row + ("total_leave_days" to 0.5) + ("from_date" to "2026-12-02")))!!.rows.single().line.contains("0.5 days"))
        assertTrue(DocLists.page(list, listOf(row + ("docstatus" to 2)))!!.rows.single().line.endsWith("Cancelled"))
        for (bad in listOf(row + ("employee" to "HR-EMP-2"), row - "from_date", row - "leave_type", row + ("total_leave_days" to "two"), row + ("status" to 1))) {
            assertNull(bad.toString(), DocLists.page(list, listOf(row, bad)))
        }
    }

    @Test
    fun l6_aPersonsAttendanceIsTheirsAndSubmittedOnly() {
        val list = DocLists.attendance("HR-EMP-1")
        assertEquals(listOf(listOf("Attendance", "employee", "=", "HR-EMP-1"), listOf("Attendance", "docstatus", "=", 1)), list.filters)
        val row = mapOf("name" to "ATT-1", "employee" to "HR-EMP-1", "attendance_date" to "2026-12-01", "status" to "Present")
        assertEquals("Present", DocLists.page(list, listOf(row))!!.rows.single().line)
        for (bad in listOf(row + ("employee" to "HR-EMP-2"), row - "attendance_date", row - "status")) assertNull(DocLists.page(list, listOf(bad)))
    }

    @Test
    fun l7_theHrAreaIsForHrAndTheHrHeadOnly() {
        assertTrue(Access.hrArea(Facts(hr = true)))
        assertTrue(Access.hrArea(Facts(hrHead = true)))
        for (other in listOf(Facts(), Facts(manager = true), Facts(approves = true), Facts(supervises = true))) assertFalse(other.toString(), Access.hrArea(other))
        assertFalse(Access.hrArea(null))
    }
}
