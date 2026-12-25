package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class InboxTest {
    private val now = LocalDateTime.of(2026, 11, 28, 9, 15)

    private fun item(id: String, kind: ItemKind = ItemKind.LEAVE, hoursWaiting: Long = 1) =
        Item(id, kind, "Item $id", "Engineer, A. Example", now.minusHours(hoursWaiting))

    @Test
    fun whatHoldsSomeoneUpComesFirstThenDeadlinesThenEachKindOldestFirst() {
        val items = listOf(
            item("leave-new", hoursWaiting = 1),
            item("leave-old", hoursWaiting = 30),
            item("pay", ItemKind.PAYMENT).copy(amount = "150000"),
            item("due", ItemKind.ATTENDANCE_APPROVE).copy(deadline = now.withHour(10).withMinute(0)),
            item("missed", ItemKind.ATTENDANCE_VERIFY).copy(deadline = now.minusHours(1)),
            item("next-week", ItemKind.PURCHASE).copy(deadline = now.plusDays(6)),
            item("back", ItemKind.PURCHASE).copy(rejection = Rejection("Management, R. Example", now.minusHours(2))),
            item("mine", ItemKind.PAYMENT).copy(sentByMe = true),
        )
        val sections = Inbox.sections(items, now)
        // Walk F6: what I sent and what was rejected back to me are under "Sent by me", never "Waiting for me".
        assertEquals(
            listOf("Due today (2)", "Purchases (1)", "Payments (1)", "Leave (2)"),
            sections.map { it.heading },
        )
        assertEquals(listOf("missed", "due"), sections[0].items.map { it.id }) // the missed one first
        // A deadline on a later day waits its turn among its kind.
        assertEquals(listOf("next-week"), sections[1].items.map { it.id })
        assertEquals(listOf("leave-old", "leave-new"), sections[3].items.map { it.id })
        // The number on the bar is the list shown.
        assertEquals(sections.sumOf { it.items.size }, Inbox.count(items))
        assertEquals(emptyList<Section>(), Inbox.sections(emptyList(), now))
    }

    @Test
    fun iNeverDecideWhatISentOrWhatCameBackToMe() {
        assertTrue(Inbox.canDecide(item("a")))
        assertFalse(Inbox.canDecide(item("a").copy(sentByMe = true)))
        assertFalse(Inbox.canDecide(item("a").copy(rejection = Rejection("Management", now))))
    }

    @Test
    fun theFingerprintQuestionSaysExactlyWhatIsSigned() {
        val payment = item("p", ItemKind.PAYMENT).copy(title = "Payment to a supplier", amount = "150000")
        assertEquals("Approve ₹1,50,000.00: Payment to a supplier", Inbox.question(Decision.APPROVED, payment))
        assertEquals("Reject ₹1,50,000.00: Payment to a supplier", Inbox.question(Decision.REJECTED, payment))
        // The sender writes the title: it cannot push the amount away, and it is cut to one short line.
        assertEquals("Approve ₹1,50,000.00: " + "T".repeat(80), Inbox.question(Decision.APPROVED, payment.copy(title = "T".repeat(300))))
        // An amount this app cannot read is never signed.
        assertNull(Inbox.amount(payment.copy(amount = "12x")))
        assertFalse(Inbox.canDecide(payment.copy(amount = "12x")))
        // A payment without any amount is not signed either: its title could name one.
        assertFalse(Inbox.canDecide(payment.copy(amount = null)))
        assertTrue(Inbox.canDecide(item("leave")))
        // Line breaks and invisible direction marks never reach the question.
        assertEquals("Approve ₹1,50,000.00: Tea 00.005", Inbox.question(Decision.APPROVED, payment.copy(title = "Tea\n\u202E00.005")))
        assertEquals(null, LockRules.missWords(0))
        assertEquals("Not signed. 1 try left. After 5 misses in a row the key is erased.", LockRules.missWords(4))
        assertEquals("Approve: Item a", Inbox.question(Decision.APPROVED, item("a")))
        assertEquals("₹1,25,00,000.50", Inbox.amount(payment.copy(amount = "12500000.5")))
        assertEquals("From Engineer, A. Example · waiting 1 h · ₹1,50,000.00", Inbox.rowLine(payment, now))
    }

    @Test
    fun aDeadlineSaysHowUrgentItIs() {
        assertNull(Inbox.deadline(item("a"), now))
        assertEquals(Tone.CARE to "Due 10:00", Inbox.deadline(item("a").copy(deadline = now.withHour(10).withMinute(0)), now))
        assertEquals(Tone.WRONG to "Was due Today, 08:15", Inbox.deadline(item("a").copy(deadline = now.minusHours(1)), now))
        assertEquals(Tone.PLAIN to "Due 04-Dec, 09:15", Inbox.deadline(item("a").copy(deadline = now.plusDays(6)), now))
    }

    @Test
    fun aRejectionAlwaysGoesBackAndItsReasonIsOptional() {
        assertEquals("Rejected by Management, R. Example, Today, 07:15. No reason given.", Inbox.rejectionLine(Rejection("Management, R. Example", now.minusHours(2)), now))
        assertEquals("Rejected by Management, Today, 07:15. Photo not clear", Inbox.rejectionLine(Rejection("Management", now.minusHours(2), "Photo not clear"), now))
        assertNull(Inbox.reason(null, "   "))
        assertEquals("Photo not clear", Inbox.reason("Photo not clear", ""))
        assertEquals("Worker 7 is marked twice", Inbox.reason(null, " Worker 7 is\nmarked twice "))
        assertEquals("Wrong time: off by one hour", Inbox.reason("Wrong time", "off by one hour"))
        assertEquals(Inbox.MAX_REASON, Inbox.reason(null, "x".repeat(900))!!.length)
        // There are two decisions and no third, final one.
        assertEquals(listOf("Approved", "Rejected"), Decision.entries.map { it.done })
    }

    @Test
    fun whatISentSaysWhoHasItAndSinceWhen() {
        val sent = Sent("s", "Purchase request", "Project manager, V. Example", now.minusHours(26), SentState.WAITING)
        assertEquals("With Project manager, V. Example for 1 day.", Inbox.sentLine(sent, now))
        assertEquals("Approved by Project manager, V. Example, Yesterday, 07:15.", Inbox.sentLine(sent.copy(state = SentState.APPROVED), now))
        assertEquals("Rejected by Project manager, V. Example, Yesterday, 07:15. No reason given.", Inbox.sentLine(sent.copy(state = SentState.REJECTED), now))
    }
}

