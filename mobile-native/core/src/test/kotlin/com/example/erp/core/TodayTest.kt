package com.example.erp.core

import java.time.LocalDateTime
import java.time.LocalTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TodayTest {
    private val now = LocalDateTime.of(2026, 11, 27, 9, 15)

    private fun kinds(facts: TodayFacts) = Today.cards(facts, now).map { it.kind }

    @Test
    fun onlyWhatAppliesIsShown() {
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts()))
        assertEquals(listOf(CardKind.MY_ATTENDANCE), kinds(TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), chatUnread = 0, mailUnread = 0)))
        // Zero of something is no card, and a person without a mailbox has no Mail card.
        val nothing = TodayFacts(returned = 0, toVerify = Waiting(0), toApprove = Waiting(0), sites = SitesDay(), mailUnread = null)
        assertEquals(emptyList<CardKind>(), kinds(nothing))
    }

    @Test
    fun aDeadlineTodayComesFirstThenMyOwnWorkThenWhatWaitsThenWhatIShouldKnow() {
        val engineer = TodayFacts(
            attendance = OwnAttendance(AttendanceState.IN, LocalTime.of(8, 57)),
            toVerify = Waiting(12, sites = 2, deadline = now.withHour(10).withMinute(0)),
            sites = SitesDay(notSent = 1, sent = 1),
            chatUnread = 3,
            mailUnread = 5,
        )
        assertEquals(listOf(CardKind.TO_VERIFY, CardKind.MY_ATTENDANCE, CardKind.MY_SITES, CardKind.CHAT, CardKind.MAIL), kinds(engineer))
        val first = Today.cards(engineer, now).first()
        assertEquals("12 entries at 2 sites. Due today, 10:00.", first.line)
        assertEquals(Lead.INBOX, first.lead)
        // Two deadlines: the nearer one first. A missed one says so.
        val both = TodayFacts(toVerify = Waiting(2, deadline = now.withHour(10).withMinute(0)), toApprove = Waiting(4, deadline = now.withHour(9).withMinute(0)))
        assertEquals(listOf(CardKind.TO_APPROVE, CardKind.TO_VERIFY), kinds(both))
        assertEquals("4 waiting. Was due today, 09:00.", Today.cards(both, now).first().line)
        // A deadline on a later day does not jump the queue: my own work for today stays first.
        val later = TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), toVerify = Waiting(2, deadline = now.plusDays(4)))
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.TO_VERIFY), kinds(later))
        // A deadline on another day never says "today", and no site count is invented.
        assertEquals("2 entries. Due 28 Nov, 10:00.", Today.cards(TodayFacts(toVerify = Waiting(2, sites = 0, deadline = now.plusDays(1).withHour(10).withMinute(0))), now).single().line)
    }

    @Test
    fun theSupervisorSeesTheTeamAndWhatCameBack() {
        val facts = TodayFacts(
            attendance = OwnAttendance(AttendanceState.NOT_IN, outsideSite = true),
            team = TeamDay(18, 24, TeamState.NOT_SENT),
            returned = 2,
            waitingToSend = 1,
            facesMissing = 6,
        )
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.MY_TEAM, CardKind.RETURNED, CardKind.WAITING_TO_SEND, CardKind.FACES_MISSING), cards.map { it.kind })
        assertEquals("Not checked in yet. You are outside the site.", cards[0].line)
        assertEquals("Marked 18 of 24. Not sent yet.", cards[1].line)
        assertEquals("2 entries were rejected.", cards[2].line)
        assertEquals("1 thing is saved on this phone and not sent yet.", cards[3].line)
        // A check-in without a time says no time; a team the app cannot describe gets no card.
        assertEquals("Checked in.", Today.cards(TodayFacts(attendance = OwnAttendance(AttendanceState.IN)), now).single().line)
        assertEquals("Checked out.", Today.cards(TodayFacts(attendance = OwnAttendance(AttendanceState.OUT)), now).single().line)
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts(team = TeamDay(0, 0, TeamState.NOT_SENT))))
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts(team = TeamDay(30, 24, TeamState.NOT_SENT))))
        // Walk F5: every card opens its place; a card whose screen is not built leads nowhere.
        assertEquals(listOf(Lead.MY_ATTENDANCE, Lead.MY_TEAM, Lead.TEAM_RECORDS, null, Lead.FACES), cards.map { it.lead })
    }

    @Test
    fun theProjectManagerSeesWhatWaitsAndHowTheSitesStand() {
        val facts = TodayFacts(
            toApprove = Waiting(8, oldestSince = now.minusHours(2)),
            sites = SitesDay(notSent = 1, verified = 1, approved = 1),
        )
        // No face queue or access request card until their own lists exist: Inbox holds neither (walk F5).
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.TO_APPROVE, CardKind.MY_SITES), cards.map { it.kind })
        assertEquals("8 waiting, the oldest for 2 h.", cards[0].line)
        assertEquals("3 sites: 1 approved, 1 verified, 1 not sent yet.", cards[1].line)
        assertEquals("All approved", Today.cards(TodayFacts(sites = SitesDay(approved = 2)), now).single().word)
    }

    @Test
    fun countsOnlyNeverAnAmountOrAName() {
        val full = TodayFacts(
            attendance = OwnAttendance(AttendanceState.OUT, LocalTime.of(17, 32)), team = TeamDay(24, 24, TeamState.APPROVED), returned = 1, waitingToSend = 3,
            toVerify = Waiting(1), toApprove = Waiting(1), sites = SitesDay(sent = 1), facesMissing = 1,
            myRequest = MyRequest(RequestKind.LEAVE, RequestState.WAITING), chatUnread = 1, mailUnread = 1,
        )
        val cards = Today.cards(full, now)
        assertEquals(CardKind.entries.toSet(), cards.map { it.kind }.toSet())
        for (card in cards) {
            assertFalse(card.line, Regex("\\d[\\d,]*\\.\\d\\d|₹|Rs").containsMatchIn(card.line)) // nothing that looks like money
        }
        // My own request is said in the app's fixed words, and its word is a state, never an action like "Open".
        val request = cards.single { it.kind == CardKind.MY_REQUESTS }
        assertEquals("Leave: waiting for approval." to "Waiting", request.line to request.word)
        assertEquals("Advance: rejected.", Today.cards(TodayFacts(myRequest = MyRequest(RequestKind.ADVANCE, RequestState.RETURNED)), now).single().line)
    }

    @Test
    fun aHolidayANewPersonAndAFailedCheckAreSaidPlainly() {
        val holiday = TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), team = TeamDay(0, 24, TeamState.NOT_SENT), holiday = true)
        assertEquals(emptyList<CardKind>(), kinds(holiday))
        assertEquals("Today is a holiday for your site. Nothing is waiting for you.", Today.emptyLine(holiday))
        assertEquals("You are set up. Your site and your team appear here when the project manager adds you.", Today.emptyLine(TodayFacts(setUp = false)))
        assertEquals("Nothing is waiting for you today.", Today.emptyLine(TodayFacts()))
        // "Nothing is waiting" is never said when something could not be checked.
        val failed = TodayFacts(failed = listOf(Source.PURCHASES, Source.LEAVE))
        assertNull(Today.emptyLine(failed))
        assertEquals("Could not check: purchases, leave. What is shown may be incomplete.", Today.failedLine(failed))
        assertNull(Today.failedLine(TodayFacts()))
        // Nor without a connection: the app cannot know, so it claims nothing. Also when nothing was ever fetched.
        assertNull(Today.emptyLine(TodayFacts(online = false, asOf = now.minusHours(3))))
        assertNull(Today.emptyLine(TodayFacts(online = false)))
        assertNull(Today.emptyLine(TodayFacts(online = false, holiday = true)))
    }

    @Test
    fun theStatusLineAndTheWarnings() {
        assertEquals(Tone.GOOD to "Up to date.", Today.status(TodayFacts(), now))
        assertEquals(Tone.GOOD to "Up to date.", Today.status(TodayFacts(clockOffMinutes = 4), now))
        // Walk F14: a check that failed is never "Up to date".
        assertEquals(Tone.CARE to "Some numbers could not be checked.", Today.status(TodayFacts(failed = listOf(Source.LEAVE)), now))
        assertEquals(Tone.CARE to "Your phone's clock is 12 minutes behind. Attendance uses the company system's time.", Today.status(TodayFacts(clockOffMinutes = -12), now))
        val offline = TodayFacts(online = false, waitingToSend = 3, asOf = now.minusMinutes(18), offlineHoursLeft = 3)
        assertEquals(Tone.PLAIN to "No connection: 3 things wait to be sent. The numbers are as of today, 08:57.", Today.status(offline, now))
        assertEquals(listOf("Without a connection the app opens for 3 more hours."), Today.warnings(offline))
        assertEquals(emptyList<String>(), Today.warnings(TodayFacts(offlineHoursLeft = 8)))
        assertEquals(listOf("Without a connection the app will not open again. Connect before you close it."), Today.warnings(TodayFacts(online = false, offlineHoursLeft = 0)))
    }

    /** Walk R3: a signed-in Cockpit has only the attendance cards, with the numbers the real screens show. */
    @Test
    fun signedInCockpitReadsTheServersAttendanceOnly() {
        val day = java.time.LocalDate.of(2026, 12, 1)
        val shift = SiteShift("NIGHT", "Night", "19:00", "07:00", day)
        val own = OwnFacts("ME", listOf(CheckInSite("S1", "Mobile Attendance QA", Fence(null, null, null, null), listOf(shift), "NIGHT", false)), emptyList())
        fun w(n: Int, state: String = Attendance.NOT_RECORDED) = TeamWorker("W$n", "fake-staff$n", state = state)
        val site = TeamSite("S1", "Mobile Attendance QA", supervisor = true, approver = false, verifier = false, shifts = listOf(shift), shiftNow = "NIGHT", assets = emptyList())
        val sheet = TeamSheet((1..10).map { w(it) }, 10, false, day, 10)
        fun record(name: String, employee: String, state: String) = SentRecord(name, employee, employee, "S1", "NIGHT", day.minusDays(3), state)
        val team = TeamFacts("ME", listOf(site), mapOf("S1" to sheet), listOf(record("A", "W3", "Rejected"), record("B", "ME", "Rejected"), record("C", "W1", "Approved")))
        val facts = Today.fromServer(own, team)
        // The names behind the count are the team's rejected records: the green card joins them with Inbox by name.
        assertEquals(1 to setOf("A"), facts.returned to facts.returnedIds)
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.MY_TEAM, CardKind.RETURNED), cards.map { it.kind })
        assertEquals("Not checked in yet.", cards[0].line)
        assertEquals("Marked 0 of 10. Not sent yet.", cards[1].line)
        // The person's own rejected check-in is in My attendance, not in the team's records.
        assertEquals("1 entry was rejected.", cards[2].line)
        assertEquals(Tone.GOOD to "Up to date.", Today.status(facts, now))
        // Nothing made up: no chat, mail, faces or approvals card.
        assertEquals(0, facts.chatUnread)
        assertEquals(0, facts.facesMissing)
        // Every entry sent, not all approved: "Sent for approval." (wherever the server sent them).
        val sent = TeamSheet(listOf(w(1, "Submitted"), w(2, "Approved")), 2, false, day, 0)
        assertEquals("Marked 2 of 2. Sent for approval.", Today.cards(Today.fromServer(own, team.copy(teams = mapOf("S1" to sent))), now)[1].line)
        // A part that could not be read is said, never a zero.
        val failed = Today.fromServer(own.copy(days = null), team.copy(records = null))
        assertEquals(listOf(Source.ATTENDANCE), failed.failed)
        assertEquals(listOf(CardKind.MY_TEAM), Today.cards(failed, now).map { it.kind })
        // Every entry sent and one rejected: said as such, not "Sent for approval." (review of e1bcfd5).
        val rejected = TeamSheet(listOf(w(1, "Rejected"), w(2, "Approved")), 2, false, day, 0)
        assertEquals("Marked 2 of 2. Sent. Some entries were rejected.", Today.cards(Today.fromServer(own, team.copy(teams = mapOf("S1" to rejected))), now)[1].line)
        // A site with no shift running now has no sheet to read: no team card, and nothing failed.
        val noShift = Today.fromServer(own, team.copy(sites = listOf(site.copy(shiftNow = null)), teams = mapOf("S1" to null)))
        assertEquals(emptyList<Source>(), noShift.failed)
        assertNull(noShift.team)
        // A shift running and its sheet unreadable: failed.
        assertEquals(listOf(Source.ATTENDANCE), Today.fromServer(own, team.copy(teams = mapOf("S1" to null))).failed)
        // A project manager (approver only) has no team card.
        assertNull(Today.fromServer(own, team.copy(sites = listOf(site.copy(supervisor = false, approver = true)), marks = false)).team)
        // No connection: said as such.
        assertFalse(Today.fromServer(own.copy(online = false), team).online)
    }

    /** Design stage 2: the vault card says counts and urgency only, and claims nothing it does not know. */
    @Test
    fun theVaultCardInEveryState() {
        val waits = Today.vault(TodayFacts(toVerify = Waiting(12, sites = 2, deadline = now.withHour(23).withMinute(30), urgent = 12), toApprove = Waiting(8, oldestSince = now.minusHours(2))), now)!!
        assertEquals("20 waiting", waits.figure)
        assertEquals("12 to verify, due 23:30 · 8 to decide, the oldest 2 h", waits.line)
        assertEquals(12, waits.urgent)
        assertTrue(waits.open)
        // A holiday hides the day's own cards, never what waits for a decision.
        assertEquals("8 waiting", Today.vault(TodayFacts(toApprove = Waiting(8), holiday = true), now)?.figure)
        for (nothing in listOf(TodayFacts(), TodayFacts(toVerify = Waiting(0), toApprove = Waiting(0)))) {
            // Nothing waits: no card at all (design C1: the card only when approvals are pending).
            assertEquals(null, Today.vault(nothing, now))
        }
        assertEquals("Waiting for fingerprint", waits.label)
        // Not read, or no connection: no number, no all-clear, no button; also when an older count is at hand.
        // Under a plain label, never "Waiting for fingerprint": nothing is known to wait.
        val failed = Today.vault(TodayFacts(toApprove = Waiting(3), failed = listOf(Source.APPROVALS)), now)!!
        assertEquals(Vault("Approvals", "Could not be read", "", 0), failed)
        // No connection and no list held: nothing is claimed.
        val offline = Today.vault(TodayFacts(toApprove = Waiting(3, urgent = 3), online = false, failed = listOf(Source.APPROVALS)), now)!!
        assertEquals(Vault("Offline", "Not known", "No connection. The number shows when the phone is connected again.", 0), offline)
        // No connection while a list is held (the bar still shows its number): the same count, said as last read.
        val kept = Today.vault(TodayFacts(toApprove = Waiting(3, urgent = 1), online = false), now)!!
        assertEquals(Vault("Waiting for fingerprint", "3 waiting", "3 to decide · no connection, as last read", 1, VaultAction("Open Inbox", Lead.INBOX)), kept)
        assertEquals(null, Today.vault(TodayFacts(toApprove = Waiting(0), online = false), now))
        // "Fingerprint" only when everything counted waits for one here; otherwise the plain label.
        assertEquals("Needs you now", Today.vault(TodayFacts(toVerify = Waiting(2), toApprove = Waiting(1, signed = false)), now)!!.label)
        // The unreadable list is said once: by the card, so the line of failed checks leaves it out and names the rest.
        val two = TodayFacts(failed = listOf(Source.APPROVALS, Source.TASKS))
        assertEquals(null, Today.failedLine(TodayFacts(failed = listOf(Source.APPROVALS)), said = setOf(Source.APPROVALS)))
        assertEquals("Could not check: tasks. What is shown may be incomplete.", Today.failedLine(two, said = setOf(Source.APPROVALS)))
        assertEquals("Could not check: approvals, tasks. What is shown may be incomplete.", Today.failedLine(two))
        // Another source that failed does not hide the count.
        assertEquals("3 waiting", Today.vault(TodayFacts(toApprove = Waiting(3), failed = listOf(Source.LEAVE)), now)?.figure)
        // Never an amount, a rupee sign or "sign" on the card, whatever the state.
        for (card in listOf(waits, failed, offline)) assertTrue(listOf(card.line, card.figure).none { "₹" in it || "sign" in it.lowercase() })
    }

    @Test
    fun theServersInboxListBecomesCountsTheOldestWaitAndWhatIsUrgent() {
        fun item(reason: String, since: LocalDateTime? = null, deadline: LocalDateTime? = null) = WaitingItem("m", reason, null, "Doc", "private-name-1", since, deadline)
        val facts = Today.withInbox(
            TodayFacts(),
            listOf(
                item("verify", deadline = now.minusDays(1)), item("verify", deadline = now.plusDays(2)), item("approval", since = now.minusHours(5)),
                item("hr_confirm", since = now.minusHours(1), deadline = now.withHour(23).withMinute(0)), item("returned"),
            ),
            now,
        )
        assertEquals(Waiting(2, sites = 0, deadline = now.minusDays(1), urgent = 1, signed = false), facts.toVerify)
        // Only an attendance entry that came back is counted apart; "returned" on another kind of document stays with the decisions.
        // It is corrected on the web and the HR row has no "can confirm": not everything here waits for a fingerprint.
        assertEquals(emptySet<String>(), facts.inboxReturned)
        assertEquals(Waiting(3, sites = 0, oldestSince = now.minusHours(5), deadline = now.withHour(23).withMinute(0), urgent = 1, signed = false), facts.toApprove)
        assertEquals("Needs you now", Today.vault(facts, now)!!.label)
        fun entry(reason: String, hr: HrRow? = null) = WaitingItem("m", reason, About.ATTENDANCE, Approvals.ATTENDANCE, "n", null, null, hr = hr)
        assertEquals(
            listOf(true, true, true, false, false, false, false),
            listOf(
                entry("approval"), entry("verify"), entry(Approvals.HR_REASON, HrRow(checkoutOnly = false, canConfirm = true)),
                entry(Approvals.HR_REASON, HrRow(checkoutOnly = false, canConfirm = false)), entry(Approvals.HR_REASON), entry("returned"),
                entry("approval").copy(doctype = Approvals.PRESENCE, about = null),
            ).map(Approvals::signedHere),
        )
        assertEquals("Waiting for fingerprint", Today.vault(Today.withInbox(TodayFacts(), listOf(entry("approval"), entry("verify")), now), now)!!.label)
        val card = Today.vault(facts, now)!!
        assertEquals("5 waiting", card.figure)
        assertEquals(2, card.urgent)
        // Nothing of an item but its reason, its wait and its deadline reaches the card.
        assertTrue(card.line, "private-name-1" !in card.line && "Doc" !in card.line)
        // An empty list is "nothing", a list that could not be read is named and never zero.
        assertEquals(null, Today.vault(Today.withInbox(TodayFacts(), emptyList(), now), now))
        val unread = Today.withInbox(TodayFacts(), null, now)
        assertEquals(listOf(Source.APPROVALS), unread.failed)
        assertEquals("Could not be read", Today.vault(unread, now)?.figure)
        assertEquals(null, Today.emptyLine(unread))
    }

    /**
     * Seen on the phone, 5 Dec: an entry that came back may be an Inbox item and in the sent records. The green card
     * counts it once, by its document name, never as a decision, and leads to Inbox for what is there (Inbox is where
     * such an entry can still be corrected); the sent records are the place only of entries that are only there.
     */
    @Test
    fun anEntryThatCameBackIsCountedOnceByItsNameAndNeverAsADecision() {
        fun item(reason: String, name: String = "E1") = WaitingItem("m", reason, About.ATTENDANCE, Approvals.ATTENDANCE, name, now.minusDays(6), null)
        fun records(vararg names: String) = TodayFacts(returned = names.size, returnedIds = names.toSet())
        val team = VaultAction("Correct rejected", Lead.TEAM_RECORDS)
        val inbox = VaultAction("Open Inbox", Lead.INBOX)
        val chip = listOf(VaultAction("1 rejected", Lead.TEAM_RECORDS))
        // The same name in both: one, nothing "to decide", the pill to Inbox, no chip.
        val both = Today.withInbox(records("E1"), listOf(item(Approvals.RETURNED)), now)
        assertEquals(null, both.toApprove)
        assertEquals(Vault("Needs you now", "1 needs you", "1 rejected to correct", 0, inbox), Today.vault(both, now))
        // Two different names: two, the pill to Inbox, the records' own one as a chip.
        val apart = Today.withInbox(records("E2"), listOf(item(Approvals.RETURNED)), now)
        assertEquals(Vault("Needs you now", "2 need you", "2 rejected to correct", 0, inbox, chip), Today.vault(apart, now))
        // Only in the records: the records' pill.
        assertEquals(Vault("Needs you now", "1 needs you", "1 rejected to correct", 0, team), Today.vault(Today.withInbox(records("E2"), emptyList(), now), now))
        // Three in the records, one of them also in Inbox: three; the chip counts the two that are only in the records.
        val three = Today.vault(Today.withInbox(records("E1", "E2", "E3"), listOf(item(Approvals.RETURNED)), now), now)!!
        assertEquals("3 need you" to listOf(VaultAction("2 rejected", Lead.TEAM_RECORDS)), three.figure to three.chips)
        // No sent records (not read, or the person has no such place): still one to correct, from Inbox.
        val alone = Today.withInbox(TodayFacts(), listOf(item(Approvals.RETURNED)), now)
        for (open in listOf(Lead.entries.toSet(), setOf(Lead.INBOX))) assertEquals(Vault("Needs you now", "1 needs you", "1 rejected to correct", 0, inbox), Today.vault(alone, now, open))
        assertEquals(Vault("Needs you now", "1 needs you", "1 rejected to correct", 0, inbox), Today.vault(both, now, setOf(Lead.INBOX)))
        // Without Inbox the records count all of theirs; an Inbox item alone is then nowhere to open.
        assertEquals(Vault("Needs you now", "1 needs you", "1 rejected to correct", 0, team), Today.vault(both, now, setOf(Lead.TEAM_RECORDS)))
        assertEquals(null, Today.vault(alone, now, setOf(Lead.TEAM_RECORDS)))
        // One real decision and the one that came back: two, each said once; a chip only for an entry the records alone hold.
        val two = Today.withInbox(records("E1"), listOf(item("approval", "E9"), item(Approvals.RETURNED)), now)
        assertEquals(Vault("Needs you now", "2 need you", "1 to decide, the oldest 6 days · 1 rejected to correct", 0, inbox), Today.vault(two, now))
        val twoApart = Today.withInbox(records("E2"), listOf(item("approval", "E9"), item(Approvals.RETURNED)), now)
        assertEquals(Vault("Needs you now", "3 need you", "1 to decide, the oldest 6 days · 2 rejected to correct", 0, inbox, chip), Today.vault(twoApart, now))
        // To decide, to verify and one that came back through Inbox: the line names it ahead of "to verify" (it has no chip).
        val threeKinds = Today.vault(Today.withInbox(records("E1"), listOf(item("approval", "E9"), item("verify", "E8"), item(Approvals.RETURNED)), now), now)!!
        assertEquals(Vault("Needs you now", "3 need you", "1 to decide, the oldest 6 days · 1 rejected to correct", 0, inbox), threeKinds)
        // Held without a connection: what came back through Inbox stays on the line (it has no chip), then "as last read".
        assertEquals("1 rejected to correct · no connection, as last read", Today.vault(alone.copy(online = false), now)!!.line)
        assertEquals("1 to decide, the oldest 6 days · 1 rejected to correct · no connection, as last read", Today.vault(two.copy(online = false), now)!!.line)
    }

    @Test
    fun theTasksCardCountsByKindAsTheBarDoes() {
        val none = TaskLists(emptyList(), emptyList(), emptyList(), null)
        assertEquals(TasksDay(0, 0, 0), Today.withTasks(TodayFacts(), none, now, listOf("overdue", "today", "to_confirm")).tasks)
        // A part the setting leaves out of the bar's number is not counted here either (B51).
        assertEquals(TasksDay(overdue = 0), Today.withTasks(TodayFacts(), none, now, listOf("overdue")).tasks)
        val unread = Today.withTasks(TodayFacts(), null, now, listOf("overdue"))
        assertEquals(null to listOf(Source.TASKS), unread.tasks to unread.failed)
        assertEquals("Could not check: tasks. What is shown may be incomplete.", Today.failedLine(unread))
        val day = TasksDay(overdue = 2, dueToday = 1, toConfirm = 3)
        assertEquals(6, day.count)
        assertEquals(
            listOf(
                TaskRow("Overdue", "2 tasks are past the due date.", Tone.WRONG, "2 late"),
                TaskRow("Due today", "1 task to finish today.", Tone.CARE, "1 today"),
                TaskRow("To confirm", "3 tasks wait for your confirmation.", Tone.WAITING, "3"),
            ),
            Today.taskRows(day),
        )
        assertEquals(emptyList<TaskRow>(), Today.taskRows(TasksDay(overdue = 0, dueToday = null)))
        // Lists with tasks in them: each kind is the bar's own count of it (`Tasks.count`), and together the bar's number.
        fun task(name: String, due: java.time.LocalDate?, state: TaskState = TaskState.OPEN) = TeamTask(name, name, state = state, dueDate = due)
        val today = now.toLocalDate()
        val lists = TaskLists(
            mine = listOf(task("a", today.minusDays(3)), task("b", today.minusDays(1)), task("c", today), task("d", today.plusDays(2)), task("e", null)),
            toConfirm = listOf(task("f", today), task("g", null), task("h", today.minusDays(9))), givenByMe = listOf(task("i", today)), team = listOf(task("j", today.minusDays(1))),
        )
        val all = listOf("overdue", "today", "to_confirm")
        val counted = Today.withTasks(TodayFacts(), lists, now, all).tasks!!
        assertEquals(TasksDay(overdue = 2, dueToday = 1, toConfirm = 3), counted)
        assertEquals(Tasks.count(lists, today, all), counted.count)
        for (parts in listOf(listOf("overdue"), listOf("today", "to_confirm"), emptyList())) {
            assertEquals("$parts", Tasks.count(lists, today, parts), Today.withTasks(TodayFacts(), lists, now, parts).tasks!!.count)
        }
        assertEquals(listOf("2 late", "1 today", "3"), Today.taskRows(counted).map { it.word })
    }

    /** The owner, 5 Dec: the green card by what the person must act on, never by a role's name. */
    @Test
    fun theGreenCardHoldsWhatThePersonMustActOnMostPressingFirst() {
        val inbox = VaultAction("Open Inbox", Lead.INBOX)
        val team = VaultAction("Correct rejected", Lead.TEAM_RECORDS)
        // Decisions alone (approvers, managers, HR): "waiting", the fingerprint label, one pill.
        assertEquals(Vault("Waiting for fingerprint", "8 waiting", "8 to decide, the oldest 2 h", 0, inbox), Today.vault(TodayFacts(toApprove = Waiting(8, oldestSince = now.minusHours(2))), now))
        // Verifying alone, due today: urgent, with its time.
        assertEquals(
            Vault("Waiting for fingerprint", "12 waiting", "12 to verify, due 23:30", 12, inbox),
            Today.vault(TodayFacts(toVerify = Waiting(12, sites = 2, deadline = now.withHour(23).withMinute(30), urgent = 12)), now),
        )
        // Rejected alone (a supervisor whose team entries came back): "need you", not a fingerprint, the pill to My sent records.
        assertEquals(Vault("Needs you now", "3 need you", "3 rejected to correct", 0, team), Today.vault(TodayFacts(returned = 3), now))
        assertEquals("1 needs you" to "1 rejected to correct", Today.vault(TodayFacts(returned = 1), now)!!.let { it.figure to it.line })
        // Mixed: to decide, to verify, rejected, in that order; the total; the first two kinds on the line, the third in the
        // figure only; one pill to Inbox and a chip to the sent records.
        val mixed = Today.vault(TodayFacts(toVerify = Waiting(2, sites = 0), toApprove = Waiting(5), returned = 1), now)!!
        assertEquals(Vault("Needs you now", "8 need you", "5 to decide · 2 to verify", 0, inbox, listOf(VaultAction("1 rejected", Lead.TEAM_RECORDS))), mixed)
        // A kind due today or already goes first, whatever it is; the pill and the chip follow.
        val soon = Today.vault(TodayFacts(toVerify = Waiting(2, sites = 0, deadline = now.minusDays(1), urgent = 2), toApprove = Waiting(5), returned = 1), now)!!
        assertEquals("2 to verify, was due yesterday, 09:15 · 5 to decide", soon.line)
        assertEquals(inbox to listOf(VaultAction("1 rejected", Lead.TEAM_RECORDS)), soon.action to soon.chips)
        assertEquals(2, soon.urgent)
        // Two kinds with a place each: the pill to Inbox, the rejected as a chip; the line says both.
        assertEquals(Vault("Needs you now", "6 need you", "5 to decide · 1 rejected to correct", 0, inbox, listOf(VaultAction("1 rejected", Lead.TEAM_RECORDS))), Today.vault(TodayFacts(toApprove = Waiting(5), returned = 1), now))
        // A deadline not today: said with its day; the oldest wait only without a deadline.
        assertEquals("5 to decide, due ${Format.inSentence(now.plusDays(2), now)}", Today.vault(TodayFacts(toApprove = Waiting(5, oldestSince = now.minusHours(2), deadline = now.plusDays(2))), now)!!.line)
        // A kind never appears for a place the person lacks: without My team no rejected, without Inbox no decisions.
        assertEquals(Vault("Waiting for fingerprint", "5 waiting", "5 to decide", 0, inbox), Today.vault(TodayFacts(toApprove = Waiting(5), returned = 1), now, setOf(Lead.INBOX)))
        assertEquals(Vault("Needs you now", "1 needs you", "1 rejected to correct", 0, team), Today.vault(TodayFacts(toApprove = Waiting(5), returned = 1), now, setOf(Lead.TEAM_RECORDS)))
        assertEquals(null, Today.vault(TodayFacts(toApprove = Waiting(5), returned = 1), now, emptySet()))
        // Nothing to act on: no card.
        assertEquals(null, Today.vault(TodayFacts(), now))
        // The Inbox list unreadable while the rejected are known: what is known is shown; the page names the rest.
        val partly = Today.vault(TodayFacts(returned = 2, failed = listOf(Source.APPROVALS)), now)!!
        assertEquals(Vault("Needs you now", "2 need you", "2 rejected to correct", 0, team), partly)
        assertEquals("Could not check: approvals. What is shown may be incomplete.", Today.failedLine(TodayFacts(returned = 2, failed = listOf(Source.APPROVALS))))
        // Never a name, a title or an amount on the line, whatever the state; one line, never a second.
        for (card in listOf(mixed, soon, partly)) assertTrue(card.line, !card.line.contains("₹") && !card.line.contains(Regex("[a-z]+@|private|\\n")) && card.line.split(" · ").size <= 2)
    }

    @Test
    fun theCrewLineNeverRepeatsTheFigureAndTheInitialsAreTheNamesOwn() {
        for (state in TeamState.entries) {
            val line = Today.crewLine(TeamDay(24, 28, state))
            assertTrue(line, line.startsWith("Marked so far. ") && line.none { it.isDigit() })
        }
        assertEquals("Marked so far. Sent, with the engineer.", Today.crewLine(TeamDay(24, 28, TeamState.WITH_ENGINEER)))
        assertEquals(
            listOf("VD", "V", "AB", "ÉL", null, null, null, null),
            listOf("Vasu Dev", "vasu", "  anil   b. chandra ", "élan lee", null, "", "  ", "person@example.com").map(Today::initials),
        )
    }
}
