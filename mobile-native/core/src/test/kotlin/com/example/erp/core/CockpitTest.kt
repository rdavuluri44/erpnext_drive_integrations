package com.example.erp.core

import java.math.BigDecimal
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Cockpit.kt, named by the row. Cards are shaped as `cockpit_rules.describe` makes them. */
class CockpitTest {
    private fun card(name: String, doctype: String = "Leave Application", filters: List<Any?> = listOf(listOf("Leave Application", "status", "=", "Open", false)), currency: String = "", call: String = Cockpit.GET_RESULT, type: String = "Document Type", function: String = "Count") = mapOf(
        "name" to name, "label" to name, "type" to type, "function" to function, "currency" to currency, "money" to currency.isNotEmpty(),
        "color" to "", "show_percentage_stats" to false, "call" to call,
        "args" to mapOf("doc" to mapOf("name" to name, "document_type" to doctype, "function" to function, "aggregate_function_based_on" to null, "parent_document_type" to null), "filters" to filters),
    )

    private fun one(vararg cards: Map<String, Any?>, skipped: List<Any?> = emptyList()) = Cockpit.list(mapOf("cards" to cards.toList(), "skipped" to skipped))

    @Test
    fun k1TheCardList() {
        val read = one(card("Leave applications waiting"), card("Active employees", "Employee"), skipped = listOf(mapOf("name" to "x", "reason" to "report_card")))!!
        assertEquals(listOf("Leave applications waiting", "Active employees"), read.cards.map { it.label })
        assertEquals(1, read.notShown)
        assertEquals("Employee", read.cards[1].doctype)
        assertEquals(Cockpit.MOST, one(*Array(14) { card("c$it") })!!.cards.size)
        assertEquals(2, one(*Array(14) { card("c$it") })!!.notShown)
        assertEquals(CockpitList(emptyList(), 0), one())
        // Damaged: unreadable.
        assertNull(Cockpit.list(mapOf("cards" to emptyList<Any>())))
        assertNull(Cockpit.list(mapOf("cards" to "[]", "skipped" to emptyList<Any>())))
        assertNull(one(card("a") - "label"))
        assertNull(one(card("a") - "call"))
        assertNull(one(card("a") + ("args" to "{}")))
        assertNull(one(card("a") - "name"))
    }

    @Test
    fun k2WhatIsCalled() {
        assertTrue(Cockpit.callable("Document Type", Cockpit.GET_RESULT))
        // Custom cards are refused on the phone until one is really needed (second review, 2 Dec), whatever they name.
        for (call in listOf("example_app.cards.open_orders", Cockpit.GET_RESULT)) assertFalse(call, Cockpit.callable("Custom", call))
        for (call in listOf(
            "frappe.client.get_list", "frappe.client.get_count", "frappe.handler.upload_file", "frappe.model.workflow.apply_workflow",
            "frappe.model.delete_doc.delete_doc", "frappe.desk.form.save.savedocs", "frappe.desk.form.load.getdoc", "apply_workflow",
            "example_app.cards.open_orders", "not a method", "",
        )) assertFalse(call, Cockpit.callable("Document Type", call))
        assertFalse(Cockpit.callable("Report", Cockpit.GET_RESULT))
        val custom = mapOf("name" to "c", "label" to "c", "type" to "Custom", "call" to "example_app.cards.open_orders", "args" to mapOf("filters" to emptyList<Any>()))
        val read = one(card("ok"), card("bad", call = "frappe.client.get_list"), custom)!!
        assertEquals(listOf("ok"), read.cards.map { it.name })
        assertEquals(2, read.notShown)
    }

    @Test
    fun k3TheFigure() {
        assertEquals(0, BigDecimal("12").compareTo(Cockpit.figure(mapOf("value" to "12"))))
        assertEquals(0, BigDecimal("1234.5").compareTo(Cockpit.figure(mapOf("value" to "1234.5", "fieldtype" to "Currency"))))
        assertNull(Cockpit.figure(emptyMap()))
        assertNull(Cockpit.figure(mapOf("value" to null)))
        assertNull(Cockpit.figure(mapOf("value" to "many")))
        assertNull(Cockpit.figure(mapOf("value" to "true")))
    }