/** The real Inbox (Release 1): one test per row of the path table above `Waiting` in Inbox.kt. */
class ApprovalsTest {
    private val now = LocalDateTime.of(2026, 12, 1, 10, 0)
    private val mark1 = "0123456789abcdef0123456789abcdef"
    private val mark2 = "fedcba9876543210fedcba9876543210"

    private fun row(mark: String, reason: String = "approval", doctype: String = Approvals.ATTENDANCE, about: String? = "attendance", since: String? = "2026-12-01 08:00:00") =
        mapOf("mark" to mark, "reason" to reason, "about" to about, "doctype" to doctype, "docname" to "FAE-1", "waiting_since" to since, "deadline" to null)

    private fun item(reason: String = "approval", doctype: String = Approvals.ATTENDANCE, about: About? = About.ATTENDANCE) =
        WaitingItem(mark1, reason, about, doctype, "FAE-1", now.minusHours(2), null)

    private val page = EntryPage("FAE-1", "Worker \u202eOne", "SITE-A", "SHIFT-DAY", now.toLocalDate(), "Present", "Submitted", revision = 3, canReview = true)

    private fun result(outcome: Outcome, sentence: String = "x") = SaveResult(outcome, sentence, Trace("t", "a", 0L, emptyList()))

    @Test
    fun w1_theListIsTheServersOldestFirstAndADamagedRowMakesItUnreadable() {
        val list = Approvals.waiting(mapOf("items" to listOf(row(mark2, since = "2026-12-01 09:00:00"), row(mark1))))!!
        assertEquals(listOf(mark1, mark2), list.map { it.mark })
        assertEquals(About.ATTENDANCE, list[0].about)
        assertEquals(LocalDateTime.of(2026, 12, 1, 8, 0), list[0].since)
        assertEquals(emptyList<WaitingItem>(), Approvals.waiting(mapOf("items" to emptyList<Any>())))
        // Never a shorter list: a row without its mark, a wrong mark or no items at all is "cannot be read".
        assertNull(Approvals.waiting(mapOf("items" to listOf(row(mark1), row("short")))))
        assertNull(Approvals.waiting(mapOf("items" to listOf(row(mark1) - "docname"))))
        assertNull(Approvals.waiting(mapOf("count" to "3")))
        // An unknown sort is no sort: never text from the server.
        assertNull(Approvals.waiting(mapOf("items" to listOf(row(mark1, about = "Pay A. Example"))))!![0].about)
    }

    /** b125: the bar's number counts what the person can act on; an entry returned before 1 Dec (R9) is information only. */
    @Test
    fun r9_anOldReturnedRowIsListedButNotCounted() {
        val rows = listOf(item("approval"), item("verify"), item(Approvals.HR_REASON), item(doctype = "Payment Entry", about = About.PAYMENT), item("returned"), item("returned", "Leave Application", About.LEAVE))
        assertEquals(listOf(true, true, true, true, false, false), rows.map(Approvals::counted))
        assertEquals(4, rows.count(Approvals::counted))
        // Its row says its state, never "Needs fix", and asks nothing of the person.
        assertEquals("HR closes it", Approvals.RETURNED_WORD)
        assertTrue(Approvals.RETURNED_OLD.contains("Nothing more is needed from you"))
        assertFalse(Approvals.signedHere(item("returned")))
    }

    @Test
    fun w2_anAttendanceEntryToApproveOrVerifyOpensOnThePhone() {
        assertTrue(Approvals.opensHere(item("approval")))
        assertTrue(Approvals.opensHere(item("verify")))
        assertEquals("Attendance to approve", Approvals.heading(item("approval")))
        assertEquals("Attendance to verify", Approvals.heading(item("verify")))
        // L5 (P215, S8): a zone waiting for its approver opens Site zones; it is decided there, not here.
        val zone = item(doctype = Approvals.ZONE, about = null)
        assertEquals(Lead.ZONES, Approvals.lead(Approvals.ZONE))
        assertEquals("Site zone to decide", Approvals.heading(zone, zonesTool = true))
        assertEquals("Site zone", Approvals.heading(zone))
        assertEquals("A site zone is decided under More, Site zones.", Approvals.notHere(zone, null))
        assertNull(Approvals.notHere(item(), null))
        // P290: a waiting first face registration rings as an approval about `face` and opens Faces to check.
        val face = item(doctype = Approvals.FACE, about = About.of("face"))
        assertEquals(About.FACE, face.about)
        assertEquals("New face waiting", About.FACE.words)
        assertEquals(Lead.FACE_CHECKS, Approvals.lead(Approvals.FACE))
        assertEquals("New face to confirm", Approvals.heading(face, faceTool = true))
        assertEquals("New face", Approvals.heading(face))
        assertEquals("A new face is confirmed under More, Faces to check.", Approvals.notHere(face, null))
        assertFalse(Approvals.signedHere(face))
    }

    @Test
    fun w3_everyOtherKindIsShownAndOpensOnTheWeb() {
        for (other in listOf(item(doctype = "Payment Entry", about = About.PAYMENT), item(doctype = "Leave Application", about = About.LEAVE), item("verify", Approvals.EXCEPTION), item(doctype = "Team Task", about = About.TASK))) {
            assertFalse(other.doctype, Approvals.opensHere(other))
            // Walk R1: in plain words what it is, never the record's name.
            val why = Approvals.notHere(other, null)!!
            // MD, 13 Dec: never a web pointer; what happens next instead.
            assertTrue(why, !Regex("web|computer").containsMatchIn(why) && other.name !in why)
        }
        val stays = " cannot be decided in the app yet. It stays in your list until the app can open it, or until someone else decides it."
        assertEquals("A payment approval$stays", Approvals.notHere(item(doctype = "Payment Entry", about = About.PAYMENT), null))
        assertEquals("An attendance problem$stays", Approvals.notHere(item("verify", Approvals.EXCEPTION), null))
        assertEquals("This kind of approval$stays", Approvals.notHere(item(doctype = "Sales Order", about = null), null))
        // R9: an entry returned before 1 Dec (old test data): nothing asked of the person; no record name.
        assertEquals("Returned before 1 December", Approvals.heading(item("returned")))
        assertEquals(Approvals.RETURNED_OLD, Approvals.notHere(item("returned"), null))
        assertEquals("Payment to approve", Approvals.heading(item(doctype = "Payment Entry", about = About.PAYMENT)))
        assertEquals("Attendance problem to answer", Approvals.heading(item("verify", Approvals.EXCEPTION)))
        assertEquals("Approval waiting", Approvals.heading(item(doctype = "Sales Order", about = null)))
        // An away-day incident promises a decision only to who has the tool for it.
        assertEquals("Away-day incident", Approvals.heading(item(doctype = Approvals.PRESENCE, about = null)))
        assertEquals("Away-day incident to decide", Approvals.heading(item(doctype = Approvals.PRESENCE, about = null), presenceTool = true))
        assertEquals("Waiting 2 h", Approvals.rowLine(item(), now))
    }

