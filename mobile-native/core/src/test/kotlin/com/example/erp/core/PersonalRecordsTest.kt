package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in PersonalRecords.kt (OR rows). */
class PersonalRecordsTest {
    private val asked: Map<String, Any?> = mapOf(
        "name" to "PDC-1", "kind" to "record", "state" to "Waiting", "administrator" to "admin@example.com", "administrator_name" to "Meena",
        "reason" to "Bank asks for the slip", "record_type" to "Salary Slip", "record_name" to "SAL-0001", "whose" to "Ravi", "creation" to "2026-12-27 10:42:07.123456",
    )
    private val running = asked + mapOf("name" to "PDC-2", "state" to "Open", "ends_at" to "2026-12-27 11:30:00")

    private fun read(vararg rows: Map<String, Any?>, minutes: String? = null) = PersonalRecords.read(rows.toList(), emptyList<Any>(), minutes)!!
    private fun one(vararg change: Pair<String, Any?>) = read(asked + change).waiting.single()
    private val trace = Tracer().start("one-record-request-1", "a")
    private fun answer(outcome: Outcome, vararg fields: Pair<String, String?>) = SaveResult(outcome, "The app's words.", trace, mapOf(*fields))

    @Test
    fun or1_onlyRecordsAndNothingGuessed() {
        val all = PersonalRecords.read(listOf(asked), listOf(running, running + mapOf("name" to "PDC-3", "kind" to "window")), null)!!
        assertEquals(listOf("PDC-1"), all.waiting.map { it.name })
        assertEquals("a window stays on the computer", listOf("PDC-2"), all.open.map { it.name })
        for (bad in listOf("name" to null, "name" to " ", "kind" to "window", "kind" to null, "state" to "Open", "state" to "Later", "state" to null, "record_type" to null, "record_name" to "", "reason" to " ", "reason" to null)) {
            assertEquals("$bad", emptyList<RecordRequest>(), read(asked + bad).waiting)
        }
        assertEquals("a row that is no row", emptyList<RecordRequest>(), PersonalRecords.read(listOf("x", null), emptyList<Any>(), null)!!.waiting)
        assertEquals("an open one can be ended without its reason", 1, PersonalRecords.read(emptyList<Any>(), listOf(running - "reason"), null)!!.open.size)
        // A damaged row is said; a window, which stays on the computer, is not damage.
        assertFalse(all.unread)
        assertFalse(PersonalRecords.read(listOf(asked + ("kind" to "window")), emptyList<Any>(), null)!!.unread)
        for (bad in listOf("name" to null, "kind" to null, "state" to "Later", "record_name" to "", "reason" to null)) assertTrue("$bad", read(asked + bad).unread)
        assertTrue(PersonalRecords.read(listOf("x"), emptyList<Any>(), null)!!.unread)
        assertTrue(PersonalRecords.read(emptyList<Any>(), listOf(running - "record_type"), null)!!.unread)
        assertNull(PersonalRecords.read(null, emptyList<Any>(), null))
        assertNull(PersonalRecords.read(emptyList<Any>(), "x", null))
    }

    @Test
    fun or2_whoseRecordIsSaidOrThatItIsNotShown() {
        assertEquals("This record is about Ravi.", PersonalRecords.about(one()))
        assertEquals("About Ravi. Asked on 27-Dec-26 at 10:42.", PersonalRecords.rowText(one()))
        assertEquals("Let Meena read Salary Slip SAL-0001, about Ravi. Reason: Bank asks for the slip", PersonalRecords.signs(one(), yes = true))
        assertEquals("Do not let Meena read Salary Slip SAL-0001, about Ravi", PersonalRecords.signs(one(), yes = false))
        val without = listOf(read(asked - "whose").waiting.single()) + listOf(null, " ", 7, "ravi@example.com", "\u202E\u200B").map { one("whose" to it) }
        for (row in without) {
            assertNull(row.whose)
            assertEquals("This record is about several people, or the name is not shown.", PersonalRecords.about(row))
            assertEquals("Asked on 27-Dec-26 at 10:42.", PersonalRecords.rowText(row))
            assertEquals("Let Meena read Salary Slip SAL-0001, name not shown. Reason: Bank asks for the slip", PersonalRecords.signs(row, yes = true))
            assertEquals("Do not let Meena read Salary Slip SAL-0001, name not shown", PersonalRecords.signs(row, yes = false))
        }
        // A long number stands whole on the page; the fingerprint question keeps its one short line.
        val long = one("record_name" to "HR-SLIP-" + "7".repeat(120) + "-LAST")
        for (words in listOf(PersonalRecords.question(long), PersonalRecords.rowTitle(long), PersonalRecords.record(long))) assertTrue(words, "-LAST" in words)
        assertFalse("-LAST" in PersonalRecords.signs(long, yes = true))
        assertEquals("cleaned as other names", "Ravi Kumar", one("whose" to "Ravi\n\u202E\u0007Kumar").whose)
    }