    @Test
    fun k4HowItIsWritten() {
        val count = one(card("n"))!!.cards.single()
        val paid = one(card("paid", "Payment Entry", currency = "INR", function = "Sum"))!!.cards.single()
        val dollars = one(card("usd", "Payment Entry", currency = "USD", function = "Sum"))!!.cards.single()
        // The test server's shape (5 Dec): a Count card with a currency, so `money` is true. A count is a count, never ₹.
        val waiting = one(card("Attendance waiting for approval", "Field Attendance Entry", currency = "INR"))!!.cards.single()
        assertTrue(waiting.money)
        assertEquals("2", Cockpit.shown(waiting, BigDecimal("2")))
        assertEquals("0", Cockpit.shown(waiting, BigDecimal("0")))
        assertEquals("1,234", Cockpit.shown(count, BigDecimal("1234")))
        assertEquals("1,234", Cockpit.shown(count, BigDecimal("1234.0")))
        // Another aggregate (an average) without a currency: two decimals.
        assertEquals("4.50", Cockpit.shown(one(card("avg", function = "Average"))!!.cards.single(), BigDecimal("4.5")))
        assertEquals("₹12,34,567.89", Cockpit.shown(paid, BigDecimal("1234567.89")))
        assertEquals("USD 1,000.00", Cockpit.shown(dollars, BigDecimal("1000")))
    }

    @Test
    fun k5WhereItLeadsIsAlwaysTheApp() {
        // R20: every card with a document type has its in-app list with the card's own filters (DocLists L1).
        assertTrue(Cockpit.listable(one(card("a"))!!.cards.single()))
        val timespan = card("c", "Payment Entry", listOf(listOf("Payment Entry", "posting_date", "Timespan", "this month", false)))
        assertTrue(Cockpit.listable(one(timespan)!!.cards.single()))
        assertFalse(Cockpit.listable(one(card("f", "Bad/Type"))!!.cards.single()))
        // An attendance card leads to Inbox or nowhere: never a generic list (its documents are decided in their own screen).
        assertFalse(Cockpit.listable(one(card("w", "Field Attendance Entry"))!!.cards.single()))
        assertFalse(Regex("web|computer", RegexOption.IGNORE_CASE).containsMatchIn(Cockpit.NO_LIST))
    }

    @Test
    fun k8TheSkippedCardsAndWhyForTheAdmin() {
        val custom = mapOf("name" to "c", "label" to "Open orders", "type" to "Custom", "call" to "example_app.cards.open_orders", "args" to mapOf("filters" to emptyList<Any>()))
        val read = one(card("ok"), custom, *Array(12) { card("x$it") }, skipped = listOf(mapOf("name" to "Old report", "reason" to "report_card"), mapOf("name" to "New", "reason" to "something_new"), "damaged"))!!
        assertEquals(read.notShown, read.skipped.size)
        assertEquals(
            listOf("Old report: it is a report card, which the phone cannot read.", "New: a reason this app does not know.", "A card: a reason this app does not know.",
                "Open orders: the phone reads only ERPNext's own figure call, and this card names another.", "x11: a person sees at most 12 cards."),
            read.skipped.map(Cockpit::skippedLine),
        )
        for (code in listOf("report_card", "dynamic_filters", "custom_card", "filters_invalid", "no_method", "no_card", "no_doctype", null)) {
            val words = Cockpit.why(code)
            assertFalse(words, Regex("web|computer", RegexOption.IGNORE_CASE).containsMatchIn(words))
        }
    }

    @Test
    fun k6InTheApp() {
        assertEquals(Lead.INBOX, Cockpit.inApp(one(card("a", "Field Attendance Entry", currency = "INR"))!!.cards.single()))
        // N19: the same rule as an Inbox row's (Approvals.lead): an incident card leads to the Away-day incidents tool.
        assertEquals(Lead.PRESENCE, Cockpit.inApp(one(card("p", "Presence Incident"))!!.cards.single()))
        assertEquals(Lead.EXCEPTIONS, Cockpit.inApp(one(card("x", "Field Attendance Exception"))!!.cards.single()))
        for (type in listOf("Leave Application", "Payment Entry", "Employee")) assertNull(type, Cockpit.inApp(one(card("b", type))!!.cards.single()))
        assertNull(Cockpit.inApp(one(card("c", "Bad/Type"))!!.cards.single()))
    }

