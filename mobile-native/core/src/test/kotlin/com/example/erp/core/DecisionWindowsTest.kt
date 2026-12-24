package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Test

/** P311: SignedDecision SD14 to SD16 and [DecisionWindows] (API.md `bootstrap` `decision_windows`). */
class DecisionWindowsTest {
    private val decide = OtherApprovals.DECIDE
    private val server: Map<String, Any?> = mapOf(
        "hours" to mapOf("attendance" to 24, "leave" to 24, "purchases" to 4, "expenses" to 4, "payments" to 0, "other" to 24),
        "signal_seconds" to 120, "pay_kind" to "payments", "other" to "other", "by_document" to "by_document", "unknown" to "unknown",
        "methods" to mapOf(decide to "by_document", Approvals.REVIEW to "attendance", AdminLists.BLOCK to "other"),
        "documents" to mapOf("Purchase Order" to "purchases", "Payment Entry" to "payments", "Leave Application" to "leave", "Purchase Invoice" to "purchases"),
        "may_pay" to listOf("Purchase Invoice"),
    )
    private val windows = DecisionWindows.parse(server)

    @Test
    fun sd14_eachCallAndDocumentHasItsKindsHours() {
        assertEquals(4, windows.hours(decide, mapOf("doctype" to "Purchase Order")))
        assertEquals(24, windows.hours(decide, mapOf("doctype" to "Leave Application")))
        assertEquals(0, windows.hours(decide, mapOf("doctype" to "Payment Entry")))
        assertEquals(24, windows.hours(Approvals.REVIEW, mapOf("name" to "FAE-1")))
        assertEquals(24, windows.hours(AdminLists.BLOCK, emptyMap()))
        assertEquals(4 * 3_600_000L, SignedDecision.resendMs(windows, decide, mapOf("doctype" to "Purchase Order")))
    }

    @Test
    fun sd14_aCallOfAFixedKindTakesTheFewerHoursOfTheDocumentItNamesAsTheServerDoes() {
        val leave2 = DecisionWindows.parse(server + ("hours" to mapOf("attendance" to 24, "leave" to 2, "purchases" to 4, "other" to 24)))
        assertEquals(2, leave2.hours(Approvals.REVIEW, mapOf("doctype" to "Leave Application")))
        assertEquals(4, leave2.hours(Approvals.REVIEW, mapOf("doctype" to "Purchase Order")))
        assertEquals("a document of no kind adds nothing", 24, leave2.hours(Approvals.REVIEW, mapOf("doctype" to "Shift Assignment")))
        assertEquals(24, leave2.hours(Approvals.REVIEW, emptyMap()))
        assertEquals("a known document whose kind has no hours: the fewest", 2, leave2.hours(Approvals.REVIEW, mapOf("doctype" to "Payment Entry")))
    }

    @Test
    fun sd14_aCallOrDocumentOfNoKindTakesTheFewestHours() {
        assertEquals(0, windows.strictest)
        assertEquals(0, windows.hours(decide, mapOf("doctype" to "Sales Order")))
        assertEquals(0, windows.hours(decide, emptyMap()))
        assertEquals(0, windows.hours("erpnext_drive_integrations.custom_hr.api.unknown_call", emptyMap()))
        val noPayments = DecisionWindows.parse(server + ("hours" to mapOf("leave" to 24, "purchases" to 4, "other" to 24)))
        assertEquals(4, noPayments.hours(decide, mapOf("doctype" to "Sales Order")))
    }

    @Test
    fun sd14_aDocumentWhoseApprovalMayPayTakesTheFewestHoursAndThePageSaysNeedsSignal() {
        val hours = windows.hours(decide, mapOf("doctype" to "Purchase Invoice"))
        assertEquals(0, hours)
        assertEquals(SignedDecision.NEEDS_SIGNAL, SignedDecision.beforeDeciding(hours))
        assertSame(DecisionWindows.NONE, DecisionWindows.parse(server + ("may_pay" to "Purchase Invoice")))
        assertSame(DecisionWindows.NONE, DecisionWindows.parse(server + ("may_pay" to listOf(3))))
    }