    /** `person_is`: said before the yes, in the fingerprint question before the reason; the no tells nobody anything. */
    @Test
    fun or2_whoIsNotToldIsSaidBeforeTheYes() {
        val left = "Ravi has left. They will not be told."
        val asker = "By the staff record, Ravi is the same person as Meena. Nobody will be told."
        for ((value, words) in listOf("left" to left, "asker" to asker)) {
            val row = one("person_is" to value)
            assertEquals(words, PersonalRecords.notTold(row))
            assertEquals("Let Meena read Salary Slip SAL-0001, about Ravi. $words Reason: Bank asks for the slip", PersonalRecords.signs(row, yes = true))
            assertEquals("Do not let Meena read Salary Slip SAL-0001, about Ravi", PersonalRecords.signs(row, yes = false))
            assertNull("no name: nothing", PersonalRecords.notTold(one("person_is" to value, "whose" to null)))
        }
        assertEquals("By the staff record, Ravi is the same person as an administrator. Nobody will be told.", PersonalRecords.notTold(one("person_is" to "asker", "administrator_name" to null)))
        for (no in listOf(null, "", "Left", "moved", 1, true)) {
            assertNull("$no", PersonalRecords.notTold(one("person_is" to no)))
            assertEquals("$no: as without it", one(), one("person_is" to no))
        }
    }

    @Test
    fun or3_whoAsksByNameElseByAddress() {
        fun said(row: RecordRequest) = listOf(
            PersonalRecords.rowTitle(row), PersonalRecords.question(row), PersonalRecords.yes(row), PersonalRecords.signs(row, true), PersonalRecords.signs(row, false),
            PersonalRecords.openText(row), PersonalRecords.endQuestion(row),
        )
        assertEquals("Meena asks. Salary Slip SAL-0001", PersonalRecords.rowTitle(one()))
        for (words in said(one())) assertFalse("a name stands without the address: $words", "@" in words)
        // Without a staff record: the address, whole, also a long one, on the page and in the fingerprint question.
        for (address in listOf("admin@example.com", "a".repeat(64) + "@a-long-name-of-a-company.example.com")) {
            for (words in said(one("administrator_name" to address))) assertTrue(words, address in words)
        }
        assertEquals("cleaned as other names", "admin@example.com", one("administrator_name" to "\u202Eadmin@example.com\n").asker)
        for (row in listOf(one("administrator_name" to null), one("administrator_name" to 7), one("administrator_name" to " "))) {
            for (words in said(row)) assertTrue(words, "admin" in words && "@" !in words)
            assertEquals("Yes, let an administrator read it", PersonalRecords.yes(row))
            assertEquals("Do not let an administrator read Salary Slip SAL-0001, about Ravi", PersonalRecords.signs(row, false))
        }
    }

    @Test
    fun or4_timesWithABlankOrAT() {
        val at = LocalDateTime.of(2026, 12, 27, 11, 30, 5)
        for (text in listOf("2026-12-27 11:30:05", "2026-12-27T11:30:05", "2026-12-27T11:30:05.123456", " 2026-12-27 11:30:05.1 ")) assertEquals(text, at, PersonalRecords.time(text))
        for (text in listOf(null, "", " ", "later", "2026-12-27")) assertNull("$text", PersonalRecords.time(text))
        val open = PersonalRecords.read(emptyList<Any>(), listOf(running, running - "ends_at"), null)!!.open
        assertEquals("Meena can read it until 11:30.", PersonalRecords.openText(open[0]))
        assertEquals("Meena can read it now.", PersonalRecords.openText(open[1]))
        assertEquals("About Ravi.", PersonalRecords.rowText(one("creation" to null)))
    }