    /** The project manager's "Face captures waiting for review": the page that decides them, never a list of codes. */
    @Test
    fun faceCapturesOpenFacesToCheck() {
        assertEquals(Lead.FACE_CHECKS, Cockpit.inApp(one(card("Face captures waiting for review", "Field Face Capture"))!!.cards.single()))
    }

    @Test
    fun faceCapturesWithoutThatPageAreAFigureOnly() {
        assertFalse(Cockpit.listable(one(card("Face captures waiting for review", "Field Face Capture"))!!.cards.single()))
    }

    /** The table Inbox and the alerts share is as it was: a face capture is known to the figures only. */
    @Test
    fun inboxStillLeadsWhereItLed() {
        val leads = mapOf(
            "Presence Incident" to Lead.PRESENCE, "Phone Number Check" to Lead.NUMBER, Approvals.EXCEPTION to Lead.EXCEPTIONS,
            Approvals.ZONE to Lead.ZONES, Approvals.FACE to Lead.FACE_CHECKS, "Field Attendance Entry" to Lead.INBOX,
        )
        for ((type, lead) in leads) assertEquals(type, lead, Approvals.lead(type))
        for (type in listOf("Field Face Capture", "Leave Application", "Payment Entry", "Employee", "System Alert", null)) assertNull(type, Approvals.lead(type))
    }

    @Test
    fun k9TheListsFactsAndAMissingOneIsTheStrictSide() {
        val told = one(card("a") + mapOf("opens" to "approval", "submittable" to true, "title_field" to "employee_name", "code_names" to false))!!.cards.single()
        assertTrue(told.opensApproval)
        assertTrue(told.submittable)
        assertEquals("employee_name", told.titleField)
        assertFalse(told.codeNames)
        // An older server says nothing, or a fact is of another kind: never "opens", never a stage, a name is a code.
        for (facts in listOf(emptyMap<String, Any?>(), mapOf("opens" to "", "submittable" to "yes", "title_field" to "", "code_names" to null), mapOf("opens" to true, "submittable" to 1, "title_field" to 5, "code_names" to "no"))) {
            val strict = one(card("a") + facts)!!.cards.single()
            assertFalse(facts.toString(), strict.opensApproval)
            assertFalse(facts.toString(), strict.submittable)
            assertNull(facts.toString(), strict.titleField)
            assertTrue(facts.toString(), strict.codeNames)
        }
    }

    @Test
    fun k7TheEngineersCardIsToldByTheServersFields() {
        val engineer = card("Anything", "Field Attendance Entry", listOf(listOf("Field Attendance Entry", "state", "=", "Pending Verification", false)))
        assertTrue(Cockpit.withEngineer(one(engineer)!!.cards.single()))
        // Not by the label, not by another field, operator, state or document type.
        assertFalse(Cockpit.withEngineer(one(card("Attendance waiting for the engineer", "Field Attendance Entry", listOf(listOf("Field Attendance Entry", "state", "=", "Submitted", false))))!!.cards.single()))
        assertFalse(Cockpit.withEngineer(one(card("a", "Field Attendance Entry", listOf(listOf("Field Attendance Entry", "status", "=", "Pending Verification", false))))!!.cards.single()))
        assertFalse(Cockpit.withEngineer(one(card("a", "Field Attendance Entry", listOf(listOf("Field Attendance Entry", "state", "!=", "Pending Verification", false))))!!.cards.single()))
        assertFalse(Cockpit.withEngineer(one(card("a", "Leave Application", listOf(listOf("Leave Application", "state", "=", "Pending Verification", false))))!!.cards.single()))
        assertFalse(Cockpit.withEngineer(one(card("a", "Field Attendance Entry", emptyList()))!!.cards.single()))
    }
}
