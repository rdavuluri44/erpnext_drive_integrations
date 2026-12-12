package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in NumberCheck.kt, named by the row; answers shaped as API.md's "Mobile number check". */
class NumberCheckTest {
    private val started = mapOf(
        "check" to "PNC-1", "state" to "waiting", "to" to "+919999999999", "code" to "7K3MP2QX", "text" to "ERP 7K3MP2QX",
        "expires_at" to "2026-12-05T06:10:00Z", "expires_in_s" to "300",
    )
    private val status = mapOf("state" to "waiting", "number_verified" to "false", "how" to null, "expires_at" to "2026-12-05T06:10:00Z", "tries_left" to "4", "in_person" to "false")

    private fun row(vararg more: Pair<String, Any?>) = mapOf("user" to "worker@example.com", "employee" to "EMP-1", "person_name" to "Worker One", "number" to "+919999999999", "check" to "PNC-7") + more

    @Test
    fun nc1TheStartAnswer() {
        val read = NumberCheck.start(started)
        assertEquals(CheckStart("PNC-1", "+919999999999", "ERP 7K3MP2QX", "2026-12-05T06:10:00Z", 300), read)
        assertEquals(300L, NumberCheck.start(started + ("expires_in_s" to "300.0"))?.expiresInS)
        for (key in listOf("to", "text", "expires_in_s")) assertNull(key, NumberCheck.start(started - key))
        assertNull(NumberCheck.start(started + ("expires_in_s" to "soon")))
        assertNull(NumberCheck.start(started + ("expires_in_s" to "299.5")))
        // A repeat after the code's time: no code and no text come back.
        assertNull(NumberCheck.start(started - "code" - "text"))
    }

    @Test
    fun nc2TheStatusAnswer() {
        assertEquals(CheckStatus(CheckState.WAITING, false, null, "2026-12-05T06:10:00Z", 4, false), NumberCheck.status(status))
        for ((word, state) in listOf("none" to CheckState.NONE, "matched" to CheckState.MATCHED, "expired" to CheckState.EXPIRED, "wrong_number" to CheckState.WRONG_NUMBER, "pending" to CheckState.UNKNOWN)) {
            assertEquals(word, state, NumberCheck.status(status + ("state" to word))?.state)
        }
        val verified = NumberCheck.status(status + mapOf("state" to "matched", "number_verified" to "true", "how" to "sms", "in_person" to "true", "expires_at" to null))
        assertEquals(CheckStatus(CheckState.MATCHED, true, "sms", null, 4, true), verified)
        assertNull(NumberCheck.status(status + ("tries_left" to "many"))?.triesLeft)
        assertNull(NumberCheck.status(status - "state"))
        assertNull(NumberCheck.status(status + ("state" to " ")))
    }

    @Test
    fun nc3TheSentence() {
        fun of(state: String, inPerson: Boolean = false) = NumberCheck.sentence(CheckStatus(CheckState.of(state), false, null, null, null, inPerson))
        assertEquals(Tone.GOOD to "Your number is verified.", of("matched"))
        assertEquals(Tone.CARE to "The code ran out. Ask for a new one.", of("expired"))
        assertEquals(Tone.WRONG to "The message came from a different number. Use the SIM of the number on your record.", of("wrong_number"))
        assertEquals(Tone.WAITING to "Waiting for your message.", of("waiting"))
        assertEquals(Tone.PLAIN to "Your number is not verified yet.", of("none"))
        assertEquals(Tone.CARE to "The answer has a state this app does not know. Ask your admin.", of("later"))
        // The in-person sentence comes first, whatever the state.
        assertEquals(Tone.CARE to "Your manager will call you to check your number.", of("expired", inPerson = true))
        assertEquals("Checked by your text message.", NumberCheck.howWords("sms"))
        assertEquals("Checked in person by your manager.", NumberCheck.howWords("in_person"))
        assertNull(NumberCheck.howWords(null))
    }

    @Test
    fun nc4StartRefusals() {
        assertEquals("Number checks are not switched on yet.", NumberCheck.startRefusal("number_check_not_configured"))
        assertEquals("There is no mobile number on your record. Ask HR.", NumberCheck.startRefusal("no_number_on_record"))
        assertEquals("Today's tries are used up. Your manager will call you.", NumberCheck.startRefusal("number_check_tries_exceeded"))
        assertEquals(Requests.sentence("request_id_mismatch"), NumberCheck.startRefusal("request_id_mismatch"))
        assertNotNull(NumberCheck.startRefusal("request_id_needed"))
        assertNotNull(NumberCheck.startRefusal("request_id_invalid"))
        assertNull(NumberCheck.startRefusal("something_else"))
        assertNull(NumberCheck.startRefusal(null))
    }

    @Test
    fun nc5TriesLeft() {
        assertEquals("3 tries left today", NumberCheck.tries(3))
        assertEquals("1 try left today", NumberCheck.tries(1))
        assertEquals("No tries left today", NumberCheck.tries(0))
        assertEquals("No tries left today", NumberCheck.tries(-1))
        assertNull(NumberCheck.tries(null))
    }

    @Test
    fun nc6TimeLeft() {
        assertEquals(300L, NumberCheck.secondsLeft(300, 0))
        assertEquals(299L, NumberCheck.secondsLeft(300, 1_000))
        assertEquals(299L, NumberCheck.secondsLeft(300, 1_999))
        assertEquals(0L, NumberCheck.secondsLeft(300, 300_000))
        assertEquals(0L, NumberCheck.secondsLeft(300, 400_000))
        assertEquals(0L, NumberCheck.secondsLeft(-5, 0))
        assertEquals("4 min 59 s left", NumberCheck.leftWords(299))
        assertEquals("5 min 0 s left", NumberCheck.leftWords(300))
        assertEquals("59 s left", NumberCheck.leftWords(59))
        assertEquals("0 s left", NumberCheck.leftWords(0))
        assertEquals("0 s left", NumberCheck.leftWords(-3))
    }