    @Test
    fun or5_theMinutesOnlyWhenTheyAreSane() {
        assertEquals("Read only, and only this one record. It ends by itself after 60 minutes.", PersonalRecords.limits(read(asked, minutes = "60").minutes))
        assertEquals(5, read(asked, minutes = "5").minutes)
        for (bad in listOf(null, "", "4", "61", "-60", "0", "30.5", "soon")) {
            assertNull("$bad", read(asked, minutes = bad).minutes)
            assertEquals("Read only, and only this one record. It ends by itself.", PersonalRecords.limits(read(asked, minutes = bad).minutes))
        }
    }

    @Test
    fun or6_theArgumentsAndNoHoldBack() {
        assertEquals(mapOf("case" to "PDC-1", "approve" to "1"), PersonalRecords.args(one(), yes = true))
        assertEquals(mapOf("case" to "PDC-1", "approve" to "0"), PersonalRecords.args(one(), yes = false))
        assertEquals(mapOf("case" to "PDC-1"), PersonalRecords.endArgs(one()))
        assertEquals("each answer its own request ID", 3, setOf(PersonalRecords.key(one(), true), PersonalRecords.key(one(), false), PersonalRecords.endKey(one())).size)
    }

    @Test
    fun or7_aRefusalInWordsNeverACode() {
        val bare = mapOf(
            "hr_head_only" to "Only the HR Head can answer this. Nothing was changed.",
            "own_request" to "You cannot answer your own request. Nothing was changed.",
            "owner_only" to "Only the owner can do this. Nothing was changed.",
            "no_hr_head" to "There is no HR Head who can answer. Ask the owner to name one. Nothing was changed.",
            "phone_only" to "Do this in the phone app, with your fingerprint. Nothing was changed.",
            "phone_not_confirmed" to "Your phone is not set up for this yet. Nothing was changed.",
            "case_closed" to "Somebody has answered this request already, or it is over.",
            "case_unknown" to "This request is not there any more.",
            "record_not_found" to "This request is not there any more.",
            "administrator_unknown" to "The person who asked is not an active administrator any more. Nothing was changed.",
            "administrator_no_approval" to "An administrator cannot answer this. Nothing was changed.",
            "hold_not_ready" to "This could not be done. Nothing was changed.",
            "server_only" to "This could not be done. Nothing was changed.",
            "signature_expired" to "The time is over. Look at the list to see what counts now.",
            "decision_too_old" to "The time is over. Look at the list to see what counts now.",
            "stale_decision" to "The time is over. Look at the list to see what counts now.",
            "a_new_code" to "This could not be done. Nothing was changed.",
            "no_check_in" to "Check in for today first, then do this.",
        )
        for ((code, words) in bare) assertEquals(code, words, PersonalRecords.refusal(code, code))
        for (code in bare.keys + setOf("signature_needed", "signature_invalid", "signature_mismatch", "signature_expired", "decision_too_old", "stale_decision", "away_today", "key_suspended", "signin_service_error", "request_id_used")) {
            for (said in listOf(null, code, " $code ")) PersonalRecords.refusal(code, said).let { assertTrue("$code: $it", '_' !in it && ' ' in it && "null" !in it) }
        }
        assertEquals("the asker by name", "Meena is not an active administrator any more. Nothing was changed.", PersonalRecords.refusal("administrator_unknown", null, one().asker))
        // An agreed text comes from the server, so its words count.
        for (code in listOf("hr_head_only", "own_request", "owner_only", "phone_only", "signature_invalid", "server_only")) assertEquals(code, "The server's own words.", PersonalRecords.refusal(code, "The server's own words."))
        // After a lost answer the yes may stand: the server's "nothing was decided" is not repeated.
        assertEquals(PersonalRecords.TOO_LATE, PersonalRecords.refusal("signature_expired", "The server's own words."))
        assertEquals("a code nobody knows: never the server's text for it", PersonalRecords.NOT_DONE, PersonalRecords.refusal("a_new_code", "Something else."))
        assertEquals("no code: the words there are", "You are signed out.", PersonalRecords.refusal(null, "You are signed out."))
        assertEquals(PersonalRecords.NOT_DONE, PersonalRecords.refusal(null, "case_closed"))
        for (code in listOf("hr_head_only", "own_request", "owner_only", "case_closed", "case_unknown", "decision_too_old", "stale_decision", "signature_expired")) assertTrue(code, PersonalRecords.leaves(code))
        for (code in listOf(null, "no_check_in", "signature_invalid", "phone_only")) assertFalse("$code", PersonalRecords.leaves(code))
    }