    @Test
    fun sd14_noTableOrAnUnreadableOneKeepsNothing() {
        assertSame(DecisionWindows.NONE, DecisionWindows.parse(null))
        assertEquals(0, DecisionWindows.NONE.hours(Approvals.REVIEW, emptyMap()))
        for (bad in listOf<Any?>(
            "text", emptyMap<String, Any?>(), server - "hours", server - "methods", server - "documents", server - "by_document",
            server + ("hours" to emptyMap<String, Int>()), server + ("hours" to mapOf("leave" to -1)), server + ("hours" to mapOf("leave" to 73)),
            server + ("hours" to mapOf("leave" to 1.5)), server + ("hours" to mapOf("leave" to "many")), server + ("methods" to mapOf(decide to 3)),
        )) assertSame(bad.toString(), DecisionWindows.NONE, DecisionWindows.parse(bad))
        assertEquals("a number as text is read", 4, DecisionWindows.parse(server + ("hours" to mapOf("purchases" to "4", "other" to 24))).hours(decide, mapOf("doctype" to "Purchase Order")))
    }

    @Test
    fun sd15_aKindWithNoHoursIsNeverKeptAndItsRefusalsAreThePhonesOwnWords() {
        val lost = Reply.NoConnection("timeout", sent = true)
        val notKept = SignedDecision.onlyWithSignal(lost, 0) as Reply.Answer
        assertEquals(SignedDecision.NOT_KEPT_CODE, notKept.fields["code"])
        assertEquals(SignedDecision.NOT_KEPT, SignedDecision.sentence(notKept.fields["code"]))
        for (busy in listOf(Reply.Answer(503), Reply.Answer(429), Reply.Answer(409, fields = mapOf("code" to "in_progress")))) {
            assertEquals(SignedDecision.NOT_KEPT_CODE, (SignedDecision.onlyWithSignal(busy, 0) as Reply.Answer).fields["code"])
        }
        val expired = Reply.Answer(417, "server words", mapOf("code" to SignedDecision.EXPIRED_CODE))
        val signalOnly = SignedDecision.onlyWithSignal(expired, 0) as Reply.Answer
        assertEquals(SignedDecision.SIGNAL_ONLY_CODE, signalOnly.fields["code"])
        assertEquals(SignedDecision.SIGNAL_ONLY, signalOnly.message)
        assertEquals(SignedDecision.SIGNAL_ONLY, OtherApprovals.refusalSaid(SignedDecision.SIGNAL_ONLY_CODE)!!.sentence)
        assertEquals(true, OtherApprovals.refusalSaid(SignedDecision.NOT_KEPT_CODE)!!.reread)
        // The server says the phone's clock is ahead (its `reason`, never its sentence): that sentence stays (S3).
        val ahead = Reply.Answer(417, "The phone's clock is ahead.", mapOf("code" to SignedDecision.EXPIRED_CODE, "reason" to SignedDecision.CLOCK_AHEAD))
        assertSame(ahead, SignedDecision.onlyWithSignal(ahead, 0))
        // A kind with hours, and any other answer: unchanged.
        assertSame(lost, SignedDecision.onlyWithSignal(lost, 4))
        assertSame(expired, SignedDecision.onlyWithSignal(expired, 4))
        val done = Reply.Answer(200)
        assertSame(done, SignedDecision.onlyWithSignal(done, 0))
        val refused = Reply.Answer(417, fields = mapOf("code" to "not_allowed"))
        assertSame(refused, SignedDecision.onlyWithSignal(refused, 0))
    }

    @Test
    fun sd16_thePageSaysHowTheKindBehavesWithoutSignalBeforeTheFingerprint() {
        assertEquals(SignedDecision.NEEDS_SIGNAL, SignedDecision.beforeDeciding(0))
        assertEquals("Without signal, your decision is kept on the phone and sent by itself for up to 4 hours.", SignedDecision.beforeDeciding(4))
        assertEquals("Without signal, your decision is kept on the phone and sent by itself for up to 1 hour.", SignedDecision.beforeDeciding(1))
    }
}