    @Test
    fun nc7TheSms() {
        // Exactly the server's: spaces, small letters and the plus sign all kept; nothing added.
        val odd = started + mapOf("to" to " +91 99999 99999", "text" to "  erp 7k3m-p2qx \n")
        val read = NumberCheck.start(odd)
        assertEquals(" +91 99999 99999", read?.to)
        assertEquals("  erp 7k3m-p2qx \n", read?.text)
        // Only a number the messaging app can take is used: `+` and 6 to 15 digits.
        for (ok in listOf("+919999999999", "919999999999", "+123456", "+123456789012345")) assertTrue(ok, NumberCheck.usableNumber(ok))
        for (bad in listOf("", " +919999999999", "+91 99999 99999", "+12345", "+1234567890123456", "smsto:+919999999999", "abc", "+91-9999")) assertFalse(bad, NumberCheck.usableNumber(bad))
    }

    @Test
    fun nc8TheWaitingList() {
        val one = NumberCheck.pending(listOf(row()))?.single()
        assertEquals(PendingCheck("worker@example.com", "EMP-1", "Worker One", "+919999999999", "PNC-7"), one)
        assertEquals("Worker One", one?.person)
        assertEquals("EMP-1", NumberCheck.pending(listOf(row("person_name" to null)))?.single()?.person)
        assertEquals("Employee without an ID", NumberCheck.pending(listOf(row("person_name" to null, "employee" to null)))?.single()?.person)
        assertFalse(one?.person.orEmpty().contains("@"))
        assertEquals(emptyList<PendingCheck>(), NumberCheck.pending(emptyList<Any>()))
        for (key in listOf("user", "check")) assertNull(key, NumberCheck.pending(listOf(row() - key)))
        assertNull(NumberCheck.pending(null))
        assertNull(NumberCheck.pending("[]"))
        assertNull(NumberCheck.pending(listOf("PNC-7")))
    }

    @Test
    fun nc9TheReason() {
        assertNull(NumberCheck.reasonProblem("Rang."))
        assertNull(NumberCheck.reasonProblem("x".repeat(280)))
        assertNotNull(NumberCheck.reasonProblem("Rang"))
        assertNotNull(NumberCheck.reasonProblem("   ok   "))
        assertNotNull(NumberCheck.reasonProblem("x".repeat(281)))
        val emoji = "😀"
        assertNotNull(NumberCheck.reasonProblem(emoji.repeat(4)))
        assertNull(NumberCheck.reasonProblem(emoji.repeat(5)))
        assertEquals(281, NumberCheck.limit(emoji.repeat(300)).codePointCount(0, NumberCheck.limit(emoji.repeat(300)).length))
    }

    @Test
    fun nc10WhatIsSent() {
        assertEquals(
            mapOf("user" to "worker@example.com", "reason" to "Called at the site office, the phone rang.", "request_id" to "r".repeat(20)),
            NumberCheck.inPersonArgs("worker@example.com", "  Called at the site office, the phone rang. ", "r".repeat(20)),
        )
        assertNull(NumberCheck.inPersonArgs("worker@example.com", "Rang", "r".repeat(20)))
        assertEquals(NumberCheck.inPersonKey("a@example.com", "Rang. "), NumberCheck.inPersonKey("a@example.com", "Rang."))
        assertTrue(NumberCheck.inPersonKey("a@example.com", "Rang.") != NumberCheck.inPersonKey("b@example.com", "Rang."))
    }

    @Test
    fun nc11InPersonAnswers() {
        assertTrue(NumberCheck.inPersonDone(mapOf("code" to "done", "check" to "PNC-7", "user" to "worker@example.com", "state" to "matched", "how" to "in_person")))
        assertFalse(NumberCheck.inPersonDone(mapOf("state" to "matched", "how" to "sms")))
        assertFalse(NumberCheck.inPersonDone(emptyMap()))
        assertEquals("This person is no longer there. Refresh the list.", NumberCheck.inPersonRefusal("not_found"))
        assertEquals("You cannot check your own number.", NumberCheck.inPersonRefusal("own_request"))
        assertEquals("Only the person's project manager or the admin checks this.", NumberCheck.inPersonRefusal("not_allowed"))
        assertEquals("There is no mobile number on this person's record. HR adds it.", NumberCheck.inPersonRefusal("no_number_on_record"))
        assertEquals("This number is verified already. Refresh the list.", NumberCheck.inPersonRefusal("already_verified"))
        assertEquals("Give the reason in 5 to 280 characters.", NumberCheck.inPersonRefusal("reason_needed"))
        // The device refusals of every verify, and the request-ID ones, are shared.
        assertEquals(Presence.refusal("phone_only"), NumberCheck.inPersonRefusal("phone_only"))
        assertEquals(Requests.sentence("in_progress"), NumberCheck.inPersonRefusal("in_progress"))
        assertNull(NumberCheck.inPersonRefusal("something_else"))
        assertTrue(NumberCheck.stale("not_found"))
        assertTrue(NumberCheck.stale("already_verified"))
        assertFalse(NumberCheck.stale("not_allowed"))
    }
}
