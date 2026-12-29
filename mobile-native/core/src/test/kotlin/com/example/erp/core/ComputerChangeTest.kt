package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in ComputerChange.kt, named by the row; answers shaped as the server's `computer_changes.py` makes them. */
class ComputerChangeTest {
    private val id = "abcDEF0123456789_-abcd"

    private fun answer(vararg more: Pair<String, String?>) = mapOf(
        "change" to id, "page" to "app", "key" to "late_after", "label" to "Late after (minutes)", "default" to "10", "range" to "0 to 120",
        "before" to "15", "value" to "20", "reason" to "Traffic in the rains", "started_at" to "2026-12-24 10:42:07",
        "computer_signed_in_at" to "2026-12-24 09:12:00", "expires_in_s" to "280",
    ) + more

    private val change = ComputerChanges.read(id, answer())!!

    private fun result(outcome: Outcome, vararg fields: Pair<String, String?>) = SaveResult(outcome, "x", Trace("t", "a", 0, emptyList()), mapOf(*fields))

    private fun refused(status: Int, code: String?, message: String?) = Saver(Tracer(), Transport { _, _, _ -> Reply.Answer(status, message, if (code == null) emptyMap() else mapOf("code" to code)) })
        .save("req-0000000000000001", "a", AdminPhone.SETTING_SET, emptyMap())

    @Test
    fun cc1TheCode() {
        assertEquals(22, id.length)
        assertEquals(id, ComputerChanges.id("ERP-CHANGE:1:$id"))
        for (other in listOf(
            "FIDO:/36159648052019362517504260955290002947359204206924906679436391951748420183462729101113390517755152194814879776992034464160019135683026",
            "ERP-CHANGE:2:$id", "ERP-CHANGE:$id", "erp-change:1:$id", "ERP-CHANGE:1:", "ERP-CHANGE:1:${id.dropLast(1)}", "ERP-CHANGE:1:${id}a",
            "ERP-CHANGE:1:" + "a".repeat(5000), "ERP-CHANGE:1:${id.dropLast(1)}/", "ERP-CHANGE:1:${id.dropLast(1)}é", " ERP-CHANGE:1:$id", "ERP-CHANGE:1:$id\n",
            "a web page/ERP-CHANGE:1:$id", "ERP-CHANGE:1:$id FIDO:/0123", id, "",
        )) assertNull(other, ComputerChanges.id(other))
    }

    @Test
    fun cc2TheServerHasIt() {
        assertTrue(SignIn.KNOWN_CONTRACTS.containsAll(ComputerChanges.CONTRACTS))
        for (with in ComputerChanges.CONTRACTS) assertTrue(with, ComputerChanges.server(with))
        assertTrue("newer: tried, the server decides", ComputerChanges.server("ffffffffffff"))
        // The owner's main just before P364, and P349 without it.
        for (without in listOf("e3f44921a022", "dd07727b38fe", "fc477f994ced")) assertFalse(without, ComputerChanges.server(without))
        assertFalse(ComputerChanges.server(null))
    }

    @Test
    fun cc3TheChangeRead() {
        assertEquals("Late after (minutes)", change.setting.label)
        assertEquals("15" to "20", change.words(change.setting.value) to change.words(change.value))
        for (needed in listOf("page", "key", "label", "before", "value", "reason", "started_at", "computer_signed_in_at", "expires_in_s")) assertNull(needed, ComputerChanges.read(id, answer(needed to null)))
        assertNull("another change's answer", ComputerChanges.read(id, answer("change" to "ZZZ")))
        assertNull(ComputerChanges.read(id, answer("started_at" to "10:42")))
        assertNotNull("no range, no default: nothing is made up", ComputerChanges.read(id, answer("range" to null, "default" to null)))
        val emptied = ComputerChanges.read(id, answer("before" to "", "value" to ""))!!
        assertEquals("Default (10)", emptied.words(emptied.value))
        assertEquals("Not set", ComputerChanges.read(id, answer("value" to "", "default" to ""))!!.words(""))
        // A default of several items (the server sends a list), said as in the settings list; never as the raw list.
        assertEquals("Default (tasks, my_day)", ComputerChanges.read(id, answer("value" to "", "default" to """["tasks", "my_day"]"""), listOf("tasks", "my_day"))!!.words(""))
        assertNull(ComputerChanges.read(id, answer(), mapOf("a" to 1)))
        // Two values that differ only by a line break never read the same.
        assertEquals("a\nb", change.words("a\nb"))
        assertEquals("a, b", change.words("a, b"))
    }

    @Test
    fun cc4WhatIsSigned() {
        assertEquals(
            mapOf("page" to "app", "key" to "late_after", "value" to "20", "before" to "15", "reason" to "Traffic in the rains", "computer_request" to id),
            change.args,
        )
        val lines = ComputerChanges.read(id, answer("before" to " a\n\nb ", "value" to "b\na\n"))!!
        assertEquals(" a\n\nb " to "b\na\n", lines.args["before"] to lines.args["value"])
    }

