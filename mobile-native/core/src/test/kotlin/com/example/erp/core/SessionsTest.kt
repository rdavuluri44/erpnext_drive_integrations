package com.example.erp.core

import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneOffset
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Sessions.kt (KS rows), answers shaped as API.md P183 gives them. */
class SessionsTest {
    private fun row(vararg more: Pair<String, Any?>) = mapOf("id" to "abcdefghijkl", "device" to "qr", "started" to "2026-12-05T06:10:00Z", "last_used" to "2026-12-05T06:40:00Z") + more

    private fun result(outcome: Outcome, sentence: String = "x", fields: Map<String, String?> = emptyMap()) = SaveResult(outcome, sentence, Trace("t", "a", 0L, emptyList()), fields)

    @Test
    fun ks1_theSessionsAreReadStrictly() {
        val list = Sessions.sessions(mapOf("sessions" to listOf(row(), row("id" to "mnopqrstuvwx", "device" to "tablet", "last_used" to null)), "count" to 2))!!
        assertEquals(listOf(Device.QR, Device.TABLET), list.map { it.device })
        assertEquals(Instant.parse("2026-12-05T06:10:00Z"), list[0].started)
        assertEquals(Instant.parse("2026-12-05T06:40:00Z"), list[0].lastUsed)
        assertNull(list[1].lastUsed)
        assertEquals(emptyList<OtherSession>(), Sessions.sessions(mapOf("sessions" to emptyList<Any>(), "count" to 0)))
        assertNull(Sessions.sessions(mapOf("count" to 0)))
        for (bad in listOf(row() - "id", row() - "device", row() - "started", row("started" to "yesterday"), row("last_used" to "2026-12-05 06:40:00"),
            // A time outside the years 2000 to 2200 is no time here (it could not be put on the phone's clock).
            row("started" to "+1000000000-06-01T00:00:00Z"), row("last_used" to "+1000000000-06-01T00:00:00Z"), row("started" to "1999-12-31T23:59:59Z"), row("started" to "2200-01-01T00:00:01Z"),
        )) assertNull(bad.toString(), Sessions.sessions(mapOf("sessions" to listOf(bad))))
        // The line is on the phone's clock, never the raw text.
        val now = LocalDateTime.of(2026, 12, 5, 12, 0)
        assertEquals("Started today, 06:10, last used today, 06:40.", Sessions.line(list[0], now, ZoneOffset.UTC))
        assertEquals("Started today, 06:10.", Sessions.line(list[1], now, ZoneOffset.UTC))
    }

    @Test
    fun ks2_everyDeviceHasFixedWords() {
        assertEquals("A computer signed in by this phone's QR code", Device.of("qr").words)
        assertEquals("A tablet", Device.of("tablet").words)
        assertEquals("An Apple sign-in", Device.of("apple").words)
        assertEquals("Another sign-in", Device.of("other").words)
        assertEquals(Device.UNKNOWN, Device.of("laptop <b>x</b>"))
        assertEquals("Another sign-in", Device.of(null).words)
    }

    @Test
    fun ks3_endSendsTheRequestIdOnly() {
        assertEquals(mapOf("request_id" to "r1"), Sessions.endArgs("r1"))
        assertEquals("End all other sign-ins of your account. This phone stays signed in.", Sessions.END_QUESTION)
    }

    @Test
    fun ks4_theAnswerIsSaidInFixedSentences() {
        val two = Sessions.ended(mapOf("ended" to listOf(row(), row()), "not_ended" to listOf("signin_service", "tablet_block"), "tablet_blocked" to "false", "cancelled_requests" to "3"))!!
        assertEquals(Ended(2, 3, listOf("signin_service", "tablet_block"), false), two)
        assertEquals(
            listOf(
                "2 other sign-ins were ended. This phone stays signed in.",
                "3 approvals sent to this phone were cancelled.",
                "The login service could not be asked, so sign-ins to the other applications may stay until they expire. The admin has been told.",
                "The tablet's key could not be blocked. The admin has been told.",
            ),
            Sessions.sentences(two),
        )
        val one = Sessions.ended(mapOf("ended" to listOf(row()), "not_ended" to emptyList<String>(), "tablet_blocked" to true, "cancelled_requests" to 1))!!
        assertEquals(listOf("1 other sign-in was ended. This phone stays signed in.", "1 approval sent to this phone was cancelled.", Sessions.TABLET_BLOCKED), Sessions.sentences(one))
        assertEquals(listOf("No other sign-in was open. Nothing was ended."), Sessions.sentences(Sessions.ended(mapOf("ended" to emptyList<Any>()))!!))
        assertEquals("The login service signed out the second devices only, not the other applications. The admin has been told.", Sessions.notEnded("other_apps"))
        assertEquals("Something could not be ended. The admin has been told.", Sessions.notEnded("<script>"))
        // Damaged: no list, a code that is not text, a count that is not one.
        assertNull(Sessions.ended(mapOf("count" to 2)))
        assertNull(Sessions.ended(mapOf("ended" to emptyList<Any>(), "not_ended" to listOf(3))))
        assertNull(Sessions.ended(mapOf("ended" to emptyList<Any>(), "cancelled_requests" to "many")))
    }