    @Test
    fun w5_theAppsOwnPlaceForADocumentType() {
        assertEquals(Lead.PRESENCE, Approvals.lead(Approvals.PRESENCE))
        assertEquals(Lead.NUMBER, Approvals.lead(Approvals.NUMBER_CHECK))
        assertEquals(Lead.INBOX, Approvals.lead(Approvals.ATTENDANCE))
        // AD3: an attendance exception opens the Attendance exceptions tool.
        assertEquals(Lead.EXCEPTIONS, Approvals.lead(Approvals.EXCEPTION))
        for (type in listOf("Payment Entry", "Leave Application", "Team Task", "Presence incident", null)) assertNull(type, Approvals.lead(type))
    }

    @Test
    fun w4_anAlertsMarkFindsItsRowOrNothing() {
        val list = listOf(item(), item().copy(mark = mark2, name = "FAE-2"))
        assertEquals("FAE-2", Approvals.find(list, mark2)?.name)
        assertNull(Approvals.find(list, "00000000000000000000000000000000"))
    }

    @Test
    fun b1_b2_b3_theButtonsAreTheServersWordForThisPerson() {
        assertEquals(listOf(Verdict.APPROVE, Verdict.REJECT), Approvals.choices(item("approval"), page))
        assertEquals(listOf(Verdict.VERIFY, Verdict.FLAG), Approvals.choices(item("verify"), page.copy(canReview = false, canVerify = true)))
        // The reason and the server's permission must agree; no Return anywhere.
        assertEquals(emptyList<Verdict>(), Approvals.choices(item("verify"), page))
        assertEquals(emptyList<Verdict>(), Approvals.choices(item("approval"), page.copy(canReview = false, canVerify = true)))
        // R10 (MD, 13 Dec): plain words and a fresh read, never a web pointer.
        assertEquals(Approvals.NOTHING_FOR_YOU, Approvals.notHere(item(), page.copy(canReview = false)))
        assertFalse(Regex("web|computer").containsMatchIn(Approvals.NOTHING_FOR_YOU))
        // No Return anywhere; HR's two (H2) go to `hr_confirm`.
        assertEquals(listOf("APPROVE", "REJECT", "VERIFY", "FLAG", "HR_APPROVE", "HR_REJECT"), Verdict.entries.map { it.name })
    }

    @Test
    fun l1_l2_theEntrysLinesAndWhatIsOutOfTheOrdinary() {
        val full = page.copy(workMode = "Operating", asset = "AST-1", checkInTime = now.withHour(8).withMinute(52), remarks = "Late bus")
        assertEquals(listOf("Marked: present", "Machine: operating, AST-1", "In: 08:52", "Remarks: Late bus"), Approvals.lines(full))
        assertEquals(emptyList<String>(), Approvals.cautions(page))
        assertEquals(
            listOf("Flagged by the engineer: Not on site", "No location was recorded.", "Marked by hand, not by face.", "The photo does not match the registered face."),
            Approvals.cautions(page.copy(flagged = true, flagRemarks = "Not on site", locationMissing = true, chosenBy = "by_hand", photoCheck = "Does not match")),
        )
        assertEquals(listOf("The name was picked after the face was not recognised."), Approvals.cautions(page.copy(chosenBy = "picked", photoCheck = "Matches")))
        assertEquals(listOf("The photo shows no clear face."), Approvals.cautions(page.copy(chosenBy = "matched", photoCheck = "No clear face")))
        assertEquals(emptyList<String>(), Approvals.cautions(page.copy(chosenBy = "matched", photoCheck = "Not checked")))
        // A value this app does not know, in one field or both: said once.
        assertEquals(listOf(Approvals.VALUE_NOT_KNOWN), Approvals.cautions(page.copy(chosenBy = "something_new", photoCheck = "Something new")))
        // L5 (P215, S8): outside every zone (which carries `outside_fence` too) is said once, in the zone's words.
        assertEquals(listOf("Outside every zone of the site."), Approvals.cautions(page.copy(outsideFence = true, outsideZones = true)))
        assertEquals(listOf("Checked in outside the site."), Approvals.cautions(page.copy(outsideFence = true)))
    }



    @Test
    fun f1_theFingerprintSaysTheDecisionTheWorkerTheSiteTheDayAndAFlagsRemark() {
        val sites = listOf(TeamSite("SITE-A", "Site A", supervisor = false, approver = true, verifier = false, shifts = listOf(SiteShift("SHIFT-DAY", "Day", "08:00", "20:00", null)), shiftNow = null, assets = emptyList()))
        assertEquals("Approve attendance: Worker One, Site A, 01-Dec-26, Day shift", Approvals.question(Verdict.APPROVE, page, sites))
        // A site or shift the person's sites do not name is said by its ID, never left out.
        assertEquals("Reject attendance: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY", Approvals.question(Verdict.REJECT, page))
        assertEquals("Flag attendance: Worker One, Site A, 01-Dec-26. Remark: Not on site", Approvals.question(Verdict.FLAG, page.copy(shift = null), sites, "  Not on\nsite "))
        // A long remark is shortened in the question; the whole remark is what is sent.
        val long = "x".repeat(70)
        assertEquals("Flag attendance: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY. Remark: " + "x".repeat(60) + "...", Approvals.question(Verdict.FLAG, page, remark = long))
        assertEquals(long, Approvals.args(Verdict.FLAG, page, long, "r")["remarks"])
        // A remark says nothing on the other decisions.
        assertEquals("Verify attendance: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY", Approvals.question(Verdict.VERIFY, page, remark = "ignored"))
    }

    @Test
    fun b4_anEntryWithoutItsVersionCannotBeDecided() {
        assertTrue(Approvals.decidable(page))
        assertFalse(Approvals.decidable(page.copy(revision = null)))
        assertEquals("This entry came without its version, so it cannot be decided now. Read it again.", Approvals.NO_VERSION)
    }

