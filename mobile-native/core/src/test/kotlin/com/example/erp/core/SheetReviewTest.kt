package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in [SheetReview] (b72), with made-up data. */
class SheetReviewTest {
    /** Every warning field present and plain: the row's warnings are known and none shows. */
    private val plain = SheetReview.WARNING_FIELDS.associateWith { null as Any? }

    private fun row(name: String, mine: Any? = true, revision: Any? = 2, extra: Map<String, Any?> = emptyMap(), warnings: Map<String, Any?> = plain) = mapOf(
        "name" to name, "employee_name" to "Worker $name", "site" to "SITE-A", "attendance_date" to "2026-12-01", "shift" to "SHIFT-DAY",
        "attendance_status" to "Present", "state" to "Submitted", "revision" to revision, "can_review" to mine,
    ) + warnings + extra

    private val rows = SheetReview.rows(listOf(row("A"), row("B", revision = "5"), row("C", mine = false), row("D", revision = null)))!!
    private fun trace() = Trace("", "", 0, emptyList())
    private val ab = listOf("A" to Verdict.APPROVE, "B" to Verdict.APPROVE)
    private val a = listOf("A" to Verdict.APPROVE)

    @Test
    fun s1_rowsAreReadAsTheEntryPageAndADamagedRowMakesTheSheetUnreadable() {
        assertEquals(listOf("A", "B", "C", "D"), rows.map { it.name })
        assertEquals(5, rows[1].revision)
        assertEquals("Worker A", rows[0].page.employeeName)
        assertNull(SheetReview.rows(listOf(row("A"), mapOf("name" to "B"))))
        assertNull(SheetReview.rows(listOf("not a row")))
        assertNull(SheetReview.rows(null))
        assertEquals(emptyList<SheetReview.Row>(), SheetReview.rows(emptyList<Any>()))
    }

    @Test
    fun s2_rowsIMayNotDecideOrWithoutARevisionAreNeverCountedOrSent() {
        assertEquals(listOf("A", "B"), SheetReview.mine(rows).map { it.name })
        assertEquals(listOf("A", "B"), SheetReview.mine(rows + rows.first()).map { it.name })
        assertEquals(SheetReview.MOST, SheetReview.mine(List(250) { rows[0].copy(page = rows[0].page.copy(name = "N$it")) }).size)
    }

    @Test
    fun s3_theCallNamesEachEntryWithItsRevisionAndItsOwnDecision() {
        val mine = SheetReview.mine(rows)
        val args = SheetReview.args(listOf(mine[0] to Verdict.APPROVE, mine[1] to Verdict.REJECT), "req-0000000000000001", "SITE-A")
        assertEquals("""[{"name":"A","revision":2,"decision":"Approve"},{"name":"B","revision":5,"decision":"Reject"}]""", args["names"])
        assertTrue("SD11: the revision shown is in the signed body", "\\\"revision\\\":2" in SignedDecision.body(args))
        // P315: no decision at the top, so an older server refuses the whole call and can never approve a rejected one.
        assertFalse("decision" in args)
        assertEquals("req-0000000000000001", args["request_id"])
        assertFalse("remarks" in args)
        // The site: the server refuses the whole list when an entry is of another site.
        assertEquals("SITE-A", args["site"])
        assertTrue("\"site\":\"SITE-A\"" in SignedDecision.body(args))
    }

    @Test
    fun theOneStepSheetIsOfferedOnlyByAServerThatTakesIt() {
        assertTrue(SheetReview.served("0d1b73eaf3e8"))
        assertFalse("P315 before the server checked the site", SheetReview.served("43c4b34fe2cb"))
        assertTrue("an unknown, newer server is tried", SheetReview.served("ffffffffffff"))
        assertFalse("the owner's main before P315", SheetReview.served("020a21ee72f5"))
        assertFalse(SheetReview.served("16a549d1e82a"))
        assertFalse("not read: not offered", SheetReview.served(null))
        for (c in SheetReview.CONTRACTS) assertTrue(c in SignIn.KNOWN_CONTRACTS)
    }