    @Test
    fun ks5_theKillSwitchsRefusals() {
        assertEquals(Said("1 other sign-in was ended. This phone stays signed in.", true), Sessions.said(result(Outcome.SAVED), null, Ended(1, 0, emptyList(), false)))
        assertEquals(Said(Sessions.DONE_UNREAD, true), Sessions.said(result(Outcome.SAVED), null, null))
        // A repeat (the first answer again): said so, before what was done.
        assertEquals(Said("This was your earlier request. 1 other sign-in was ended. This phone stays signed in.", true), Sessions.said(result(Outcome.SAVED, fields = mapOf("repeated" to "true")), null, Ended(1, 0, emptyList(), false)))
        assertEquals("An earlier request to end the other sign-ins got no answer. Try again: it is the same request, so nothing is done twice.", Sessions.EARLIER_UNANSWERED)
        assertTrue(Sessions.said(result(Outcome.REFUSED), "in_progress", null).keepId)
        assertEquals(Said(Sessions.PHONE_ONLY, false), Sessions.said(result(Outcome.REFUSED), "phone_only", null))
        assertEquals(Said(Requests.sentence("request_id_used")!!, false), Sessions.said(result(Outcome.REFUSED), "request_id_used", null))
        assertEquals(Said(Sessions.SIGNED_OUT, false), Sessions.said(result(Outcome.NOT_SIGNED_IN), null, null))
        // Never the server's own text.
        assertEquals(Said(Sessions.REFUSED, false), Sessions.said(result(Outcome.REFUSED, "server words"), "strange", null))
        assertEquals(Said(Sessions.REFUSED, false), Sessions.said(result(Outcome.NOT_ALLOWED, "server words"), null, null))
        assertEquals(Said(NO_ANSWER, false, keepId = true), Sessions.said(result(Outcome.NO_CONNECTION, NO_ANSWER), null, null))
        assertEquals(Said(NO_ANSWER, false, keepId = true), Sessions.said(result(Outcome.SERVER_FAILED, NO_ANSWER), null, null))
    }

    @Test
    fun ks6_tabletAllowsFields() {
        assertEquals(mapOf("user" to "person@example.com", "reason" to "Tablet back from repair.", "request_id" to "r2"), Sessions.tabletArgs(" person@example.com ", "Tablet back from repair. ", "r2"))
        assertNull(Sessions.tabletArgs("", "Tablet back from repair.", "r2"))
        assertNull(Sessions.tabletArgs("two words", "Tablet back from repair.", "r2"))
        assertNull(Sessions.tabletArgs("person@example.com", "Back", "r2"))
        assertNull(Sessions.tabletArgs("person@example.com", "x".repeat(1001), "r2"))
        assertEquals("Give the person's user ID, without spaces.", Sessions.tabletProblem("  ", "Tablet back from repair."))
        assertEquals(Presence.REASON_SHORT, Sessions.tabletProblem("person@example.com", "Back"))
        assertEquals(Sessions.tabletKey("a@example.com", "Why "), Sessions.tabletKey(" a@example.com", "Why"))
        assertEquals("Allow the tablet of a@example.com again. Reason: Repaired́", Sessions.tabletQuestion("a@example.com", "Repaired́​"))
    }

    @Test
    fun ks7_tabletAllowsAnswers() {
        assertEquals(Said(Sessions.TABLET_DONE, true), Sessions.tabletSaid(result(Outcome.SAVED, fields = mapOf("code" to "done", "tablet_blocked" to "false")), null))
        // Done only when the answer says `done`: any other 2xx is not known, never said as done.
        for (other in listOf(emptyMap(), mapOf("code" to "queued"), mapOf<String, String?>("code" to null))) assertEquals(Said(Sessions.TABLET_UNREAD, false, keepId = true), Sessions.tabletSaid(result(Outcome.SAVED, fields = other), null))
        val expected = mapOf(
            "not_allowed" to "Only the admin allows a tablet again, on their key phone. Nothing was changed.",
            "own_request" to "You cannot allow your own tablet. Ask another admin. Nothing was changed.",
            "reason_needed" to "Give the reason in 5 to 1,000 characters.",
            "not_found" to "No such user was found. Nothing was changed.",
            "signin_service_error" to "The login service could not do it. Nothing was changed. Try again later.",
            "phone_only" to Sessions.PHONE_ONLY,
            "apple_pay_limit" to Sessions.PHONE_ONLY,
            "no_check_in" to "Check in for today first. Nothing was changed.",
            "away_today" to "You are absent or on leave today, so this was refused. Nothing was changed.",
            "key_suspended" to "Your own key is suspended. Ask HR or another admin. Nothing was changed.",
            "request_id_mismatch" to Requests.sentence("request_id_mismatch")!!,
        )
        for ((code, sentence) in expected) assertEquals(code, Said(sentence, false), Sessions.tabletSaid(result(Outcome.REFUSED, "server words"), code))
        assertTrue(Sessions.tabletSaid(result(Outcome.REFUSED), "in_progress").keepId)
        assertEquals(Said(Sessions.REFUSED, false), Sessions.tabletSaid(result(Outcome.REFUSED, "server words"), "strange"))
        assertEquals("P311: a phone clock ahead is said as such", Said("server words", false), Sessions.tabletSaid(result(Outcome.REFUSED, "server words", mapOf("code" to SignedDecision.EXPIRED_CODE, "reason" to SignedDecision.CLOCK_AHEAD)), null))
        assertEquals(Said(Sessions.SIGNED_OUT, false), Sessions.tabletSaid(result(Outcome.NOT_SIGNED_IN), null))
        assertEquals(Said(NO_ANSWER, false, keepId = true), Sessions.tabletSaid(result(Outcome.NO_CONNECTION, NO_ANSWER), null))
    }
}