    @Test
    fun o1_aPathIsReadButNothingOpensOnTheWeb() {
        // `waiting` keeps the server's path; no function turns it into a web address any more (MD, 13 Dec: everything in the app).
        val withPath = Approvals.waiting(mapOf("items" to listOf(mapOf("mark" to "0123456789abcdef0123456789abcdef", "reason" to "approval", "doctype" to "Payment Entry", "docname" to "P-1", "path" to "/desk/payment-entry/P-1", "about" to "loan"))))!!
        assertEquals("/desk/payment-entry/P-1", withPath.single().path)
        // R12 (Opus review): the raw kind code is kept, so an unknown kind is never taken for a document without one.
        assertEquals("loan", withPath.single().aboutCode)
        assertNull(withPath.single().about)
    }

    @Test
    fun f2_theFieldsSentAndARemarkOnlyWithAFlag() {
        assertEquals(
            mapOf("name" to "FAE-1", "decision" to "Reject", "request_id" to "req-0000000000000001", "revision" to "3"),
            Approvals.args(Verdict.REJECT, page, "", "req-0000000000000001"),
        )
        assertEquals("Flag", Approvals.args(Verdict.FLAG, page, "  Not on site  ", "r")["decision"])
        assertEquals("Not on site", Approvals.args(Verdict.FLAG, page, "  Not on site  ", "r")["remarks"])
        assertFalse("revision" in Approvals.args(Verdict.VERIFY, page.copy(revision = null), "", "r"))
        assertEquals(Approvals.REVIEW, Verdict.APPROVE.method)
        assertEquals(Approvals.VERIFY, Verdict.FLAG.method)
        // N26: a rejection's reason goes in `remarks` (the page passes "" when none was asked).
        assertEquals("Not on site", Approvals.args(Verdict.REJECT, page, " Not on site ", "r")["remarks"])
        assertEquals("Not on site", Approvals.args(Verdict.HR_REJECT, page, "Not on site", "r")["remarks"])
        assertFalse("remarks" in Approvals.args(Verdict.APPROVE, page, "ignored", "r"))
        assertFalse("remarks" in Approvals.args(Verdict.REJECT, page, "  ", "r"))
        // One request per entry, version, decision and remark: a retry of the same is the same request.
        assertEquals(Approvals.idKey(Verdict.APPROVE, page, "a"), Approvals.idKey(Verdict.APPROVE, page, "b"))
        assertTrue(Approvals.idKey(Verdict.REJECT, page, "a") != Approvals.idKey(Verdict.REJECT, page, "b"))
        assertTrue(Approvals.idKey(Verdict.FLAG, page, "a") != Approvals.idKey(Verdict.FLAG, page, "b"))
        assertTrue(Approvals.idKey(Verdict.APPROVE, page, "") != Approvals.idKey(Verdict.REJECT, page, ""))
        assertTrue(Approvals.idKey(Verdict.APPROVE, page, "") != Approvals.idKey(Verdict.APPROVE, page.copy(revision = 4), ""))
    }

    /** F5 (P316): the optional Why goes only with Reject, as a server value; it is in the question and the request ID. */
    @Test
    fun f5_theWhyAtReject() {
        assertEquals("Supervisor", Approvals.args(Verdict.REJECT, page, "", "r", "Supervisor")["cause"])
        assertFalse("cause" in Approvals.args(Verdict.APPROVE, page, "", "r", "Supervisor"))
        assertFalse("cause" in Approvals.args(Verdict.HR_REJECT, page, "", "r", "Supervisor"))
        assertFalse("cause" in Approvals.args(Verdict.REJECT, page, "", "r", "Weather"))
        assertTrue(Approvals.idKey(Verdict.REJECT, page, "", "Supervisor") != Approvals.idKey(Verdict.REJECT, page, "", "Other"))
        assertTrue(Approvals.idKey(Verdict.REJECT, page, "", "Supervisor") != Approvals.idKey(Verdict.REJECT, page, ""))
        assertTrue(Approvals.question(Verdict.REJECT, page, cause = "Technical").endsWith(". Why: Phone or app problem"))
        val saved = SaveResult(Outcome.SAVED, "Saved.", Trace("t", "a", 0L, emptyList()))
        assertEquals("Rejected. The problem is closed.", Approvals.said(Verdict.REJECT, saved, null, "Supervisor").sentence)
        assertEquals(Approvals.REJECTED, Approvals.said(Verdict.REJECT, saved, null).sentence)
        // #460 review: a repeat Reject keeps the first answer; the sentence follows the server's `exception_state`.
        val kept = saved.copy(fields = mapOf("exception_state" to "Closed"))
        assertEquals("Rejected. The problem is closed.", Approvals.said(Verdict.REJECT, kept, null, "Technical").sentence)
        assertEquals(Approvals.REJECTED, Approvals.said(Verdict.REJECT, saved.copy(fields = mapOf("exception_state" to "Open")), null, "Supervisor").sentence)
        assertFalse(Approvals.said(Verdict.REJECT, SaveResult(Outcome.REFUSED, "No.", Trace("t", "a", 0L, emptyList())), "cause_not_for_approve").done)
    }

    /** #460 review: the fingerprint question's remark is cut at a whole character, never inside an emoji. */
    @Test
    fun aShownRemarkIsCutAtAWholeCharacter() {
        val cut = Approvals.shownRemark("a".repeat(59) + "\uD83D\uDE00" + "bbb")
        assertEquals("a".repeat(59) + "...", cut)
        assertFalse(cut.any { Character.isSurrogate(it) })
        // A cut right after a joiner leaves no joiner at the end.
        assertEquals("a".repeat(57) + "\uD83D\uDC69...", Approvals.shownRemark("a".repeat(57) + "\uD83D\uDC69\u200D\uD83D\uDC67" + "bb"))
        assertEquals("short", Approvals.shownRemark("short"))
    }

    @Test
    fun f3_aFlagNeedsARemarkOfAtMost2000Characters() {
        assertEquals("Write what is wrong. A flag needs a remark.", Approvals.remarkProblem(Verdict.FLAG, "  "))
        assertEquals("At most 2,000 characters.", Approvals.remarkProblem(Verdict.FLAG, "x".repeat(2001)))
        assertNull(Approvals.remarkProblem(Verdict.FLAG, "x".repeat(2000)))
        assertNull(Approvals.remarkProblem(Verdict.VERIFY, ""))
        assertNull(Approvals.remarkProblem(Verdict.REJECT, ""))
    }