    @Test
    fun s4_theSameSheetHasTheSameKeyAndAnyChangeAnother() {
        val mine = SheetReview.mine(rows).map { it to Verdict.APPROVE }
        assertEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", mine.reversed()))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", listOf(mine[0], mine[1].first.copy(page = mine[1].first.page.copy(revision = 6)) to Verdict.APPROVE)))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", listOf(mine[0], mine[1].first to Verdict.REJECT)))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-A", mine.take(1)))
        assertNotEquals(SheetReview.idKey("SITE-A", mine), SheetReview.idKey("SITE-B", mine))
    }

    @Test
    fun s5_allDone() {
        val got = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done", "state" to "Approved"), mapOf("name" to "B", "ok" to true, "code" to "done", "state" to "Approved")), ab)
        assertTrue(SheetReview.allDone(got))
        assertEquals("Done: 2 approved.", SheetReview.summary(got))
        val mixed = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done", "state" to "Approved"), mapOf("name" to "B", "ok" to true, "code" to "done", "state" to "Rejected")), listOf("A" to Verdict.APPROVE, "B" to Verdict.REJECT))
        assertEquals(listOf("Approved.", "Rejected."), mixed.map { it.sentence })
        assertEquals("Done: 1 approved, 1 rejected.", SheetReview.summary(mixed))
        assertEquals("Done: 1 rejected.", SheetReview.summary(mixed.drop(1)))
        // Review (1e3313e56): the line follows the state the server answers, not the decision sent.
        val other = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done", "state" to "Approved")), listOf("A" to Verdict.REJECT)).single()
        assertEquals(SheetReview.Result("A", false, SheetReview.NOT_TOLD_REJECTED, told = false, verdict = Verdict.REJECT), other)
        assertEquals(SheetReview.NOT_TOLD_REJECTED, SheetReview.results(null, listOf("A" to Verdict.REJECT)).single().sentence)
        assertEquals(SheetReview.NOT_TOLD, SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done")), a).single().sentence)
        assertEquals("1 with no answer: the app cannot tell whether it was rejected. Read the sheet again.", SheetReview.summary(listOf(other)))
    }

    /** S9 (P315): the line about missing answers follows what was chosen for those workers. */
    @Test
    fun s9_theLineAboutMissingAnswersNamesWhatWasChosen() {
        fun said(vararg v: Verdict) = SheetReview.summary(SheetReview.results(null, v.mapIndexed { i, x -> "E$i" to x }))
        assertEquals("1 with no answer: the app cannot tell whether it was approved. Read the sheet again.", said(Verdict.APPROVE))
        assertEquals("2 with no answer: the app cannot tell whether they were rejected. Read the sheet again.", said(Verdict.REJECT, Verdict.REJECT))
        assertEquals("2 with no answer: the app cannot tell whether they were decided as you chose. Read the sheet again.", said(Verdict.APPROVE, Verdict.REJECT))
    }

    @Test
    fun s6_partial() {
        val got = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done", "state" to "Approved"), mapOf("name" to "B", "ok" to false, "code" to "refused", "rule" to "not_ready")), ab)
        assertEquals(listOf(true, false), got.map { it.done })
        assertFalse(SheetReview.allDone(got))
        assertEquals("Done: 1 approved.\n1 not decided: see why below.", SheetReview.summary(got))
        assertEquals("This is not ready for a decision yet. Nothing was decided.", got[1].sentence)
    }

    @Test
    fun s7_everyRefusalCodeAndRuleHasItsOwnWordsAndTheSentenceDecidesNothing() {
        val words = mapOf(
            ("changed" to "changed") to "This changed after you opened it. Nothing was decided. Look at it again.",
            ("changed" to null) to "This changed after you opened it. Nothing was decided. Look at it again.",
            ("not_allowed" to null) to "You may not decide this one. Nothing was decided.",
            ("not_allowed" to "not_approver") to "You are not an approver of this site. Nothing was decided.",
            ("not_allowed" to "own_record") to "You cannot decide your own attendance, or an entry you recorded or verified. Nothing was decided.",
            ("refused" to "own_record") to "You cannot decide your own attendance, or an entry you recorded or verified. Nothing was decided.",
            ("refused" to "not_ready") to "This is not ready for a decision yet. Nothing was decided.",
            ("refused" to "attendance_exists") to "HR attendance for this worker, day and shift already exists. Nothing was decided or overwritten. Ask HR.",
            ("refused" to "not_found") to "This could not be found. It may be gone. Nothing was decided.",
            ("refused" to "employee_inactive") to "This worker is no longer active. Nothing was decided.",
            ("refused" to "remarks_too_long") to "The remark is too long: at most 2,000 characters.",
            ("refused" to "return_off") to "The company system does not take this decision. Nothing was decided. Update the app.",
            ("refused" to "decision_unknown") to "The company system does not take this decision. Nothing was decided. Update the app.",
            ("refused" to "something_new") to "The server's own sentence.",
            ("refused" to "refused") to "The server's own sentence.",
            ("refused" to null) to "The server's own sentence.",
        )
        for ((codes, sentence) in words) assertEquals("$codes", sentence, SheetReview.entrySentence(codes.first, codes.second, "The server's own sentence."))
        assertEquals("The company system did not accept this one, and gave no reason.", SheetReview.entrySentence("refused", null, null))
        // `ok` and `code` decide; the sentence never does.
        val odd = SheetReview.results(listOf(mapOf("name" to "A", "ok" to false, "code" to "done", "error" to "Approved."), mapOf("name" to "B", "ok" to true, "code" to "refused", "error" to "Approved.")), ab)
        assertEquals(listOf(false, false), odd.map { it.done })
        assertEquals(listOf(true, true), odd.map { it.told })
        // P315: someone else decided it first: who and when, from the server's fields.
        val first = mapOf("name" to "A", "ok" to false, "code" to "changed", "decided_by" to "x@example.invalid", "decided_by_name" to "Worker Lead", "decided_at" to "2026-12-01 09:05:00")
        assertEquals("Already decided by Worker Lead on ${Format.dayTime(java.time.LocalDateTime.of(2026, 12, 1, 9, 5))}. Nothing was changed for this worker.", SheetReview.results(listOf(first), a).single().sentence)
        assertEquals("Already decided by Worker Lead. Nothing was changed for this worker.", SheetReview.results(listOf(first - "decided_at"), a).single().sentence)
        // Without a name: the plain changed words, never a login.
        assertEquals("This changed after you opened it. Nothing was decided. Look at it again.", SheetReview.results(listOf(first - "decided_by_name"), a).single().sentence)
    }

    @Test
    fun s8_noConnectionALostAnswerAndARefusalAtTheTopClaimNothing() {
        val none = SheetReview.whole(SaveResult(Outcome.NO_CONNECTION, "No connection. Nothing was sent. Try again when you have signal.", trace()), null)
        assertFalse(none.done)
        assertEquals("No connection. Nothing was sent. Try again when you have signal.", none.sentence)
        val lost = SheetReview.whole(SaveResult(Outcome.SERVER_FAILED, NO_ANSWER, trace()), null)
        assertTrue(lost.keepId)
        assertTrue(SheetReview.whole(SaveResult(Outcome.REFUSED, "x", trace()), "in_progress").keepId)
        val top = SheetReview.whole(SaveResult(Outcome.REFUSED, "Select between 1 and 200 records.", trace()), "selection_size")
        assertFalse(top.done || top.keepId)
        assertEquals(OtherApprovals.CHECK_IN_FIRST, SheetReview.whole(SaveResult(Outcome.REFUSED, "x", trace()), "no_check_in").sentence)
        // Workers of another site in the list: refused whole, in our words.
        val mixed = SheetReview.whole(SaveResult(Outcome.REFUSED, "x", trace()), "mixed_sites")
        assertEquals(SheetReview.MIXED_SITES, mixed.sentence)
        assertFalse(mixed.done || mixed.keepId)
        assertTrue(mixed.reread)
        // One worker moved after the list was checked: refused on its own, in its own words.
        val moved = SheetReview.results(listOf(mapOf("name" to "A", "ok" to false, "code" to "refused", "rule" to "mixed_sites", "error" to "x")), a).single()
        assertEquals(SheetReview.Result("A", false, SheetReview.MOVED_SITE), moved)
        assertEquals("1 not decided: see why below.", SheetReview.summary(listOf(moved)))
        // Worded from what was sent: rejections only never read as approved.
        val saved = SaveResult(Outcome.SAVED, "ok", trace())
        assertEquals(Approvals.REJECTED, SheetReview.whole(saved, null, rejectOnly = true).sentence)
        assertEquals("Approved.", SheetReview.whole(saved, null).sentence)
    }

    @Test
    fun s13_anEntryOutsideEveryZoneIsLeftForItsOwnPage() {
        // P215 (S8): `review_many` answers such an entry `skipped: true`, code `review_one_by_one` (the rule the same).
        val skipped = mapOf("name" to "A", "ok" to false, "error" to "Outside every zone", "code" to "review_one_by_one", "rule" to "review_one_by_one", "skipped" to true)
        val got = SheetReview.results(listOf(skipped, mapOf("name" to "B", "ok" to true, "code" to "done", "state" to "Approved")), ab)
        // P332: no `warnings` named (an older server): the plain words.
        assertEquals(SheetReview.Result("A", false, SheetReview.ON_ITS_OWN_PLAIN, onItsOwn = true), got[0])
        assertTrue(got[1].done)
        assertFalse(SheetReview.allDone(got))
        assertEquals("Done: 1 approved.\n1 to approve on its own: open it below.", SheetReview.summary(got))
        // By the server's fields: `skipped` alone, or the code alone.
        assertTrue(SheetReview.results(listOf(skipped - "skipped"), a).single().onItsOwn)
        // A bare `skipped` gets the plain words too.
        assertEquals(
            SheetReview.Result("A", false, SheetReview.ON_ITS_OWN_PLAIN, onItsOwn = true),
            SheetReview.results(listOf(skipped + ("code" to "refused")), a).single(),
        )
        assertEquals(SheetReview.ON_ITS_OWN_PLAIN, SheetReview.results(listOf(skipped - "skipped"), a).single().sentence)
        val two = SheetReview.results(listOf(skipped, skipped + ("name" to "B")), ab)
        assertEquals("2 to approve on their own: open each below.", SheetReview.summary(two))
        assertTrue("an older server never sends the field: warnings not known", "outside_zones" in SheetReview.WARNING_FIELDS)
    }

    @Test
    fun s13_theZoneWordsOnlyWhenTheServerNamesOutsideEveryZoneAlone() {
        // P332: the server keeps an entry out for any warning and names them in `warnings`; an older server sends none.
        val skipped = mapOf("name" to "A", "ok" to false, "error" to "x", "code" to "review_one_by_one", "rule" to "review_one_by_one", "skipped" to true)
        fun said(vararg warnings: String) = SheetReview.results(listOf(skipped + ("warnings" to warnings.toList())), a).single()
        for (w in listOf(arrayOf("hand_photo_check"), arrayOf("outside_fence"), arrayOf("outside_fence", "outside_zones", "location_missing"), arrayOf("checkout_outside_fence"))) {
            assertEquals(SheetReview.Result("A", false, SheetReview.ON_ITS_OWN_PLAIN, onItsOwn = true), said(*w))
        }
        // Outside every zone alone (the server sends `outside_fence` with it): today's zone words.
        assertEquals(SheetReview.Result("A", false, SheetReview.ON_ITS_OWN, onItsOwn = true), said("outside_fence", "outside_zones"))
        assertEquals(SheetReview.ON_ITS_OWN, said("outside_zones").sentence)
        assertEquals("an older server names none: the plain words", SheetReview.ON_ITS_OWN_PLAIN, SheetReview.results(listOf(skipped), a).single().sentence)
    }

    @Test
    fun s14_aKnownServerWithoutZonesNeverSendsOutsideZones() {
        val row = SheetReview.WARNING_FIELDS.associateWith { null as Any? }.minus("outside_zones") +
            mapOf("name" to "A", "employee_name" to "Worker A", "site" to "SITE-A", "attendance_date" to "2026-12-11", "state" to "Pending")
        // Without S8 (a known older contract): Approve all keeps working.
        assertTrue(SheetReview.rows(listOf(row), zones = Zones.zonesServer("ca5cbfaaff58"))!!.single().warningsKnown)
        // A zones server, or an unknown one: the missing field is not known.
        assertFalse(SheetReview.rows(listOf(row), zones = Zones.zonesServer("5e492f859333"))!!.single().warningsKnown)
        assertFalse(SheetReview.rows(listOf(row), zones = Zones.zonesServer(null))!!.single().warningsKnown)
        assertFalse(SheetReview.rows(listOf(row))!!.single().warningsKnown)
        assertTrue(SheetReview.rows(listOf(row + ("outside_zones" to false)))!!.single().warningsKnown)
        val ok = Reply.Answer(200)
        assertTrue(SheetReview.read(ok, listOf(row), zones = false).rows!!.single().warningsKnown)
        assertFalse(SheetReview.read(ok, listOf(row)).rows!!.single().warningsKnown)
    }

    @Test
    fun s9_everySentEntryWithoutAResultCannotBeToldAndAnEmptyListIsNeverOk() {
        for (answer in listOf(null, "[]", emptyList<Any>(), listOf("x"), listOf(mapOf("name" to "A")))) {
            val got = SheetReview.results(answer, ab)
            assertEquals("$answer", listOf(false, false), got.map { it.told })
            assertTrue(got.all { !it.done && it.sentence == SheetReview.NOT_TOLD })
            assertFalse(SheetReview.allDone(got))
            assertEquals("2 with no answer: the app cannot tell whether they were approved. Read the sheet again.", SheetReview.summary(got))
        }
        val some = SheetReview.results(listOf(mapOf("name" to "A", "ok" to true, "code" to "done", "state" to "Approved"), mapOf("name" to "Z", "ok" to true, "code" to "done", "state" to "Approved")), ab)
        assertEquals(listOf("A", "B"), some.map { it.name })
        assertEquals("Done: 1 approved.\n1 with no answer: the app cannot tell whether it was approved. Read the sheet again.", SheetReview.summary(some))
        assertFalse(SheetReview.allDone(emptyList()))
        assertEquals("Nothing was approved.", SheetReview.summary(emptyList()))
    }

    @Test
    fun s10_theWarningsAreTheEntryPagesOwnAndAMissingFieldIsNotKnown() {
        val odd = mapOf<String, Any?>("verification_flagged" to 1, "verification_remarks" to "Wrong helmet", "location_missing" to true,
            "face_chosen_by" to "by_hand", "hand_photo_check" to "Does not match", "other_team_mark" to "1", "outside_fence" to 1)
        val warned = SheetReview.rows(listOf(row("E", extra = odd)))!!.single()
        assertTrue(warned.warningsKnown)
        // b77: the exact list, in the entry page's order (this compared the code with itself before, so it could not fail).
        assertEquals(
            listOf("Flagged by the engineer: Wrong helmet", "No location was recorded.", "Marked by hand, not by face.", "The photo does not match the registered face.",
                Attendance.OTHER_TEAM, "Checked in outside the site."),
            SheetReview.warnings(warned, emptyList()),
        )
        assertTrue("Flagged by the engineer: Wrong helmet" in SheetReview.warnings(warned, emptyList()))
        assertTrue("No location was recorded." in SheetReview.warnings(warned, emptyList()))
        assertTrue("The photo does not match the registered face." in SheetReview.warnings(warned, emptyList()))
        assertTrue("Checked in outside the site." in SheetReview.warnings(warned, emptyList()))
        assertEquals(emptyList<String>(), SheetReview.warnings(rows[0], emptyList()))
        // What this repo's `approvals` sends today: several of the fields are missing, so the warnings are not known.
        val today = SheetReview.rows(listOf(row("F", warnings = mapOf("location_missing" to 0, "face_chosen_by" to null))))!!.single()
        assertFalse(today.warningsKnown)
        assertEquals(listOf(SheetReview.WARNINGS_NOT_KNOWN), SheetReview.warnings(today, emptyList()))
    }

    /** b77: every field in WARNING_FIELDS gives the entry page's warning by itself, and the list names no other field. */
    @Test
    fun s10_eachWarningFieldGivesItsOwnWarning() {
        val one = mapOf<String, Pair<Any, String>>(
            "verification_flagged" to (1 to "Flagged by the engineer: no remark."),
            "location_missing" to (1 to "No location was recorded."),
            "face_chosen_by" to ("picked" to "The name was picked after the face was not recognised."),
            "hand_photo_check" to ("Does not match" to "The photo does not match the registered face."),
            "captured_by_removed" to (1 to "Marked by someone who no longer marks here."),
            "other_team_mark" to (1 to Attendance.OTHER_TEAM),
            "outside_fence" to (1 to "Checked in outside the site."),
            "checkout_outside_fence" to (1 to "Checked out outside the site."),
            "outside_zones" to (1 to Attendance.OUTSIDE_ZONES),
        )
        assertEquals(one.keys, SheetReview.WARNING_FIELDS.toSet())
        assertEquals(one.size, SheetReview.WARNING_FIELDS.size)
        for ((field, value) in one) {
            val got = SheetReview.rows(listOf(row("E", extra = mapOf(field to value.first))))!!.single()
            assertTrue(field, got.warningsKnown)
            assertEquals(field, listOf(value.second), SheetReview.warnings(got, emptyList()))
            assertNotEquals(field, SheetReview.Group.READY, SheetReview.group(got, emptyList()))
        }
    }

    @Test
    fun s11_eachReasonTheSheetWasNotReadHasItsOwnWords() {
        assertEquals(listOf("A"), SheetReview.read(Reply.Answer(200), listOf(row("A"))).rows?.map { it.name })
        assertEquals(SheetReview.Read(null, SheetReview.NO_CONNECTION, again = true), SheetReview.read(Reply.NoConnection("x"), null))
        assertEquals(SheetReview.Read(null, SheetReview.NO_CONNECTION, again = true), SheetReview.read(Reply.Answer(502), null))
        assertEquals(SheetReview.Read(null, SheetReview.NOT_ALLOWED), SheetReview.read(Reply.Answer(403), null))
        assertEquals(SheetReview.Read(null, SheetReview.NOT_GIVEN), SheetReview.read(Reply.Answer(417), null))
        assertEquals(SheetReview.Read(null, SheetReview.DAMAGED), SheetReview.read(Reply.Answer(200), listOf(mapOf("name" to "B"))))
        assertEquals(SheetReview.Read(null, SheetReview.DAMAGED), SheetReview.read(Reply.Answer(200), "not a list"))
        assertEquals(SheetReview.Read(null, UNSAFE), SheetReview.read(Reply.Unsafe("tls"), null))
    }

    @Test
    fun s12_readyAreApprovedUnlessRejectedWarnedOnlyRejectedAndSomeGoToTheirOwnPage() {
        val sheet = SheetReview.rows(listOf(
            row("R1"), row("R2"),
            row("W1", extra = mapOf("verification_flagged" to 1)),
            row("Z1", extra = mapOf("outside_zones" to 1)),
            row("Z2", extra = mapOf("checkout_outside_fence" to 1)),
            row("U1", warnings = mapOf("location_missing" to 0)), // warnings not known
            row("C", mine = false),
        ))!!
        val g = sheet.associate { it.name to SheetReview.group(it, emptyList()) }
        assertEquals(SheetReview.Group.READY, g["R1"])
        assertEquals(SheetReview.Group.WARNED, g["W1"])
        // The server approves these only on their own (P215, P313); not known: opened alone to see them.
        assertEquals(SheetReview.Group.OWN_PAGE, g["Z1"])
        assertEquals(SheetReview.Group.OWN_PAGE, g["Z2"])
        assertEquals(SheetReview.Group.OWN_PAGE, g["U1"])
        assertEquals(SheetReview.Group.NOT_MINE, g["C"])
        // Nothing chosen: the ready ones are approved, the warned one is not sent.
        assertEquals(listOf("R1" to Verdict.APPROVE, "R2" to Verdict.APPROVE), SheetReview.decided(sheet, emptyList(), emptyMap()).map { it.first.name to it.second })
        val chosen = mapOf("R2" to 2, "W1" to 2, "Z1" to 2, "C" to 2) // each rejected on the revision shown
        assertEquals(
            listOf("R1" to Verdict.APPROVE, "R2" to Verdict.REJECT, "W1" to Verdict.REJECT),
            SheetReview.decided(sheet, emptyList(), chosen).map { it.first.name to it.second },
        )
    }

    /** S12 (MD, 9 Dec 2026, option A; the server's rule since P332): nothing with a warning is ever sent as an approval. */
    @Test
    fun s12_warnedEntriesAreNeverInApproveAllAndAreDecidedOneByOne() {
        val forty = SheetReview.rows(List(40) { i ->
            when (i) {
                3 -> row("W$i", extra = mapOf("verification_flagged" to 1))
                17 -> row("W$i", extra = mapOf("location_missing" to 1))
                29 -> row("W$i", warnings = mapOf("location_missing" to 0)) // warnings not known
                else -> row("W$i")
            }
        })!!
        val warned = setOf("W3", "W17", "W29")
        val sent = SheetReview.decided(forty, emptyList(), emptyMap())
        assertEquals(37, sent.size)
        assertTrue(sent.none { it.first.name in warned })
        assertEquals(37, SheetReview.args(sent, "req-0000000000000001", "SITE-A")["names"]!!.count { it == '{' })
        // Each warning field by itself, with the value that warns.
        for (field in SheetReview.WARNING_FIELDS) {
            val value = when (field) { "face_chosen_by" -> "by_hand"; "hand_photo_check" -> "Does not match"; else -> 1 }
            val one = SheetReview.rows(listOf(row("E", extra = mapOf(field to value))))!!
            assertTrue(field, SheetReview.warnings(one.single(), emptyList()).isNotEmpty())
            assertEquals(field, emptyList<Pair<SheetReview.Row, Verdict>>(), SheetReview.decided(one, emptyList(), emptyMap()))
        }
        val allWarned = SheetReview.rows(listOf(row("X", warnings = emptyMap()), row("Y", extra = mapOf("other_team_mark" to 1))))!!
        assertEquals(0, SheetReview.decided(allWarned, emptyList(), emptyMap()).size)
    }

    /** S21: decided on the own page, still listed: no Reject, never an approval, not told as changed; decided alone or rejected again. */
    @Test
    fun s21_aWorkerDecidedOnTheOwnPageIsNeitherRejectedNorApprovedInTheStep() {
        val none = emptyList<TeamSite>()
        val own = mapOf("A" to SheetReview.ON_OWN_PAGE)
        for (revision in listOf(0, 2, 3)) for (extra in listOf(emptyMap(), mapOf<String, Any?>("location_missing" to 1))) {
            val rows = SheetReview.rows(listOf(row("A", true, revision, extra)))!!
            assertEquals(SheetReview.Group.WARNED, SheetReview.group(rows.single(), none, own))
            assertEquals(0, SheetReview.decided(rows, none, own).size)
            assertFalse(SheetReview.changed(rows.single(), none, own))
            assertEquals(SheetReview.ON_ITS_OWN_PLAIN, SheetReview.leftAlone(rows, emptyList(), none, own).single().sentence)
            assertEquals(Verdict.REJECT, SheetReview.decided(rows, none, mapOf("A" to revision)).single().second)
        }
    }

    /** S18: a Reject counts for the revision it was chosen on; the entry changed since is never approved in the step, and says so. */
    @Test
    fun s18_aRejectStaysOnItsRevisionAndNeverTurnsIntoAnApproval() {
        val none = emptyList<TeamSite>()
        fun one(revision: Any? = 2, mine: Any? = true, extra: Map<String, Any?> = emptyMap()) = SheetReview.rows(listOf(row("A", mine, revision, extra)))!!
        val rejected = mapOf("A" to 2)
        // The same revision: still rejected, also when a warning came since (the photo check makes no new revision).
        for (same in listOf(one(), one(extra = mapOf("hand_photo_check" to "Does not match")))) {
            assertEquals(Verdict.REJECT, SheetReview.decided(same, none, rejected).single().second)
            assertFalse(SheetReview.changed(same.single(), none, rejected))
        }
        // Another revision: looked at again, not sent.
        val newer = one(3)
        assertEquals(SheetReview.Group.WARNED, SheetReview.group(newer.single(), none, rejected))
        assertEquals(0, SheetReview.decided(newer, none, rejected).size)
        assertTrue(SheetReview.changed(newer.single(), none, rejected))
        // Rejected again on the new one: sent as that.
        assertEquals(Verdict.REJECT, SheetReview.decided(newer, none, mapOf("A" to 3)).single().second)
        assertFalse(SheetReview.changed(newer.single(), none, mapOf("A" to 3)))
        // It can no longer be rejected here: not sent, and said.
        for (gone in listOf(one(extra = mapOf("outside_zones" to 1)), one(mine = false))) {
            assertEquals(0, SheetReview.decided(gone, none, rejected).size)
            assertTrue(SheetReview.changed(gone.single(), none, rejected))
        }
        assertFalse("nothing chosen, nothing said", SheetReview.changed(newer.single(), none, emptyMap()))
        assertEquals("This changed after you opened it. Nothing was decided. Look at it again.", Approvals.CHANGED)
    }

    /** S19: who was left for the own page is part of the answer; never those the person may not decide. */
    @Test
    fun s19_theEntriesLeftOutAreSaidAfterTheStep() {
        val sheet = SheetReview.rows(listOf(row("R1"), row("W1", extra = mapOf("verification_flagged" to 1)), row("Z1", extra = mapOf("outside_zones" to 1)), row("C", mine = false)))!!
        val left = SheetReview.leftAlone(sheet, listOf("R1"), emptyList(), emptyMap())
        assertEquals(listOf("W1", "Z1"), left.map { it.name })
        assertTrue(left.all { it.onItsOwn && !it.done })
        val done = SheetReview.results(listOf(mapOf("name" to "R1", "ok" to true, "code" to "done", "state" to "Approved")), listOf("R1" to Verdict.APPROVE))
        assertEquals("Done: 1 approved.\n2 to approve on their own: open each below.", SheetReview.summary(done + left))
        assertFalse(SheetReview.allDone(done + left))
        assertEquals(emptyList<SheetReview.Result>(), SheetReview.leftAlone(sheet, sheet.map { it.name }, emptyList(), emptyMap()))
        // W1 was rejected on another revision: said as changed, with its Open button, never as one to approve.
        val changed = SheetReview.leftAlone(sheet, listOf("R1"), emptyList(), mapOf("W1" to 1))
        assertEquals(listOf(Approvals.CHANGED, SheetReview.ON_ITS_OWN_PLAIN), changed.map { it.sentence })
        assertTrue(changed.all { it.opens })
        assertEquals("Done: 1 approved.\n1 not decided: see why below.\n1 to approve on its own: open it below.", SheetReview.summary(done + changed))
    }

    /** S20: a rejected entry that left the list is named; not under a full answer, where it may stand further down. */
    @Test
    fun s20_aRejectedEntryThatLeftTheListIsNamed() {
        val waiting = mapOf("A" to "Worker A", "X" to "Worker X")
        assertEquals(mapOf("X" to "Worker X"), SheetReview.gone(rows, waiting))
        assertEquals(waiting, SheetReview.gone(emptyList(), waiting))
        assertEquals(emptyMap<String, String>(), SheetReview.gone(SheetReview.rows((1..SheetReview.MOST).map { row("N$it") })!!, waiting))
    }

    /** M1: only the values known to be plain are plain; a new one of the server's keeps the entry out of the step. */
    @Test
    fun s10_anUnknownValueOfTheFaceOrThePhotoCheckIsAWarning() {
        fun group(field: String, value: String) = SheetReview.group(SheetReview.rows(listOf(row("E", extra = mapOf(field to value))))!!.single(), emptyList())
        for (plain in listOf("", "matched")) assertEquals(plain, SheetReview.Group.READY, group("face_chosen_by", plain))
        for (plain in listOf("", "Matches", "Not checked")) assertEquals(plain, SheetReview.Group.READY, group("hand_photo_check", plain))
        for (warned in listOf("by_hand", "picked", "something_new")) assertEquals(warned, SheetReview.Group.WARNED, group("face_chosen_by", warned))
        for (warned in listOf("Does not match", "No clear face", "Something new")) assertEquals(warned, SheetReview.Group.WARNED, group("hand_photo_check", warned))
    }

    /** S22 (owner, 20 Dec 2026): the reason the button waits, in words. */
    @Test
    fun s22_theButtonWaitsForTheEndOfTheList() {
        assertNull(SheetReview.waits(true))
        assertEquals(SheetReview.SCROLL_FIRST, SheetReview.waits(false))
        assertEquals("Approve 19, reject 1, with your fingerprint", SheetReview.button(19, 1))
        assertEquals("Approve 3 with your fingerprint", SheetReview.button(3, 0))
        assertEquals("Reject 2 with your fingerprint", SheetReview.button(0, 2))
    }

    /** S23: the fingerprint question names the site, both counts and each rejected worker (3, then "and N more"). */
    @Test
    fun s23_theFingerprintQuestionNamesTheSiteTheCountsAndTheRejected() {
        assertEquals("Site A: approve 19, reject 1 (Worker A)", SheetReview.question("Site A", 19, listOf("Worker A")))
        assertEquals("Site A: approve 19", SheetReview.question("Site A", 19, emptyList()))
        assertEquals("Site A: reject 2 (Worker A, Worker B)", SheetReview.question("Site A", 0, listOf("Worker A", "Worker B")))
        assertEquals(
            "Site A: approve 15, reject 5 (Worker A, Worker B, Worker C and 2 more)",
            SheetReview.question("Site A", 15, listOf("Worker A", "Worker B", "Worker C", "Worker D", "Worker E")),
        )
    }

    /** P315 (owner): a photo flag per row, never a picture in the list. */
    @Test
    fun aRowKnowsWhetherItHasAPhotoFromItsFlag() {
        for (yes in listOf(true, 1, "1", 1.0)) assertTrue("$yes", SheetReview.rows(listOf(row("A", extra = mapOf("has_photo" to yes))))!!.single().hasPhoto)
        for (no in listOf(false, 0, null, "0")) assertFalse("$no", SheetReview.rows(listOf(row("A", extra = mapOf("has_photo" to no))))!!.single().hasPhoto)
        assertFalse(rows[0].hasPhoto)
    }

    /** S15 (R14): a full answer may not be the whole sheet: said in plain words, never a web pointer. */
    @Test
    fun s15_aFullAnswerSaysMoreMayWait() {
        assertTrue(SheetReview.mayHaveMore(SheetReview.rows(List(SheetReview.MOST) { row("E$it") })!!))
        assertFalse(SheetReview.mayHaveMore(SheetReview.rows(List(SheetReview.MOST - 1) { row("E$it") })!!))
        assertFalse(Regex("web|computer").containsMatchIn(SheetReview.MORE_WAIT))
        assertEquals("Decide these 200 first. The rest come next.", SheetReview.MORE_WAIT)
    }

    /** P319 (Opus): the server answers a sheet 200 also when it left entries out: the outbox says how many were not changed (P315, the owner's words). */
    @Test
    fun s16_aKeptSheetIsToldByItsResultPerEntry() {
        val names = listOf("A", "B", "C").map { mapOf("name" to it, "revision" to 2) }
        fun done(name: String) = mapOf("name" to name, "ok" to true, "code" to "done", "state" to "Approved")
        val skipped = mapOf("name" to "B", "ok" to false, "code" to "review_one_by_one", "skipped" to true)
        val refused = mapOf("name" to "C", "ok" to false, "code" to "changed")
        assertEquals(Told("r", "Approval sent.", ok = true), SheetReview.told("r", names, listOf(done("A"), done("B"), done("C"))))
        assertEquals(
            Told("r", "Sent. 2 workers were not changed. Read the sheet again.", ok = false),
            SheetReview.told("r", names, listOf(done("A"), skipped, refused)),
        )
        assertEquals(
            "Sent. 1 worker was not changed. Read the sheet again.",
            SheetReview.told("r", names.take(2), listOf(done("A"), skipped)).sentence,
        )
        // All refused: never "Approval sent.".
        assertEquals(
            Told("r", "Sent. 2 workers were not changed. Read the sheet again.", ok = false),
            SheetReview.told("r", names.drop(1), listOf(skipped, refused)),
        )
        // An entry with no result, no readable answer, or names that cannot be read: never said to be approved.
        for (answer in listOf(listOf(done("A"), done("B")), listOf(done("A"), skipped), emptyList<Any?>(), "not a list", null)) assertEquals(Told("r", SheetReview.SENT_NOT_KNOWN, ok = false), SheetReview.told("r", names, answer))
        assertEquals(SheetReview.SENT_NOT_KNOWN, SheetReview.told("r", null, listOf(done("A"))).sentence)
    }

    /** S16 (P315): each entry is told by its own decision: a Reject carried out is done as asked, a refused one was not changed. */
    @Test
    fun s16_aKeptSheetWithRejectionsIsToldByEachEntrysOwnDecision() {
        fun asked(name: String, verdict: Verdict) = mapOf("name" to name, "revision" to 2, "decision" to verdict.server)
        fun done(name: String, state: String) = mapOf("name" to name, "ok" to true, "code" to "done", "state" to state)
        fun refused(name: String) = mapOf("name" to name, "ok" to false, "code" to "changed", "state" to "Rejected")
        val mixed = listOf(asked("A", Verdict.APPROVE), asked("B", Verdict.REJECT), asked("C", Verdict.APPROVE))
        // A carried-out rejection in a mixed sheet, and only rejections: the counts, never "Approval sent.".
        assertEquals(Told("r", "Done: 2 approved, 1 rejected.", ok = true), SheetReview.told("r", mixed, listOf(done("A", "Approved"), done("B", "Rejected"), done("C", "Approved"))))
        val only = listOf(asked("A", Verdict.REJECT), asked("B", Verdict.REJECT))
        assertEquals(Told("r", "Done: 2 rejected.", ok = true), SheetReview.told("r", only, listOf(done("A", "Rejected"), done("B", "Rejected"))))
        // A refused rejection (also one someone else rejected first) and everything refused: the owner's count.
        assertEquals(Told("r", "Sent. 1 worker was not changed. Read the sheet again.", ok = false), SheetReview.told("r", mixed, listOf(done("A", "Approved"), refused("B"), done("C", "Approved"))))
        assertEquals(Told("r", "Sent. 3 workers were not changed. Read the sheet again.", ok = false), SheetReview.told("r", mixed, listOf(refused("A"), refused("B"), refused("C"))))
        assertEquals(Told("r", "Sent. 2 workers were not changed. Read the sheet again.", ok = false), SheetReview.told("r", only, listOf(refused("A"), refused("B"))))
        // Not readable, an entry missing, or done as the opposite of what was asked: the app cannot tell.
        val all = listOf(done("A", "Approved"), done("C", "Approved"))
        for (answer in listOf(null, "not a list", emptyList<Any?>(), all, all + done("B", "Approved"), all + mapOf("name" to "B", "ok" to true, "code" to "done"))) {
            assertEquals("$answer", Told("r", SheetReview.SENT_NOT_KNOWN_REJECTS, ok = false), SheetReview.told("r", mixed, answer))
        }
        // Approvals only, now with their own decision: the words as before.
        val approvals = listOf(asked("A", Verdict.APPROVE), asked("C", Verdict.APPROVE))
        assertEquals(Told("r", SignedDecision.SENT, ok = true), SheetReview.told("r", approvals, all))
        assertEquals(Told("r", SheetReview.SENT_NOT_KNOWN, ok = false), SheetReview.told("r", approvals, null))
    }

    /** P319 (Opus): `request_status` keeps a sheet's first answer as the bare list. */
    @Test
    fun s17_theFirstAnswerOfALostSheetIsRead() {
        val results = listOf(mapOf("name" to "A", "ok" to true, "code" to "done"))
        fun found(answer: Any?, method: String = "review_many") = listOf(mapOf("what" to "record", "entry" to "A"), mapOf("what" to "call", "method" to method, "answer" to answer))
        assertEquals(results, SheetReview.firstAnswer(found(results)))
        assertEquals("under `results`, as the call answers", results, SheetReview.firstAnswer(found(mapOf("results" to results))))
        assertNull("another call", SheetReview.firstAnswer(found(results, "review")))
        assertNull("no answer yet", SheetReview.firstAnswer(found(null)))
        assertNull(SheetReview.firstAnswer("[]"))
        assertNull(SheetReview.firstAnswer(null))
    }
}
