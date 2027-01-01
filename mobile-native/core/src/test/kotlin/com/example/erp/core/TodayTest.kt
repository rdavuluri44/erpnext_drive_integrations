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
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts(online = true)))
        assertEquals(listOf(CardKind.MY_ATTENDANCE), kinds(TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), chatUnread = 0, mailUnread = 0, online = true)))
        // Zero of something is no card, and a person without a mailbox has no Mail card.
        val nothing = TodayFacts(returned = 0, toVerify = Waiting(0), toApprove = Waiting(0), sites = SitesDay(), mailUnread = null, online = true)
        assertEquals(emptyList<CardKind>(), kinds(nothing))
    }

    @Test
    fun aDeadlineTodayComesFirstThenMyOwnWorkThenWhatWaitsThenWhatIShouldKnow() {
        val engineer = TodayFacts(
            attendance = OwnAttendance(AttendanceState.IN, LocalTime.of(8, 57)),
            toVerify = Waiting(12, sites = 2, deadline = now.withHour(10).withMinute(0)),
            sites = SitesDay(notSent = 1, sent = 1),
            chatUnread = 3,
            mailUnread = 5, online = true,
        )
        assertEquals(listOf(CardKind.TO_VERIFY, CardKind.MY_ATTENDANCE, CardKind.MY_SITES, CardKind.CHAT, CardKind.MAIL), kinds(engineer))
        val first = Today.cards(engineer, now).first()
        assertEquals("12 entries at 2 sites. Due today, 10:00.", first.line)
        assertEquals(Lead.INBOX, first.lead)
        // Two deadlines: the nearer one first. A missed one says so.
        val both = TodayFacts(toVerify = Waiting(2, deadline = now.withHour(10).withMinute(0)), toApprove = Waiting(4, deadline = now.withHour(9).withMinute(0)), online = true)
        assertEquals(listOf(CardKind.TO_APPROVE, CardKind.TO_VERIFY), kinds(both))
        assertEquals("4 waiting. Was due today, 09:00.", Today.cards(both, now).first().line)
        // A deadline on a later day does not jump the queue: my own work for today stays first.
        val later = TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), toVerify = Waiting(2, deadline = now.plusDays(4)), online = true)
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.TO_VERIFY), kinds(later))
        // A deadline on another day never says "today", and no site count is invented.
        assertEquals("2 entries. Due 28-Nov, 10:00.", Today.cards(TodayFacts(toVerify = Waiting(2, sites = 0, deadline = now.plusDays(1).withHour(10).withMinute(0)), online = true), now).single().line)
    }

    @Test
    fun theSupervisorSeesTheTeamAndWhatCameBack() {
        val facts = TodayFacts(
            attendance = OwnAttendance(AttendanceState.NOT_IN, outsideSite = true),
            team = TeamDay(18, 24, TeamState.NOT_SENT),
            returned = 2,
            waitingToSend = 1,
            facesMissing = 6, online = true,
        )
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.MY_ATTENDANCE, CardKind.MY_TEAM, CardKind.RETURNED, CardKind.WAITING_TO_SEND, CardKind.FACES_MISSING), cards.map { it.kind })
        assertEquals("Not checked in yet. You are outside the site.", cards[0].line)
        assertEquals("Marked 18 of 24. Not sent yet.", cards[1].line)
        assertEquals("2 entries were rejected.", cards[2].line)
        assertEquals("1 thing is saved on this phone and not sent yet.", cards[3].line)
        // A check-in without a time says no time; a team the app cannot describe gets no card.
        assertEquals("Checked in.", Today.cards(TodayFacts(attendance = OwnAttendance(AttendanceState.IN), online = true), now).single().line)
        assertEquals("Checked out.", Today.cards(TodayFacts(attendance = OwnAttendance(AttendanceState.OUT), online = true), now).single().line)
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts(team = TeamDay(0, 0, TeamState.NOT_SENT), online = true)))
        assertEquals(emptyList<CardKind>(), kinds(TodayFacts(team = TeamDay(30, 24, TeamState.NOT_SENT), online = true)))
        // Walk F5: every card opens its place; a card whose screen is not built leads nowhere.
        assertEquals(listOf(Lead.MY_ATTENDANCE, Lead.MY_TEAM, Lead.TEAM_RECORDS, null, Lead.FACES), cards.map { it.lead })
    }

    @Test
    fun theProjectManagerSeesWhatWaitsAndHowTheSitesStand() {
        val facts = TodayFacts(
            toApprove = Waiting(8, oldestSince = now.minusHours(2)),
            sites = SitesDay(notSent = 1, verified = 1, approved = 1), online = true,
        )
        // No face queue or access request card until their own lists exist: Inbox holds neither (walk F5).
        val cards = Today.cards(facts, now)
        assertEquals(listOf(CardKind.TO_APPROVE, CardKind.MY_SITES), cards.map { it.kind })
        assertEquals("8 waiting, the oldest for 2 h.", cards[0].line)
        assertEquals("3 sites: 1 approved, 1 verified, 1 not sent yet.", cards[1].line)
        assertEquals("All approved", Today.cards(TodayFacts(sites = SitesDay(approved = 2), online = true), now).single().word)
    }

    @Test
    fun countsOnlyNeverAnAmountOrAName() {
        val full = TodayFacts(
            attendance = OwnAttendance(AttendanceState.OUT, LocalTime.of(17, 32)), team = TeamDay(24, 24, TeamState.APPROVED), returned = 1, waitingToSend = 3,
            toVerify = Waiting(1), toApprove = Waiting(1), sites = SitesDay(sent = 1), facesMissing = 1,
            myRequest = MyRequest(RequestKind.LEAVE, RequestState.WAITING), chatUnread = 1, mailUnread = 1, online = true,
        )
        val cards = Today.cards(full, now)
        assertEquals(CardKind.entries.toSet(), cards.map { it.kind }.toSet())
        for (card in cards) {
            assertFalse(card.line, Regex("\\d[\\d,]*\\.\\d\\d|₹|Rs").containsMatchIn(card.line)) // nothing that looks like money
        }
        // My own request is said in the app's fixed words, and its word is a state, never an action like "Open".
        val request = cards.single { it.kind == CardKind.MY_REQUESTS }
        assertEquals("Leave: waiting for approval." to "Waiting", request.line to request.word)
        assertEquals("Advance: rejected.", Today.cards(TodayFacts(myRequest = MyRequest(RequestKind.ADVANCE, RequestState.RETURNED), online = true), now).single().line)
    }

    @Test
    fun aHolidayANewPersonAndAFailedCheckAreSaidPlainly() {
        val holiday = TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN), team = TeamDay(0, 24, TeamState.NOT_SENT), holiday = true, online = true)
        assertEquals(emptyList<CardKind>(), kinds(holiday))
        assertEquals("Today is a holiday for your site. Nothing is waiting for you.", Today.emptyLine(holiday))
        assertEquals("You are set up. Your site and your team appear here when the project manager adds you.", Today.emptyLine(TodayFacts(setUp = false, online = true)))
        assertEquals("Nothing is waiting for you today.", Today.emptyLine(TodayFacts(online = true)))
        // "Nothing is waiting" is never said when something could not be checked.
        val failed = TodayFacts(failed = listOf(Source.PURCHASES, Source.LEAVE), online = true)
        assertNull(Today.emptyLine(failed))
        assertEquals("Could not check: purchases, leave. What is shown may be incomplete.", Today.failedLine(failed))
        assertNull(Today.failedLine(TodayFacts(online = true)))
        // Nor without a connection: the app cannot know, so it claims nothing. Also when nothing was ever fetched.
        assertNull(Today.emptyLine(TodayFacts(online = false, asOf = now.minusHours(3))))
        assertNull(Today.emptyLine(TodayFacts(online = false)))
        assertNull(Today.emptyLine(TodayFacts(online = false, holiday = true)))
    }

    @Test
    fun theStatusLineAndTheWarnings() {
        assertEquals(Tone.GOOD to "Up to date.", Today.status(TodayFacts(online = true), now))
        assertEquals(Tone.GOOD to "Up to date.", Today.status(TodayFacts(clockOffMinutes = 4, online = true), now))
        // Walk F14: a check that failed is never "Up to date".
        assertEquals(Tone.CARE to "Some numbers could not be checked.", Today.status(TodayFacts(failed = listOf(Source.LEAVE), online = true), now))
        assertEquals(Tone.CARE to "Your phone's clock is 12 minutes behind. Attendance uses the company system's time.", Today.status(TodayFacts(clockOffMinutes = -12, online = true), now))
        val offline = TodayFacts(online = false, waitingToSend = 3, asOf = now.minusMinutes(18), offlineHoursLeft = 3)
        assertEquals(Tone.PLAIN to "No connection: 3 things wait to be sent. The numbers are as of today, 08:57.", Today.status(offline, now))
        assertEquals(listOf("Without a connection the app opens for 3 more hours."), Today.warnings(offline))
        assertEquals(emptyList<String>(), Today.warnings(TodayFacts(offlineHoursLeft = 8, online = true)))
        assertEquals(listOf("Without a connection the app will not open again. Connect before you close it."), Today.warnings(TodayFacts(online = false, offlineHoursLeft = 0)))
    }

    /** Walk R3: a signed-in Cockpit has only the attendance cards, with the numbers the real screens show. */
    @Test
    fun signedInCockpitReadsTheServersAttendanceOnly() {
        val day = java.time.LocalDate.of(2026, 12, 1)
        val shift = SiteShift("NIGHT", "Night", "19:00", "07:00", day)
        val own = OwnFacts("ME", listOf(CheckInSite("S1", "Mobile Attendance QA", Fence(null, null, null, null), listOf(shift), "NIGHT", false)), emptyList(), online = true)
        fun w(n: Int, state: String = Attendance.NOT_RECORDED) = TeamWorker("W$n", "fake-staff$n", state = state)
        val site = TeamSite("S1", "Mobile Attendance QA", supervisor = true, approver = false, verifier = false, shifts = listOf(shift), shiftNow = "NIGHT", assets = emptyList())
        val sheet = TeamSheet((1..10).map { w(it) }, 10, false, day, 10)
        fun record(name: String, employee: String, state: String) = SentRecord(name, employee, employee, "S1", "NIGHT", day.minusDays(3), state)
        val team = TeamFacts("ME", listOf(site), mapOf("S1" to sheet), listOf(record("A", "W3", "Rejected"), record("B", "ME", "Rejected"), record("C", "W1", "Approved")), online = true)
        val facts = Today.fromServer(own, team)
        // The team's rejected records are counted for the information card only (P159: nothing to correct).
        assertEquals(1, facts.returned)
        assertNull("a rejected team entry is not on the green card", Today.vault(facts, now))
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
        val waits = Today.vault(TodayFacts(toVerify = Waiting(12, sites = 2, deadline = now.withHour(23).withMinute(30), urgent = 12), toApprove = Waiting(8, oldestSince = now.minusHours(2)), online = true), now)!!
        assertEquals("20 waiting", waits.figure)
        assertEquals("12 to verify, due 23:30 · 8 to decide, the oldest 2 h", waits.line)
        assertEquals(12, waits.urgent)
        assertTrue(waits.open)
        // A holiday hides the day's own cards, never what waits for a decision.
        assertEquals("8 waiting", Today.vault(TodayFacts(toApprove = Waiting(8), holiday = true, online = true), now)?.figure)
        for (nothing in listOf(TodayFacts(online = true), TodayFacts(toVerify = Waiting(0), toApprove = Waiting(0), online = true))) {
            // Nothing waits: no card at all (design C1: the card only when approvals are pending).
            assertEquals(null, Today.vault(nothing, now))
        }
        assertEquals("Waiting for fingerprint", waits.label)
        // Not read, or no connection: no number, no all-clear, no button; also when an older count is at hand.
        // Under a plain label, never "Waiting for fingerprint": nothing is known to wait.
        val failed = Today.vault(TodayFacts(toApprove = Waiting(3), failed = listOf(Source.APPROVALS), online = true), now)!!
        assertEquals(Vault("Approvals", "Could not be read", "", 0), failed)
        // No connection and no list held: nothing is claimed.
        val offline = Today.vault(TodayFacts(toApprove = Waiting(3, urgent = 3), online = false, failed = listOf(Source.APPROVALS)), now)!!
        assertEquals(Vault("Offline", "Not known", "No connection. The number shows when the phone is connected again.", 0), offline)
        // No connection while a list is held (the bar still shows its number): the same count, said as last read.
        val kept = Today.vault(TodayFacts(toApprove = Waiting(3, urgent = 1), online = false), now)!!
        assertEquals(Vault("Waiting for fingerprint", "3 waiting", "3 to decide · no connection, as last read", 1, VaultAction("Open Inbox", Lead.INBOX)), kept)
        assertEquals(null, Today.vault(TodayFacts(toApprove = Waiting(0), online = false), now))
        // "Fingerprint" only when everything counted waits for one here; otherwise the plain label.
        assertEquals("Needs you now", Today.vault(TodayFacts(toVerify = Waiting(2), toApprove = Waiting(1, signed = false), online = true), now)!!.label)
        // The unreadable list is said once: by the card, so the line of failed checks leaves it out and names the rest.
        val two = TodayFacts(failed = listOf(Source.APPROVALS, Source.TASKS), online = true)
        assertEquals(null, Today.failedLine(TodayFacts(failed = listOf(Source.APPROVALS), online = true), said = setOf(Source.APPROVALS)))
        assertEquals("Could not check: tasks. What is shown may be incomplete.", Today.failedLine(two, said = setOf(Source.APPROVALS)))
        assertEquals("Could not check: approvals, tasks. What is shown may be incomplete.", Today.failedLine(two))
        // Another source that failed does not hide the count.
        assertEquals("3 waiting", Today.vault(TodayFacts(toApprove = Waiting(3), failed = listOf(Source.LEAVE), online = true), now)?.figure)
        // Never an amount, a rupee sign or "sign" on the card, whatever the state.
        for (card in listOf(waits, failed, offline)) assertTrue(listOf(card.line, card.figure).none { "₹" in it || "sign" in it.lowercase() })
    }

    @Test
    fun theServersInboxListBecomesCountsTheOldestWaitAndWhatIsUrgent() {
        fun item(reason: String, since: LocalDateTime? = null, deadline: LocalDateTime? = null) = WaitingItem("m", reason, null, "Doc", "private-name-1", since, deadline)
        val facts = Today.withInbox(
            TodayFacts(online = true),
            listOf(
                item("verify", deadline = now.minusDays(1)), item("verify", deadline = now.plusDays(2)), item("approval", since = now.minusHours(5)),
                item("hr_confirm", since = now.minusHours(1), deadline = now.withHour(23).withMinute(0)), item("returned"),
            ),
            now,
        )
        assertEquals(Waiting(2, sites = 0, deadline = now.minusDays(1), urgent = 1, signed = false), facts.toVerify)
        // R9 (b125): a row returned before 1 December, of any kind, is not counted; the HR row has no "can confirm": not
        // everything here waits for a fingerprint.
        assertEquals(Waiting(2, sites = 0, oldestSince = now.minusHours(5), deadline = now.withHour(23).withMinute(0), urgent = 1, signed = false), facts.toApprove)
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
        assertEquals("Waiting for fingerprint", Today.vault(Today.withInbox(TodayFacts(online = true), listOf(entry("approval"), entry("verify")), now), now)!!.label)
        val card = Today.vault(facts, now)!!
        assertEquals("4 waiting", card.figure)
        assertEquals(2, card.urgent)
        // Nothing of an item but its reason, its wait and its deadline reaches the card.
        assertTrue(card.line, "private-name-1" !in card.line && "Doc" !in card.line)
        // An empty list is "nothing", a list that could not be read is named and never zero.
        assertEquals(null, Today.vault(Today.withInbox(TodayFacts(online = true), emptyList(), now), now))
        val unread = Today.withInbox(TodayFacts(online = true), null, now)
        assertEquals(listOf(Source.APPROVALS), unread.failed)
        assertEquals("Could not be read", Today.vault(unread, now)?.figure)
        assertEquals(null, Today.emptyLine(unread))
    }

    /**
     * Seen on the Samsung, 17 Dec (b125): the card said "2 rejected", "3 need you" and "3 rejected to correct" while
     * the Inbox badge said 1, all for entries the supervisor cannot act on. The green card counts only what the person
     * can act on now, and with the same rows as the bar's Inbox number.
     */
    @Test
    fun anOldReturnedEntryIsNotCounted() {
        fun item(reason: String, name: String = "E1") = WaitingItem("m", reason, About.ATTENDANCE, Approvals.ATTENDANCE, name, now.minusDays(18), null)
        val back = listOf(item(Approvals.RETURNED))
        assertFalse(Approvals.counted(back.single()))
        val facts = Today.withInbox(TodayFacts(online = true), back, now)
        assertEquals(null to null, facts.toApprove to facts.toVerify)
        // Inbox still lists it (as information), the bar counts none, and there is no card.
        assertEquals(0, back.count(Approvals::counted))
        assertNull(Today.vault(facts, now))
        // Without a connection, as last read: still nothing.
        assertNull(Today.vault(facts.copy(online = false), now))
        // Beside a real decision: only the decision.
        val two = Today.withInbox(TodayFacts(online = true), back + item("approval", "E9"), now)
        assertEquals(Vault("Waiting for fingerprint", "1 waiting", "1 to decide, the oldest 18 days", 0, VaultAction("Open Inbox", Lead.INBOX)), Today.vault(two, now))
    }

    /** P159 (1 Dec): a rejected team entry is final; the project manager reviews it, the supervisor corrects nothing. */
    @Test
    fun aRejectedTeamEntryIsNotCounted() {
        val day = java.time.LocalDate.of(2026, 11, 28)
        fun record(name: String, state: String) = SentRecord(name, "W$name", "fake-staff$name", "S1", null, day, state)
        val team = TeamFacts("ME", emptyList(), emptyMap(), listOf(record("1", "Rejected"), record("2", "Rejected"), record("3", "Rejected"), record("4", "Returned"), record("5", "Submitted")), online = true)
        val facts = Today.withInbox(Today.fromServer(null, team), listOf(WaitingItem("m", Approvals.RETURNED, About.ATTENDANCE, Approvals.ATTENDANCE, "4", now.minusDays(18), null)), now)
        for (open in listOf(Lead.entries.toSet(), setOf(Lead.INBOX), setOf(Lead.TEAM_RECORDS))) assertNull("$open", Today.vault(facts, now, open))
        // An unreadable Inbox list is said as such, never with the rejected as a count.
        assertEquals(Vault("Approvals", "Could not be read", "", 0), Today.vault(facts.copy(failed = listOf(Source.APPROVALS)), now))
        assertNull(Today.vault(facts.copy(failed = listOf(Source.APPROVALS)), now, setOf(Lead.TEAM_RECORDS)))
    }

    /** One number per thing: the bar's Inbox number, the figure, the line's counts and the chips never disagree. */
    @Test
    fun allFourPlacesShowTheSameCount() {
        fun item(reason: String, name: String) = WaitingItem("m", reason, About.ATTENDANCE, Approvals.ATTENDANCE, name, now.minusHours(3), null)
        val lists = listOf(
            listOf(item("approval", "A"), item("approval", "B"), item("verify", "C"), item(Approvals.RETURNED, "D")),
            listOf(item("verify", "C"), item(Approvals.RETURNED, "D"), item(Approvals.RETURNED, "E")),
            listOf(item("approval", "A")),
            listOf(item(Approvals.RETURNED, "D")),
            emptyList(),
        )
        val records = TodayFacts(returned = 3, online = true)
        for (items in lists) for (online in listOf(true, false)) {
            val badge = items.count(Approvals::counted)
            val card = Today.vault(Today.withInbox(records.copy(online = online), items, now), now)
            if (badge == 0) {
                assertNull("$items", card)
                continue
            }
            card!!
            assertEquals("$items", "$badge waiting", card.figure)
            // Online the line names every kind; as last read only the first, beside "no connection".
            if (online) assertEquals("$items", badge, Regex("(\\d+) to (decide|verify)").findAll(card.line).sumOf { it.groupValues[1].toInt() })
            assertEquals(emptyList<VaultAction>(), card.chips)
            assertEquals(VaultAction("Open Inbox", Lead.INBOX), card.action)
            assertTrue(card.line, "rejected" !in card.line && "need" !in card.figure)
        }
    }

    /** Nothing to act on (only information: old returned rows, rejected entries, nothing at all): no card. */
    @Test
    fun nothingToActOnGivesNoCard() {
        val old = WaitingItem("m", Approvals.RETURNED, About.ATTENDANCE, Approvals.ATTENDANCE, "E1", now.minusDays(18), null)
        for (facts in listOf(TodayFacts(online = true), TodayFacts(returned = 3, online = true), Today.withInbox(TodayFacts(returned = 3, online = true), listOf(old), now), Today.withInbox(TodayFacts(online = true), emptyList(), now))) {
            assertNull("$facts", Today.vault(facts, now))
            assertNull(Today.vault(facts.copy(online = false), now))
        }
    }

    @Test
    fun theTasksCardCountsByKindAsTheBarDoes() {
        val none = TaskLists(emptyList(), emptyList(), emptyList(), null)
        assertEquals(TasksDay(0, 0, 0), Today.withTasks(TodayFacts(online = true), none, now, listOf("overdue", "today", "to_confirm")).tasks)
        // A part the setting leaves out of the bar's number is not counted here either (B51).
        assertEquals(TasksDay(overdue = 0), Today.withTasks(TodayFacts(online = true), none, now, listOf("overdue")).tasks)
        val unread = Today.withTasks(TodayFacts(online = true), null, now, listOf("overdue"))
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
        val counted = Today.withTasks(TodayFacts(online = true), lists, now, all).tasks!!
        assertEquals(TasksDay(overdue = 2, dueToday = 1, toConfirm = 3), counted)
        assertEquals(Tasks.count(lists, today, all), counted.count)
        for (parts in listOf(listOf("overdue"), listOf("today", "to_confirm"), emptyList())) {
            assertEquals("$parts", Tasks.count(lists, today, parts), Today.withTasks(TodayFacts(online = true), lists, now, parts).tasks!!.count)
        }
        assertEquals(listOf("2 late", "1 today", "3"), Today.taskRows(counted).map { it.word })
    }

    /** The owner, 5 Dec: the green card by what the person must act on, never by a role's name. */
    @Test
    fun theGreenCardHoldsWhatThePersonMustActOnMostPressingFirst() {
        val inbox = VaultAction("Open Inbox", Lead.INBOX)
        // Decisions alone (approvers, managers, HR): "waiting", the fingerprint label, one pill.
        assertEquals(Vault("Waiting for fingerprint", "8 waiting", "8 to decide, the oldest 2 h", 0, inbox), Today.vault(TodayFacts(toApprove = Waiting(8, oldestSince = now.minusHours(2)), online = true), now))
        // Verifying alone, due today: urgent, with its time.
        assertEquals(
            Vault("Waiting for fingerprint", "12 waiting", "12 to verify, due 23:30", 12, inbox),
            Today.vault(TodayFacts(toVerify = Waiting(12, sites = 2, deadline = now.withHour(23).withMinute(30), urgent = 12), online = true), now),
        )
        // Rejected team entries alone: nothing to act on (P159), no card.
        assertEquals(null, Today.vault(TodayFacts(returned = 3, online = true), now))
        // Mixed: to decide, then to verify; the total; the rejected are not counted; one pill to Inbox, no chip.
        val mixed = Today.vault(TodayFacts(toVerify = Waiting(2, sites = 0), toApprove = Waiting(5), returned = 1, online = true), now)!!
        assertEquals(Vault("Waiting for fingerprint", "7 waiting", "5 to decide · 2 to verify", 0, inbox), mixed)
        // A kind due today or already goes first, whatever it is.
        val soon = Today.vault(TodayFacts(toVerify = Waiting(2, sites = 0, deadline = now.minusDays(1), urgent = 2), toApprove = Waiting(5), returned = 1, online = true), now)!!
        assertEquals("2 to verify, was due yesterday, 09:15 · 5 to decide", soon.line)
        assertEquals(inbox to emptyList<VaultAction>(), soon.action to soon.chips)
        assertEquals(2, soon.urgent)
        // A deadline not today: said with its day; the oldest wait only without a deadline.
        assertEquals("5 to decide, due ${Format.inSentence(now.plusDays(2), now)}", Today.vault(TodayFacts(toApprove = Waiting(5, oldestSince = now.minusHours(2), deadline = now.plusDays(2)), online = true), now)!!.line)
        // Without Inbox no decisions, and no card.
        assertEquals(Vault("Waiting for fingerprint", "5 waiting", "5 to decide", 0, inbox), Today.vault(TodayFacts(toApprove = Waiting(5), returned = 1, online = true), now, setOf(Lead.INBOX)))
        assertEquals(null, Today.vault(TodayFacts(toApprove = Waiting(5), returned = 1, online = true), now, setOf(Lead.TEAM_RECORDS)))
        assertEquals(null, Today.vault(TodayFacts(toApprove = Waiting(5), returned = 1, online = true), now, emptySet()))
        // Nothing to act on: no card.
        assertEquals(null, Today.vault(TodayFacts(online = true), now))
        // The Inbox list unreadable: the card says so and claims nothing, rejected or not.
        val partly = Today.vault(TodayFacts(returned = 2, failed = listOf(Source.APPROVALS), online = true), now)!!
        assertEquals(Vault("Approvals", "Could not be read", "", 0), partly)
        assertEquals("Could not check: approvals. What is shown may be incomplete.", Today.failedLine(TodayFacts(returned = 2, failed = listOf(Source.APPROVALS), online = true)))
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

    // b128: Faces to check on the green card, counts only, and only what this person can act on.
    private fun reg(employee: String, mayDecide: Boolean) = WaitingRegistration(employee, "Worker $employee", "S1", "u-sup", "v1", mayDecide)
    private fun cap(name: String, by: String, state: String = FaceQueue.WAITING) =
        QueuedCapture(name, state, "S1", null, null, by, null, null, false, null, true, null, null, false, null)

    @Test
    fun facesCountOnlyWhatThePersonCanActOn() {
        val work = FaceWork.of(listOf(reg("E1", true), reg("E2", false), reg("E3", true)), listOf(cap("C1", "u-sup"), cap("C2", "me"), cap("C3", "u-sup", state = "Approved")), "me")
        assertEquals(FaceWork(2, 1), work)
        assertEquals(3, work.total)
        // Nobody known as "me": no team photo is theirs to decide.
        assertEquals(FaceWork(0, 0), FaceWork.of(emptyList(), listOf(cap("C1", "u-sup")), null))
    }

    @Test
    fun facesAloneMakeTheGreenCardAndItsPillOpensFacesToCheck() {
        val vault = Today.vault(Today.withFaces(TodayFacts(online = true), FaceWork(1, 2)), now)!!
        assertEquals("3 waiting", vault.figure)
        assertEquals("1 face to confirm · 2 team photos to check", vault.line)
        assertEquals(VaultAction(Today.FACES_ACTION, Lead.FACE_CHECKS), vault.action)
        assertTrue(vault.chips.isEmpty())
        // Zero faces: no card; Faces to check not open here: not counted.
        assertNull(Today.vault(Today.withFaces(TodayFacts(online = true), FaceWork(0, 0)), now))
        assertNull(Today.vault(Today.withFaces(TodayFacts(online = true), FaceWork(1, 2)), now, open = setOf(Lead.INBOX)))
    }

    @Test
    fun facesBesideInboxAddToTheFigureWithAChipToFacesToCheck() {
        val facts = Today.withFaces(TodayFacts(toApprove = Waiting(2), online = true), FaceWork(1, 0))
        val vault = Today.vault(facts, now)!!
        assertEquals("3 waiting", vault.figure)
        assertEquals("2 to decide · 1 face to confirm", vault.line)
        assertEquals(Lead.INBOX, vault.action!!.lead)
        assertEquals(listOf(VaultAction(Today.FACES_ACTION, Lead.FACE_CHECKS)), vault.chips)
    }

    @Test
    fun aFaceRegistrationRowIsCountedOnceAndUnreadFacesAreNamed() {
        val face = WaitingItem("m1", "approval", About.FACE, Approvals.FACE, "FE-1", now.minusHours(1), null)
        val other = WaitingItem("m2", "approval", About.ATTENDANCE, Approvals.ATTENDANCE, "E-1", now.minusHours(1), null)
        // Faces to check read: its own count, the list's face row not again.
        assertEquals(1, Today.withInbox(TodayFacts(online = true), listOf(face, other), now, facesApart = true).toApprove!!.count)
        assertFalse(Today.inboxCounted(face, facesApart = true))
        // Not read: the list's row still counts, and "faces" is named as not checked.
        assertEquals(2, Today.withInbox(TodayFacts(online = true), listOf(face, other), now).toApprove!!.count)
        assertTrue(Today.inboxCounted(face, facesApart = false))
        val unread = Today.withFaces(TodayFacts(online = true), null)
        assertEquals(listOf(Source.FACES), unread.failed)
        assertEquals("Could not check: faces. What is shown may be incomplete.", Today.failedLine(unread))
    }

    @Test
    fun aFaceAlertLeadsToFacesToCheck() {
        assertEquals(Lead.FACE_CHECKS, Today.alertLead(About.of("face")))
        assertNull(Today.alertLead(About.ATTENDANCE))
        assertNull(Today.alertLead(null))
        assertEquals("New face waiting", About.FACE.words)
    }
}