    @Test
    fun f4_n26_aReasonAskedForARejectionNeedsFiveVisibleCharacters() {
        for (v in listOf(Verdict.REJECT, Verdict.HR_REJECT)) {
            assertEquals(Presence.REASON_SHORT, Approvals.remarkProblem(v, " a b\u200Bc d ", reasonAsked = true))
            assertNull(Approvals.remarkProblem(v, "abcde", reasonAsked = true))
            assertEquals("At most 2,000 characters.", Approvals.remarkProblem(v, "x".repeat(2001), reasonAsked = true))
            assertNull(Approvals.remarkProblem(v, "", reasonAsked = false))
        }
        assertNull(Approvals.remarkProblem(Verdict.APPROVE, "", reasonAsked = true))
        assertEquals("Reject attendance: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY. Reason: Not on site", Approvals.question(Verdict.REJECT, page, remark = "Not on site"))
    }

    @Test
    fun a1_acceptedSaysWhatHappenedAndSpendsTheId() {
        assertEquals(Said("Approved.", done = true), Approvals.said(Verdict.APPROVE, result(Outcome.SAVED), null))
        assertEquals("Rejected. The day is not counted. The project manager reviews it.", Approvals.said(Verdict.REJECT, result(Outcome.SAVED), null).sentence)
        assertEquals("Verified. It goes on to the project manager.", Approvals.said(Verdict.VERIFY, result(Outcome.SAVED), null).sentence)
        assertEquals("Flagged. The project manager is told to look at it.", Approvals.said(Verdict.FLAG, result(Outcome.STORED_DIFFERENTLY), null).sentence)
    }

    @Test
    fun a2_aLostAnswerKeepsTheIdSoTheRetryIsTheSameRequest() {
        for (outcome in listOf(Outcome.NO_CONNECTION, Outcome.SERVER_FAILED, Outcome.NOT_SIGNED_IN)) {
            // b137 (G5): a lost answer or a server failure is checked by itself; signed out is not (the person signs in first).
            assertEquals(outcome.name, Said("no", done = false, keepId = true, unknown = outcome != Outcome.NOT_SIGNED_IN), Approvals.said(Verdict.APPROVE, result(outcome, "no"), null))
        }
    }

    @Test
    fun a2_aLostAnswerSaysTheAppChecksNeverToTap() {
        for (outcome in listOf(Outcome.NO_CONNECTION, Outcome.SERVER_FAILED)) {
            val lost = Approvals.said(Verdict.APPROVE, result(outcome, NO_ANSWER), null)
            assertEquals("No answer came back, so the app cannot tell yet whether it was done. It checks by itself: it is the same request, so it is done only once.", lost.sentence)
            assertTrue(lost.unknown && lost.keepId)
        }
    }

    @Test
    fun a3_stillInProgressIsSentAgainWithTheSameId() {
        val said = Approvals.said(Verdict.APPROVE, result(Outcome.REFUSED), "in_progress")
        assertTrue(said.keepId)
        assertEquals("This is still being carried out. The app checks by itself; it is the same request, so it happens once.", said.sentence)
        assertTrue(said.unknown)
        // b137: busy, when the outbox could not keep it, is checked by itself too, with the same ID.
        val busy = Approvals.said(Verdict.APPROVE, result(Outcome.REFUSED), "busy")
        assertTrue(busy.keepId && busy.unknown && !busy.done)
        // P319: a kind set to 0 hours is not kept: look again and decide again.
        assertEquals(Said(SignedDecision.BUSY_NOT_KEPT, false, lookAgain = true), Approvals.said(Verdict.APPROVE, result(Outcome.REFUSED), SignedDecision.BUSY_NOT_KEPT_CODE))
    }

    @Test
    fun a4_aChangedEntryIsLookedAtAgain() {
        assertEquals(Said("This changed after you opened it. Nothing was decided. Look at it again.", done = false, lookAgain = true), Approvals.said(Verdict.REJECT, result(Outcome.REFUSED), "changed"))
    }

    @Test
    fun a5_toA8_eachRefusalSaysItsOwnSentence() {
        assertEquals("You may not decide this one. Nothing was decided.", Approvals.said(Verdict.APPROVE, result(Outcome.NOT_ALLOWED), null).sentence)
        assertEquals("You may not decide this one. Nothing was decided.", Approvals.said(Verdict.APPROVE, result(Outcome.REFUSED), "not_allowed").sentence)
        assertEquals("Write what is wrong. A flag needs a remark.", Approvals.said(Verdict.FLAG, result(Outcome.REFUSED), "reason_needed").sentence)
        // A6 (N26): a server that asks a reason for a rejection: it is typed in the app, never the web.
        for (v in listOf(Verdict.REJECT, Verdict.HR_REJECT))
            assertEquals(Said("The company system asks for a reason. Write it below, then reject again.", done = false, reason = true), Approvals.said(v, result(Outcome.REFUSED), "reason_needed"))
        assertEquals("The remark is too long: at most 2,000 characters.", Approvals.said(Verdict.FLAG, result(Outcome.REFUSED), "remarks_too_long").sentence)
        for (code in listOf("return_off", "decision_unknown")) assertEquals("The company system does not take this decision. Nothing was decided. Update the app.", Approvals.said(Verdict.VERIFY, result(Outcome.REFUSED), code).sentence)
        val used = Approvals.said(Verdict.APPROVE, result(Outcome.REFUSED), "request_id_used")
        assertEquals("The company system could not take this request. Open it again and decide again.", used.sentence)
        assertFalse(used.keepId)
        // Any other rule: the server's own readable sentence, and the ID is spent.
        assertEquals(Said("Already approved.", done = false), Approvals.said(Verdict.APPROVE, result(Outcome.REFUSED, "Already approved."), "refused"))
    }

    @Test
    fun a11_n26_theKeyPhoneAndPresenceRefusalsSayTheApprovalPagesSentences() {
        val expected = mapOf(
            "phone_only" to OtherApprovals.PHONE_ONLY, "sent_to_phone" to OtherApprovals.PHONE_ONLY, "no_check_in" to OtherApprovals.CHECK_IN_FIRST,
            "away_today" to OtherApprovals.AWAY_TODAY, "key_suspended" to OtherApprovals.KEY_SUSPENDED,
        )
        for ((code, sentence) in expected) for (v in Verdict.entries) for (outcome in listOf(Outcome.REFUSED, Outcome.NOT_ALLOWED)) {
            assertEquals("$code $v", Said(sentence, done = false), Approvals.said(v, result(outcome), code))
        }
    }