    @Test
    fun cc5ARefusal() {
        fun said(code: String?) = ComputerChanges.refusal(code, "The server's own.")
        assertEquals("This code does not work any more. Nothing new was changed. Show a new code on the computer.", said("change_gone"))
        assertEquals("Another person's account started this change. You cannot confirm it. Nothing was changed.", said("change_not_yours"))
        assertEquals("The computer was signed out, so nothing was changed. Sign in there and start again.", said("computer_signed_out"))
        assertEquals("It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again.", said("stale_decision"))
        assertEquals("Check in for today first, then do this.", said("no_check_in"))
        assertEquals("Do this on your key phone.", said("phone_only"))
        for (own in listOf("change_mismatch", "not_saved", "decision_too_old", "signature_expired", "signature_needed", "owner_only", "a_new_code", null)) assertEquals(own, "The server's own.", said(own))
        assertEquals("no sentence from the server: the app's", SignedDecision.STALE, ComputerChanges.refusal("decision_too_old", null))
        // The Saver hands on the server's sentence beside the app's own.
        val late = refused(417, "decision_too_old", "This was approved some time ago. Open it again and decide again.")
        assertEquals("This was approved some time ago. Open it again and decide again.", ComputerChanges.refusal("decision_too_old", late.said))
        assertEquals(SignedDecision.STALE, late.sentence)

        // The reading before the page.
        assertEquals(ComputerChanges.NO_SIGNAL, ComputerChanges.problem(Reply.NoConnection("x")))
        assertEquals(ComputerChanges.NOT_YOURS, ComputerChanges.problem(Reply.Answer(403, "x", mapOf("code" to "change_not_yours"))))
        assertEquals("You looked too often. Wait a little.", ComputerChanges.problem(Reply.Answer(429, "You looked too often. Wait a little.", mapOf("code" to "limit_reached"))))
        assertEquals(Why.SIGNED_OUT.sentence, ComputerChanges.problem(Reply.Answer(401)))
        assertEquals(Why.SERVER_FAILED.sentence, ComputerChanges.problem(Reply.Answer(502)))
        assertNull(ComputerChanges.problem(Reply.Answer(200, fields = answer())))
    }

    @Test
    fun cc6NoClearAnswer() {
        for (outcome in listOf(Outcome.NO_CONNECTION, Outcome.SERVER_FAILED)) assertTrue(ComputerChanges.lost(result(outcome), null))
        for (code in listOf("in_progress", "busy", "signature_used")) assertTrue(code, ComputerChanges.lost(result(Outcome.REFUSED), code))
        // After a lost try: only a refusal of the call itself tells that nothing was done.
        fun saved(reply: Reply) = Saver(Tracer(), Transport { _, _, _ -> reply }).save("req-0000000000000001", "a", "m", emptyMap())
        for (bare in listOf(Reply.Answer(401), Reply.Answer(302), Reply.Answer(403), Reply.Answer(404), Reply.Answer(417, "Not this.", frappe = true))) assertTrue("$bare", ComputerChanges.unsure(saved(bare), "not_found".takeIf { bare.status == 404 }))
        for (status in listOf(403, 404, 417)) assertFalse("$status", ComputerChanges.unsure(saved(Reply.Answer(status, "No.", mapOf("code" to "not_found"), frappe = true)), "not_found"))
        for (code in listOf("admin_paused", "not_signed_in", "phone_not_confirmed", "signature_invalid", "key_check_unavailable", "no_check_in", SignedDecision.NOT_SIGNED_CODE)) assertTrue(code, ComputerChanges.unsure(saved(Reply.Answer(403, "No.", mapOf("code" to code), frappe = true)), code))
        assertTrue("slow down", ComputerChanges.lost(refused(429, null, null), null))
        assertFalse("not safe: nothing was sent, and nothing goes again", ComputerChanges.lost(result(Outcome.SERVER_FAILED).copy(unsafe = true), null))
        assertFalse(ComputerChanges.lost(result(Outcome.SAVED), null))
        assertFalse(ComputerChanges.lost(result(Outcome.NOT_SIGNED_IN), null))
        for (code in listOf("change_gone", "decision_too_old", "stale_decision", null)) assertFalse("$code", ComputerChanges.lost(result(Outcome.REFUSED), code))
    }

    /** SD24 too: whatever the answer, nothing keeps it to send later; the phone's own settings change is kept as before. */
    @Test
    fun cc7NeverKeptToSendLater() {
        assertFalse(SignedDecision.resends(AdminPhone.SETTING_SET, change.args))
        assertTrue(SignedDecision.resends(AdminPhone.SETTING_SET, change.args - "computer_request"))
        assertTrue("signed all the same", SignedDecision.signs(AdminPhone.SETTING_SET))
        for (method in listOf(ComputerChanges.READ, ComputerChanges.STOP)) assertFalse(method, SignedDecision.signs(method) || SignedDecision.resends(method))
    }

    @Test
    fun cc8NotMe() {
        assertEquals(NotMeSaid(true, "Stopped. Nothing was changed. Someone may be using your computer sign-in."), ComputerChanges.notMe(result(Outcome.SAVED, "code" to "done"), null))
        assertEquals("an answer that says nothing is no stop", NotMeSaid(false, ComputerChanges.NO_ANSWER_YET, again = true), ComputerChanges.notMe(result(Outcome.SAVED), null))
        assertEquals(NotMeSaid(false, ComputerChanges.NO_ANSWER_YET, again = true), ComputerChanges.notMe(result(Outcome.NO_CONNECTION), null))
        assertEquals(NotMeSaid(false, ComputerChanges.GONE), ComputerChanges.notMe(result(Outcome.REFUSED), "change_gone"))
        assertEquals("the sentence of an unknown refusal", NotMeSaid(false, "x"), ComputerChanges.notMe(result(Outcome.REFUSED), null))
    }

    @Test
    fun cc9WhenItWasStarted() {
        assertEquals("You started this at 10:42 on the computer where you signed in at 09:12. If this was not you, tap Not me.", change.started)
        val older = ComputerChanges.read(id, answer("computer_signed_in_at" to "2026-12-23 17:02:00"))!!
        assertEquals("You started this at 10:42 on the computer where you signed in at 23-Dec 17:02. If this was not you, tap Not me.", older.started)
    }
}