    @Test
    fun or8_theAnswer() {
        fun said(vararg fields: Pair<String, String?>) = PersonalRecords.result(one(), mapOf(*fields))
        assertEquals(true to "Done. Meena can read this record until 11:30.", said("code" to "done", "state" to "Open", "until" to "2026-12-27T11:30:00.123456"))
        assertEquals(true to "Done. Meena cannot read this record.", said("code" to "done", "state" to "Refused"))
        for (bad in listOf(said("code" to "done", "state" to "Open"), said("code" to "done"), said("state" to "Refused"), said())) assertEquals(false to "The answer could not be read. Read the list again.", bad)
    }

    @Test
    fun or9_theEnd() {
        assertEquals(NotMeSaid(true, "Ended. Meena can no longer read this record."), PersonalRecords.ended(one(), answer(Outcome.SAVED, "code" to "done", "state" to "Ended"), null))
        val again = NotMeSaid(false, "No answer yet. The app asks again by itself.", again = true)
        assertEquals(again, PersonalRecords.ended(one(), answer(Outcome.NO_CONNECTION), null))
        assertEquals("still open", again, PersonalRecords.ended(one(), answer(Outcome.SAVED, "code" to "done", "state" to "Open"), null))
        assertEquals(NotMeSaid(false, PersonalRecords.CANNOT_END), PersonalRecords.ended(one(), answer(Outcome.NOT_ALLOWED), "case_unknown"))
        assertEquals(NotMeSaid(false, "The app's words."), PersonalRecords.ended(one(), answer(Outcome.NOT_SIGNED_IN), null))
        // After a lost try only a refusal of the call itself tells that nothing was ended.
        assertEquals(NotMeSaid(false, PersonalRecords.TOO_LATE), PersonalRecords.ended(one(), answer(Outcome.NOT_SIGNED_IN), null, lostOne = true))
        assertEquals(NotMeSaid(false, PersonalRecords.CANNOT_END), PersonalRecords.ended(one(), answer(Outcome.NOT_ALLOWED).copy(coded = true), "case_unknown", lostOne = true))
        assertTrue(PersonalRecords.ends(one()))
        assertFalse("somebody else answers it", PersonalRecords.ends(one("whose" to null)))
        assertTrue("the server says it: about several people", PersonalRecords.ends(one("whose" to null, "may_end" to true)))
        assertFalse("the server says no", PersonalRecords.ends(one("may_end" to false)))
        assertFalse("no clear yes or no: as without the field", PersonalRecords.ends(one("whose" to null, "may_end" to "yes")))
    }

    @Test
    fun or11_itsAlertAndInboxRowOpenItsOwnPage() {
        val row = WaitingItem("0123456789abcdef0123456789abcdef", "approval", null, Approvals.PERSONAL_CASE, "PDC-1", null, null, null)
        assertEquals("Personal Data Case", row.doctype)
        assertEquals(Lead.READ_RECORD, Approvals.lead(row.doctype))
        assertFalse("never the page of the other approvals", OtherApprovals.opensHere(row))
        assertFalse(Approvals.opensHere(row))
        assertTrue("it waits for this person", Approvals.counted(row))
        assertEquals("Read one personal record", Approvals.heading(row))
        assertEquals("Answer this under More, Read one personal record.", Approvals.notHere(row, null))
    }

    @Test
    fun or10_signedAndNeverKept() {
        assertTrue(SignedDecision.signs(PersonalRecords.DECIDE))
        assertFalse("only its open page sends it again", SignedDecision.resends(PersonalRecords.DECIDE))
        for (method in listOf(PersonalRecords.LIST, PersonalRecords.END)) assertFalse("$method only reads, or only takes away", SignedDecision.signs(method))
        assertEquals(listOf("C71", "C72"), Outbox.ROUTES.filter { it.method in setOf(PersonalRecords.DECIDE, PersonalRecords.END) }.map { it.row })
        for (method in listOf(PersonalRecords.LIST, PersonalRecords.DECIDE, PersonalRecords.END)) {
            assertFalse(method, Outbox.keeps(method))
            assertFalse(method, OfflineCopies.keeps(method, emptyMap()))
        }
    }
}