    @Test
    fun a9_anIdOfOtherContentOrNoIdIsSaidPlainlyAndTheIdIsSpent() {
        for (code in listOf("request_id_mismatch", "request_id_needed")) {
            val said = Approvals.said(Verdict.APPROVE, result(Outcome.REFUSED, "This request identifier was already used for a different request."), code)
            assertEquals(code, Said(Requests.sentence(code)!!, done = false), said)
            assertFalse("a new ID next time", said.keepId)
        }
    }

    @Test
    fun a10_aRepeatIsTheFirstAnswerAndSaysTheDecision() {
        // The Saver reads `repeated: true` as saved; the decision's own sentence follows, as for the first answer.
        assertEquals(Said("Approved.", done = true), Approvals.said(Verdict.APPROVE, SaveResult(Outcome.SAVED, SAVED_BEFORE, Trace("t", "a", 0L, emptyList()), mapOf("repeated" to "true")), null))
    }

    /** H1 (4.5, ead47fb): `waiting` lists each HR day once; `hr_confirmations` only gives it its row, never a second one. */
    @Test
    fun h1_anHrDayWaitsOnceAndTakesItsRowFromHrConfirmations() {
        val waiting = Approvals.waiting(mapOf("items" to listOf(
            mapOf("mark" to "a".repeat(32), "reason" to "hr_confirm", "about" to "attendance", "doctype" to Approvals.ATTENDANCE, "docname" to "FAE-9", "waiting_since" to "2026-12-02 08:00:00"),
            mapOf("mark" to "b".repeat(32), "reason" to "approval", "about" to "attendance", "doctype" to Approvals.ATTENDANCE, "docname" to "FAE-2", "waiting_since" to "2026-12-02 09:00:00"),
        )))!!
        val rows = Approvals.hrRows(listOf(hrRow("FAE-9", checkoutOnly = true), hrRow("FAE-77", checkoutOnly = false)))
        val listed = Approvals.withHr(waiting, rows)
        assertEquals("never a second listing", listOf("FAE-9", "FAE-2"), listed.map { it.name })
        assertEquals(HrRow(checkoutOnly = true, canConfirm = true), listed[0].hr)
        assertEquals("Check-out to confirm", Approvals.heading(listed[0]))
        assertNull(listed[1].hr)
        // hr_confirmations unreadable: listed, said so, nothing decided here.
        val unread = Approvals.withHr(waiting, null)[0]
        assertEquals("Attendance to confirm", Approvals.heading(unread))
        assertTrue(Approvals.notHere(unread, null)!!.startsWith("The check-ins waiting for HR could not be read"))
        // Read, but no row of mine (`not_allowed`, or `can_confirm` false and so left out): "You cannot decide this one here."
        val notMine = Approvals.withHr(waiting, emptyList())[0]
        assertEquals("Attendance to confirm", Approvals.heading(notMine))
        assertEquals(Approvals.NOTHING_FOR_YOU, Approvals.notHere(notMine, null))
        assertTrue(Approvals.choices(notMine, Attendance.entryPage(mapOf("name" to "FAE-9", "employee_name" to "PM", "site" to "S", "attendance_date" to "2026-12-02", "state" to "Submitted"))!!).isEmpty())
    }

    /** L3 (3.5, ead47fb): who marked, by the server's `captured_by_name`; never an ID or a mail address. */
    @Test
    fun l3_whoMarkedIsTheServersName() {
        val page = Attendance.entryPage(mapOf(
            "name" to "FAE-5", "employee_name" to "Worker Five", "site" to "SITE-A", "attendance_date" to "2026-12-02", "state" to "Approved",
            "captured_by" to "gone@example.com", "captured_by_name" to "Supervisor Gone", "captured_by_removed" to "true",
        ))!!
        assertTrue(Approvals.cautions(page).contains("Marked by Supervisor Gone, who no longer marks at this site."))
        assertTrue(Approvals.cautions(page.copy(capturedByName = null)).contains("Marked by someone who no longer marks here."))
        assertTrue(Approvals.cautions(page.copy(capturedByName = "gone@example.com")).contains("Marked by someone who no longer marks here."))
    }

    private fun hrRow(name: String, checkoutOnly: Boolean, canConfirm: Boolean = true) = mapOf(
        "name" to name, "employee" to "E1", "employee_name" to "PM A", "site" to "SITE-A", "state" to if (checkoutOnly) "Approved" else "Submitted",
        "check_in_time" to "2026-12-01 08:00:00", "check_out_time" to if (checkoutOnly) "2026-12-01 18:00:00" else null,
        "checkout_only" to checkoutOnly, "can_confirm" to canConfirm, "revision" to 4,
    )

    @Test
    fun h1_h2_hrConfirmations_aCheckOutOnlyRowIsACheckOutConfirmation() {
        val rows = Approvals.hrRows(listOf(hrRow("FAE-8", checkoutOnly = true), hrRow("FAE-7", checkoutOnly = false, canConfirm = false)))!!
        assertEquals(listOf("FAE-7", "FAE-8"), rows.map { it.name })
        assertEquals(listOf("Check-in to confirm", "Check-out to confirm"), rows.map(Approvals::heading))
        assertTrue(rows.all { Approvals.opensHere(it) && it.reason == Approvals.HR_REASON })
        assertEquals(LocalDateTime.of(2026, 12, 1, 18, 0), rows[1].since)
        // H2: Approve and Reject only with the server's `can_confirm`, through `hr_confirm`.
        assertEquals(listOf(Verdict.HR_APPROVE, Verdict.HR_REJECT), Approvals.choices(rows[1], page))
        assertEquals(emptyList<Verdict>(), Approvals.choices(rows[0], page))
        assertEquals(Approvals.HR_CONFIRM, Verdict.HR_REJECT.method)
        assertEquals(mapOf("name" to "FAE-1", "decision" to "Approve", "request_id" to "r1", "revision" to "3"), Approvals.args(Verdict.HR_APPROVE, page, "", "r1"))
        assertTrue("SD11: the revision shown is in the signed body", "\"revision\":\"3\"" in SignedDecision.body(Approvals.args(Verdict.HR_APPROVE, page, "", "r1")))
        assertEquals("Approve check-out: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY", Approvals.question(Verdict.HR_APPROVE, page, checkoutOnly = true))
        // L3: HR's question names where the PM was.
        assertEquals("Reject attendance: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY. Checked in outside the site",
            Approvals.question(Verdict.HR_REJECT, page.copy(outsideFence = true)))
        assertEquals("Approve check-out: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY. Checked in outside the site. Checked out outside the site",
            Approvals.question(Verdict.HR_APPROVE, page.copy(outsideFence = true, checkoutOutsideFence = true), checkoutOnly = true))
        assertEquals("no place in a PM's approval", "Approve attendance: Worker One, SITE-A, 01-Dec-26, SHIFT-DAY", Approvals.question(Verdict.APPROVE, page.copy(outsideFence = true)))
        // A check-in row (not `checkout_only`) the person may confirm.
        val checkIn = Approvals.hrRows(listOf(hrRow("FAE-6", checkoutOnly = false)))!!.single()
        assertEquals("Check-in to confirm", Approvals.heading(checkIn))
        assertEquals(LocalDateTime.of(2026, 12, 1, 8, 0), checkIn.since)
        assertEquals(listOf(Verdict.HR_APPROVE, Verdict.HR_REJECT), Approvals.choices(checkIn, page))
        // A damaged row: the list is unreadable, never shorter.
        assertNull(Approvals.hrRows(listOf(hrRow("FAE-8", true), hrRow("FAE-9", true) - "name")))
    }

    @Test
    fun h3_h4_hrConfirm_answers() {
        fun done(vararg f: Pair<String, String?>) = SaveResult(Outcome.SAVED, "Saved.", Trace("t", "a", 0L, emptyList()), mapOf(*f))
        assertEquals("Check-out confirmed.", Approvals.said(Verdict.HR_APPROVE, done("state" to "Approved", "checkout_confirmed" to "true"), null).sentence)
        assertEquals("Check-out not accepted. The day stays approved; HR puts it right in the exception opened for it.",
            Approvals.said(Verdict.HR_REJECT, done("state" to "Approved", "checkout_confirmed" to "false", "exception" to "FAX-1"), null).sentence)
        assertEquals("Confirmed. The day is counted.", Approvals.said(Verdict.HR_APPROVE, done("state" to "Approved"), null).sentence)
        assertEquals("Rejected. The day is not counted. An exception is opened for it.", Approvals.said(Verdict.HR_REJECT, done("state" to "Rejected"), null).sentence)
        for (code in listOf("not_for_hr", "already_decided"))
            assertEquals(Said("This no longer waits for your confirmation. Nothing was decided now.", false, reread = true), Approvals.said(Verdict.HR_APPROVE, result(Outcome.REFUSED), code))
    }

    /**
     * A12 (IN-2, the owner 6 Dec): every code `hr_confirm` answers has the app's own sentence, never the server's text, on
     * both decisions; `own_record` also as a 403.
     */
    @Test
    fun a12_in2_everyHrConfirmRefusalHasItsOwnSentence() {
        val expected = mapOf(
            "not_allowed" to Said("You may not decide this one. Nothing was decided.", false),
            "not_for_hr" to Said("This no longer waits for your confirmation. Nothing was decided now.", false, reread = true),
            "already_decided" to Said("This no longer waits for your confirmation. Nothing was decided now.", false, reread = true),
            "changed" to Said("This changed after you opened it. Nothing was decided. Look at it again.", false, lookAgain = true),
            "remarks_too_long" to Said("The remark is too long: at most 2,000 characters.", false),
            "not_approver" to Said("You are not an approver of this site. Nothing was decided.", false),
            "own_record" to Said("You cannot decide your own attendance, or an entry you recorded or verified. Nothing was decided.", false),
            "not_ready" to Said("This is not ready for a decision yet. Nothing was decided.", false, reread = true),
            "attendance_exists" to Said("HR attendance for this worker, day and shift already exists. Nothing was decided or overwritten. Ask HR.", false),
            "not_found" to Said("This could not be found. It may be gone. Nothing was decided.", false, reread = true),
            "employee_inactive" to Said("This worker is no longer active. Nothing was decided.", false, reread = true),
            "return_off" to Said("The company system does not take this decision. Nothing was decided. Update the app.", false),
            "decision_unknown" to Said("The company system does not take this decision. Nothing was decided. Update the app.", false),
        )
        for ((code, said) in expected) for (v in listOf(Verdict.HR_APPROVE, Verdict.HR_REJECT)) {
            assertEquals("$code $v", said, Approvals.said(v, result(Outcome.REFUSED, "server text"), code))
        }
        assertEquals(expected.getValue("own_record"), Approvals.said(Verdict.HR_APPROVE, result(Outcome.NOT_ALLOWED, "server text"), "own_record"))
    }

    private fun pending(mark: String, vararg more: Pair<String, Any?>) = mapOf(
        "mark" to mark, "doctype" to "Payment Entry", "name" to "ACC-PAY-0001", "action" to "pay", "about" to "payment", "version" to "2026-12-05 10:00:00.000001",
        "pushed_at" to "2026-12-05 10:01:00", "from" to "qr",
    ) + more

    @Test
    fun pp1_phonePendingIsReadStrictlyInTheServersOrder() {
        val list = Approvals.phonePending(mapOf("items" to listOf(pending(mark2), pending(mark1, "action" to "verify", "from" to "tablet", "about" to "attendance")), "count" to 2))!!
        assertEquals(listOf(mark2, mark1), list.map { it.mark })
        assertEquals(About.PAYMENT, list[0].about)
        assertEquals(LocalDateTime.of(2026, 12, 5, 10, 1), list[0].pushedAt)
        assertEquals("tablet", list[1].from)
        assertEquals(emptyList<PhonePending>(), Approvals.phonePending(mapOf("items" to emptyList<Any>())))
        // No source, or one this app does not know: no source, and the row stays.
        val unnamed = Approvals.phonePending(mapOf("items" to listOf(pending(mark1, "from" to null), pending(mark2, "from" to "apple"), pending(mark1) - "from")))!!
        assertEquals(listOf(mark1, mark2, mark1), unnamed.map { it.mark })
        assertEquals(listOf<String?>(null, null, null), unnamed.map { it.from })
        // Never shorter: a damaged row, an unknown action, a wrong mark, no items.
        assertNull(Approvals.phonePending(mapOf("count" to 0)))
        for (bad in listOf(pending(mark1) - "version", pending(mark1, "action" to "delete"), pending(mark1) - "action", pending(mark1) - "mark", pending("short"))) assertNull(Approvals.phonePending(mapOf("items" to listOf(pending(mark2), bad))))
        // An unknown sort is no sort: never text from the server.
        assertNull(Approvals.phonePending(mapOf("items" to listOf(pending(mark1, "about" to "Pay A. Example"))))!![0].about)
    }

    @Test
    fun pp2_theComputersRowsComeFirstInTheirOwnOrderWithTheChip() {
        val a = item().copy(mark = "a".repeat(32), name = "A")
        val b = item().copy(mark = "b".repeat(32), name = "B")
        val c = item().copy(mark = "c".repeat(32), name = "C")
        val sent = Approvals.phonePending(mapOf("items" to listOf(pending("c".repeat(32)), pending("b".repeat(32)), pending("9".repeat(32)))))!!
        assertEquals(listOf("C", "B", "A"), Approvals.fromComputer(listOf(a, b, c), sent).map { it.name })
        assertEquals(listOf("A", "B", "C"), Approvals.fromComputer(listOf(a, b, c), emptyList()).map { it.name })
        assertEquals("From your computer", Approvals.FROM_COMPUTER)
    }

    @Test
    fun pp3_pp4_aChangedVersionAsksForAnotherLookOnlyAfterItWasShown() {
        val sent = Approvals.phonePending(mapOf("items" to listOf(pending(mark1))))!!.single()
        assertTrue(Approvals.changedSince(sent, "2026-12-04 09:00:00.000001"))
        assertFalse(Approvals.changedSince(sent, sent.version))
        assertFalse(Approvals.changedSince(sent, null))
        assertEquals("This item changed; review it again.", Approvals.CHANGED_SINCE)
    }

    @Test
    fun pp3_u1a_aPressedVersionThatDiffersIsSaidAlsoAtTheFirstLook() {
        fun one(vararg more: Pair<String, Any?>) = Approvals.phonePending(mapOf("items" to listOf(pending(mark1, *more))))!!.single()
        val pressed = one("pressed_version" to "2026-12-05 09:00:00.000001")
        assertEquals("2026-12-05 09:00:00.000001", pressed.pressedVersion)
        assertTrue("first look", Approvals.changedSince(pressed, null))
        assertTrue(Approvals.changedSince(pressed, pressed.version))
        // The same as `version`, null or absent: nothing from this field; the app's own check stays.
        for (same in listOf(one("pressed_version" to "2026-12-05 10:00:00.000001"), one("pressed_version" to null), one())) {
            assertFalse(Approvals.changedSince(same, null))
            assertFalse(Approvals.changedSince(same, same.version))
            assertTrue(Approvals.changedSince(same, "2026-12-04 09:00:00.000001"))
        }
        // Not text, or blank: the row is damaged and the list unreadable, never shorter (fail closed).
        for (bad in listOf(1, true, listOf("x"), " ", "")) assertNull(Approvals.phonePending(mapOf("items" to listOf(pending(mark2), pending(mark1, "pressed_version" to bad)))))
    }

    /** L3 (S4, NM-1): who marked, with the role word when sent; the name alone without one. */
    @Test
    fun l3_whoMarkedWithTheRoleWord() {
        val row = mapOf("name" to "FAE-5", "employee_name" to "Worker Five", "site" to "SITE-A", "attendance_date" to "2026-12-02", "state" to "Approved",
            "captured_by" to "gone@example.com", "captured_by_name" to "Supervisor Gone", "captured_by_removed" to "true")
        assertTrue(Approvals.cautions(Attendance.entryPage(row + ("captured_by_role_word" to "Supervisor"))!!).contains("Marked by Supervisor Gone (Supervisor), who no longer marks at this site."))
        assertTrue(Approvals.cautions(Attendance.entryPage(row + ("captured_by_role_word" to null))!!).contains("Marked by Supervisor Gone, who no longer marks at this site."))
        assertTrue(Approvals.cautions(Attendance.entryPage(row - "captured_by_name" + ("captured_by_role_word" to "Supervisor"))!!).contains("Marked by someone who no longer marks here."))
        assertNull("a name that is not text: unreadable", Attendance.entryPage(row + ("captured_by_name" to listOf("x"))))
    }

    // b129: "Done today".

    @Test
    fun b129_doneTodaySaysWhatWasDecidedAndWhen_andForgetsYesterday() {
        val morning = LocalDateTime.of(2026, 12, 17, 10, 42)
        val one = DoneHere("a".repeat(32), "Attendance to approve", "Approved", true, morning)
        assertEquals("Approved 10:42", one.line)
        val two = DoneHere("b".repeat(32), "Attendance to approve", "Rejected", false, morning.plusMinutes(3))
        val kept = DoneToday.add(DoneToday.add(emptyList(), one), two)
        assertEquals(listOf(two, one), DoneToday.of(kept, morning.plusHours(1)))
        // The same thing again replaces its row.
        val again = one.copy(word = "Rejected", at = morning.plusMinutes(5))
        assertEquals(listOf(again, two), DoneToday.of(DoneToday.add(kept, again), morning.plusHours(1)))
        // After midnight: nothing of yesterday is shown, nor kept once something new is added.
        val tomorrow = morning.plusDays(1)
        assertEquals(emptyList<DoneHere>(), DoneToday.of(kept, tomorrow))
        val next = one.copy(mark = "c".repeat(32), at = tomorrow)
        assertEquals(listOf(next), DoneToday.add(kept, next))
        assertEquals(DoneToday.MAX, (1..DoneToday.MAX + 5).fold(emptyList<DoneHere>()) { list, n -> DoneToday.add(list, one.copy(mark = "%032x".format(n))) }.size)
    }

    @Test
    fun b129_theWordsOfADecisionDone() {
        assertEquals("Approved" to true, DoneToday.word(Verdict.APPROVE))
        assertEquals("Rejected" to false, DoneToday.word(Verdict.REJECT))
        assertEquals("Verified" to true, DoneToday.word(Verdict.VERIFY))
        assertEquals("Flagged" to false, DoneToday.word(Verdict.FLAG))
        assertEquals("Approved" to true, DoneToday.word(Verdict.HR_APPROVE))
        assertEquals("Rejected" to false, DoneToday.word(Verdict.HR_REJECT))
        // The mark comes from the server's intents, never from the label (Opus review of P320).
        assertEquals("Approved" to true, DoneToday.word("Approve", OtherApprovals.POSITIVE))
        assertEquals("Rejected" to false, DoneToday.word("Reject", OtherApprovals.NEGATIVE))
        assertEquals("Decline: done" to false, DoneToday.word("Decline", OtherApprovals.NEGATIVE))
        assertEquals("Submit for payment: done" to true, DoneToday.word("Submit for payment", OtherApprovals.POSITIVE))
        assertEquals("Approve: done" to null, DoneToday.word("Approve", null))
        assertEquals("Reject: done" to null, DoneToday.word("Reject", "neutral"))
        assertEquals("Approve: done" to false, DoneToday.word("Approve", OtherApprovals.NEGATIVE))
    }
}
