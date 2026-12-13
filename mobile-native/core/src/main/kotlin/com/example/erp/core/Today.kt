package com.example.erp.core

import java.time.LocalDateTime
import java.time.LocalTime

/**
 * Today, the home screen (plan of 27 November 2026, finalised by the owner the same day). It answers three
 * questions in this order: what must I do now, what is waiting on me, what should I know.
 *
 * The rules here work from what the server says exists for this person ([TodayFacts]); they never look at a job
 * title. A card is made only when it applies, and it carries counts, never a name, an amount or a message.
 */
enum class AttendanceState { NOT_IN, IN, OUT }

data class OwnAttendance(val state: AttendanceState, val at: LocalTime? = null, val outsideSite: Boolean = false)

/**
 * [SENT]: every entry is sent and not all are approved yet, wherever the server sent them (engineer or approver).
 * [SOME_REJECTED]: every entry is sent and at least one was rejected.
 */
enum class TeamState { NOT_SENT, WITH_ENGINEER, SENT, SOME_REJECTED, APPROVED }

data class TeamDay(val marked: Int, val total: Int, val state: TeamState)

/** Things of one kind that wait for this person's decision. [deadline] is a day and a time, so an old copy never says "today" wrongly. */
data class Waiting(
    val count: Int, val sites: Int = 1, val oldestSince: LocalDateTime? = null, val deadline: LocalDateTime? = null,
    /** How many of them are due today or were due already; zero when that is not known. */
    val urgent: Int = 0,
    /** Every one of them waits for this person's fingerprint on the phone (`Approvals.signedHere`). */
    val signed: Boolean = true,
)

/**
 * The person's tasks that need them today, as the bar counts them (B51): each part is null when the setting leaves
 * it out of the count. Counts only: a task's title is written by people and never reaches Cockpit.
 */
data class TasksDay(val overdue: Int? = null, val dueToday: Int? = null, val toConfirm: Int? = null) {
    val count: Int get() = (overdue ?: 0) + (dueToday ?: 0) + (toConfirm ?: 0)
}

/**
 * My own open request and what the server may be asked about. Both are fixed lists with the words written here:
 * nothing the server writes freely reaches Today, so a name or an amount cannot arrive inside a sentence.
 */
enum class RequestKind(val label: String) { LEAVE("Leave"), EXPENSE("Expense claim"), ADVANCE("Advance"), OTHER("Request") }

enum class RequestState(val sentence: String, val word: String, val tone: Tone) {
    WAITING("waiting for approval.", "Waiting", Tone.WAITING),
    APPROVED("approved.", "Approved", Tone.GOOD),
    RETURNED("rejected.", "Rejected", Tone.WRONG),
}

data class MyRequest(val kind: RequestKind, val state: RequestState)

enum class Source(val label: String) { ATTENDANCE("attendance"), APPROVALS("approvals"), PURCHASES("purchases"), PAYMENTS("payments"), LEAVE("leave"), FACES("faces"), CHAT("chat"), MAIL("mail"), TASKS("tasks") }

data class SitesDay(val notSent: Int = 0, val sent: Int = 0, val verified: Int = 0, val approved: Int = 0) {
    val total: Int get() = notSent + sent + verified + approved
}

/** What the server (and the phone's own queue) say about this person's day. Null or zero: it does not apply. */
data class TodayFacts(
    val attendance: OwnAttendance? = null,
    val team: TeamDay? = null,
    val returned: Int = 0,
    val waitingToSend: Int = 0,
    val toVerify: Waiting? = null,
    val toApprove: Waiting? = null,
    /** The document names of the Inbox items that came back to be corrected ([Approvals.RETURNED]): never "to decide"; the green card counts them as rejected. */
    val inboxReturned: Set<String> = emptySet(),
    /** The document names behind [returned] (the team's sent records), so an entry that is also an Inbox item is counted once. */
    val returnedIds: Set<String> = emptySet(),
    val sites: SitesDay? = null,
    val facesMissing: Int = 0,
    val myRequest: MyRequest? = null,
    /** Null: the person has no Tasks place, or the tasks could not be read ([failed] then names them). */
    val tasks: TasksDay? = null,
    val chatUnread: Int = 0,
    /** Null: this person has no mailbox. */
    val mailUnread: Int? = null,
    val holiday: Boolean = false,
    /** False until the project manager has given this person a site. */
    val setUp: Boolean = true,
    /** What could not be asked just now. */
    val failed: List<Source> = emptyList(),
    val online: Boolean = true,
    /** When the numbers were last fetched; shown when the phone is offline. */
    val asOf: LocalDateTime? = null,
    /** Minutes the phone's clock differs from the server's. */
    val clockOffMinutes: Int = 0,
    val offlineHoursLeft: Int? = null,
)

enum class CardKind { MY_ATTENDANCE, MY_TEAM, RETURNED, WAITING_TO_SEND, TO_VERIFY, TO_APPROVE, MY_SITES, FACES_MISSING, MY_REQUESTS, CHAT, MAIL }

/**
 * Where a card leads (walk F5: every card opens its place). Null on a card: its screen is not built yet, so the card
 * is not a button. [TEAM_RECORDS]: My team at "My sent records". [TASKS]: the Tasks place (an alert of work given or
 * overdue; a real build has no Tasks yet, so the web).
 */
enum class Lead { INBOX, CHAT, MAIL, MY_ATTENDANCE, MY_TEAM, TEAM_RECORDS, FACES, TASKS, PRESENCE, NUMBER, EXCEPTIONS, ZONES }

enum class Tone { GOOD, CARE, WRONG, PLAIN, WAITING }

/** One pill of the vault card: its words and where it leads. */
data class VaultAction(val label: String, val lead: Lead)

/**
 * The green card at the top of Cockpit (the owner, 5 Dec 2026): the few things this person must act on, as counts
 * only, never an amount, a name or a title (those are inside the place it leads to, after the fingerprint). [line] is
 * the one summary line, the most pressing kind first; [action] is the one white pill, to the first kind's place, and
 * [chips] the small chips to the other kinds' places. Without an [action] nothing is known to need the person: the
 * count could not be read, and the card's pill reads again ([open] false).
 */
data class Vault(val label: String, val figure: String, val line: String, val urgent: Int, val action: VaultAction? = null, val chips: List<VaultAction> = emptyList()) {
    val open: Boolean get() = action != null
}

/** One line of the tasks card: a kind of task and how many, never a task's own words. */
data class TaskRow(val title: String, val line: String, val tone: Tone, val word: String)

data class Card(val kind: CardKind, val title: String, val line: String, val tone: Tone, val word: String, val lead: Lead? = null, val deadline: LocalDateTime? = null)

object Today {

    private fun many(count: Int, one: String, more: String) = if (count == 1) "1 $one" else "$count $more"

    private fun due(deadline: LocalDateTime?, now: LocalDateTime): String = when {
        deadline == null -> ""
        now.isAfter(deadline) -> " Was due ${Format.inSentence(deadline, now)}."
        deadline.toLocalDate() == now.toLocalDate() -> " Due today, ${Format.time(deadline)}."
        else -> " Due ${Format.inSentence(deadline, now)}."
    }

    private fun verifyLine(it: Waiting, now: LocalDateTime) = many(it.count, "entry", "entries") + (if (it.sites > 0) " at " + many(it.sites, "site", "sites") else "") + "." + due(it.deadline, now)

    private fun decideLine(it: Waiting, now: LocalDateTime) = "${it.count} waiting" + it.oldestSince?.let { since -> ", the oldest for ${Format.waiting(since, now)}" }.orEmpty() + "." + due(it.deadline, now)

    /** Where the team's sheet is: the sentence, its tone and the pill's word. */
    private fun sent(state: TeamState): Triple<String, Tone, String> = when (state) {
        TeamState.NOT_SENT -> Triple("Not sent yet.", Tone.CARE, "Not sent")
        TeamState.WITH_ENGINEER -> Triple("Sent, with the engineer.", Tone.WAITING, "Sent")
        TeamState.SENT -> Triple("Sent for approval.", Tone.WAITING, "Sent")
        TeamState.SOME_REJECTED -> Triple("Sent. Some entries were rejected.", Tone.WRONG, "Rejected")
        TeamState.APPROVED -> Triple("Approved.", Tone.GOOD, "Approved")
    }

    /** The line of Cockpit's crew card, beside its figure ("24 / 28"): what the figure counts and where the sheet is, never the figure again. */
    fun crewLine(team: TeamDay): String = "Marked so far. " + sent(team.state).first

    /**
     * The letters on Cockpit's round account button: the first letters of the first two words of the person's name, in
     * capitals; one letter for one word. Null (a person glyph is drawn): no name is held, or only the sign-in address.
     */
    fun initials(name: String?): String? {
        val words = name?.takeIf { '@' !in it }?.split(Regex("\\s+"))?.filter { it.firstOrNull()?.isLetter() == true }.orEmpty()
        return words.take(2).joinToString("") { it.take(1).uppercase() }.ifEmpty { null }
    }

    /**
     * The cards for today, in order: anything with a deadline today first (the nearest first), then my own work,
     * then what waits for my decision, then what I should know. Nothing is listed that does not apply.
     */
    fun cards(facts: TodayFacts, now: LocalDateTime): List<Card> {
        val cards = mutableListOf<Card>()
        val own = facts.attendance
        if (own != null && !facts.holiday) {
            val time = own.at?.let(Format::time)
            val outside = if (own.outsideSite && own.state != AttendanceState.OUT) " You are outside the site." else ""
            cards += when (own.state) {
                AttendanceState.NOT_IN -> Card(CardKind.MY_ATTENDANCE, "My attendance", "Not checked in yet.$outside", Tone.CARE, "Not checked in", Lead.MY_ATTENDANCE)
                AttendanceState.IN -> Card(CardKind.MY_ATTENDANCE, "My attendance", "Checked in${time?.let { " at $it" }.orEmpty()}.$outside", Tone.GOOD, "Checked in", Lead.MY_ATTENDANCE)
                AttendanceState.OUT -> Card(CardKind.MY_ATTENDANCE, "My attendance", "Checked out${time?.let { " at $it" }.orEmpty()}.", Tone.PLAIN, "Done", Lead.MY_ATTENDANCE)
            }
        }
        // A team without people, or more marked than there are people, is not a day the app can describe: no card.
        facts.team?.takeIf { !facts.holiday && it.total > 0 && it.marked in 0..it.total }?.let { team ->
            val (state, tone, word) = sent(team.state)
            cards += Card(CardKind.MY_TEAM, "My team today", "Marked ${team.marked} of ${team.total}. $state", tone, word, Lead.MY_TEAM)
        }
        if (facts.returned > 0) {
            cards += Card(CardKind.RETURNED, "Rejected", many(facts.returned, "entry was", "entries were") + " rejected.", Tone.WRONG, "${facts.returned}", Lead.TEAM_RECORDS)
        }
        if (facts.waitingToSend > 0) {
            cards += Card(CardKind.WAITING_TO_SEND, "Waiting to send", many(facts.waitingToSend, "thing is", "things are") + " saved on this phone and not sent yet.", Tone.WAITING, "${facts.waitingToSend}")
        }
        facts.toVerify?.takeIf { it.count > 0 }?.let { cards += Card(CardKind.TO_VERIFY, "To verify", verifyLine(it, now), Tone.CARE, "${it.count}", Lead.INBOX, it.deadline) }
        facts.toApprove?.takeIf { it.count > 0 }?.let { cards += Card(CardKind.TO_APPROVE, "To approve", decideLine(it, now), Tone.CARE, "${it.count}", Lead.INBOX, it.deadline) }
        // Face queue and access requests get no card until their own lists exist: Inbox holds neither (walk F5).
        facts.sites?.takeIf { it.total > 0 && !facts.holiday }?.let { sites ->
            val parts = listOfNotNull(
                "${sites.approved} approved".takeIf { sites.approved > 0 },
                "${sites.verified} verified".takeIf { sites.verified > 0 },
                "${sites.sent} sent".takeIf { sites.sent > 0 },
                "${sites.notSent} not sent yet".takeIf { sites.notSent > 0 },
            )
            val done = sites.approved == sites.total
            cards += Card(CardKind.MY_SITES, "My sites today", many(sites.total, "site", "sites") + ": " + parts.joinToString(", ") + ".", if (done) Tone.GOOD else Tone.PLAIN, if (done) "All approved" else "In progress")
        }
        if (facts.facesMissing > 0) {
            cards += Card(CardKind.FACES_MISSING, "Faces missing", many(facts.facesMissing, "worker has", "workers have") + " no face enrolled.", Tone.PLAIN, "${facts.facesMissing}", Lead.FACES)
        }
        facts.myRequest?.let { cards += Card(CardKind.MY_REQUESTS, "My requests", "${it.kind.label}: ${it.state.sentence}", it.state.tone, it.state.word) }
        if (facts.chatUnread > 0) cards += Card(CardKind.CHAT, "Chat", "${facts.chatUnread} unread.", Tone.PLAIN, "${facts.chatUnread}", Lead.CHAT)
        if ((facts.mailUnread ?: 0) > 0) cards += Card(CardKind.MAIL, "Mail", "${facts.mailUnread} unread.", Tone.PLAIN, "${facts.mailUnread}", Lead.MAIL)
        // A deadline today (or one already missed) goes first, the nearest first; everything else, also a deadline
        // on a later day, keeps the order above.
        fun urgent(card: Card) = card.deadline != null && !card.deadline.toLocalDate().isAfter(now.toLocalDate())
        return cards.sortedWith(compareBy<Card> { !urgent(it) }.thenBy { if (urgent(it)) it.deadline else null })
    }

    /**
     * Cockpit while someone is signed in (walk R3): only the attendance cards, from what My attendance and My team
     * read from the server ([own], [team]), so Cockpit never says other numbers than the screens behind it. Nothing
     * made up is added; a part that could not be read is named as failed, never shown as zero.
     * - My attendance: today's entry at the first check-in site (`Attendance.ownNow`); a rejected or unknown one has
     *   no card (My attendance says it).
     * - My team today: the first site the person supervises or checks (never a PM's), with the counts My team shows.
     * - Rejected: the team's rejected entries of My sent records (the person's own are not in it, walk R9).
     */
    fun fromServer(own: OwnFacts?, team: TeamFacts?): TodayFacts {
        val site = own?.sites?.firstOrNull()
        val days = own?.days
        val now = if (site != null && days != null) Attendance.ownNow(site, days) else null
        val entry = now?.entry
        val attendance = when {
            now == null -> null
            entry == null -> OwnAttendance(AttendanceState.NOT_IN).takeIf { now.action == OwnAction.CHECK_IN }
            EntryState.of(entry.state) !in setOf(EntryState.SUBMITTED, EntryState.APPROVED) -> null
            entry.checkOutTime != null -> OwnAttendance(AttendanceState.OUT, entry.checkOutTime.toLocalTime())
            else -> OwnAttendance(AttendanceState.IN, entry.checkInTime?.toLocalTime())
        }
        val marks = team?.sites?.firstOrNull { it.supervisor || it.verifier }?.takeIf { team.marks }
        val sheet = marks?.let { team.teams[it.name] }
        val teamDay = sheet?.let { s ->
            val counts = Attendance.counts(s)
            val state = when {
                counts.sent < counts.total -> TeamState.NOT_SENT
                s.workers.any { EntryState.of(it.state) == EntryState.REJECTED || EntryState.of(it.state) == EntryState.RETURNED } -> TeamState.SOME_REJECTED
                s.workers.all { EntryState.of(it.state) == EntryState.APPROVED } -> TeamState.APPROVED
                else -> TeamState.SENT
            }
            TeamDay(counts.marked, counts.total, state)
        }
        val records = Attendance.sentRecords(team?.records, team?.employee)
        val failed = own == null || own.sites == null || own.days == null || team == null || team.records == null || (marks?.shiftNow != null && sheet == null)
        val back = records.orEmpty().filter { EntryState.of(it.state) == EntryState.REJECTED || EntryState.of(it.state) == EntryState.RETURNED }
        return TodayFacts(
            attendance = attendance, team = teamDay,
            returned = back.size, returnedIds = back.map { it.name }.toSet(),
            failed = if (failed) listOf(Source.ATTENDANCE) else emptyList(),
            online = own?.online != false && team?.online != false,
        )
    }

    /**
     * [facts] with what waits in the server's Inbox ([items]; null: the list could not be read, which is named as
     * failed and never shown as zero). To verify: the entries that wait for the person's check; attendance entries that came back to be
     * corrected ([Approvals.RETURNED]): counted apart, never as a decision; to decide: everything else the list holds. Counts, the oldest wait and the nearest deadline only.
     */
    fun withInbox(facts: TodayFacts, items: List<WaitingItem>?, now: LocalDateTime): TodayFacts {
        if (items == null) return facts.copy(failed = facts.failed + Source.APPROVALS)
        fun waiting(of: List<WaitingItem>) = of.takeIf { it.isNotEmpty() }?.let { list ->
            Waiting(
                list.size, sites = 0, oldestSince = list.mapNotNull { it.since }.minOrNull(), deadline = list.mapNotNull { it.deadline }.minOrNull(),
                urgent = list.count { it.deadline != null && !it.deadline.toLocalDate().isAfter(now.toLocalDate()) },
                signed = list.all(Approvals::signedHere),
            )
        }
        val (back, rest) = items.partition { it.reason == Approvals.RETURNED && it.doctype == Approvals.ATTENDANCE }
        val (verify, decide) = rest.partition { it.reason == "verify" }
        return facts.copy(toVerify = waiting(verify), toApprove = waiting(decide), inboxReturned = back.map { it.name }.toSet())
    }

    /** [facts] with the person's tasks ([lists]; null: they could not be read), counted as the bar counts them ([parts], B51). */
    fun withTasks(facts: TodayFacts, lists: TaskLists?, now: LocalDateTime, parts: List<String>): TodayFacts {
        if (lists == null) return facts.copy(failed = facts.failed + Source.TASKS)
        fun part(name: String) = if (name in parts) Tasks.count(lists, now.toLocalDate(), listOf(name)) else null
        return facts.copy(tasks = TasksDay(part("overdue"), part("today"), part("to_confirm")))
    }

    /**
     * The green card (the owner, 5 Dec: the design's C1 shape, nothing more), by what the server gives this person and
     * which places they have ([open]; a kind never appears for a place the person lacks), never by a role's name:
     * - to decide: what waits for their decision in Inbox (approvals, HR's confirmations, away-day incidents);
     * - to verify: the entries that wait for their check;
     * - rejected: the entries that came back: the Inbox items with that reason (corrected from Inbox) and the team
     *   entries of My sent records that are not among them, joined by document name, each counted once.
     * Most pressing first: a kind due today or already, then to decide, to verify, rejected. The figure is the total:
     * "N waiting" for decisions alone, "N need you" once something is to correct. The one line holds the first two
     * kinds, short, joined with " · " ("8 to decide, the oldest 2 h · 1 rejected to correct"; a third is in the figure
     * only). The label says "fingerprint" only when everything counted is decided with one on the phone
     * (`Approvals.signedHere`); correcting an entry is not, so with it, or with an item that needs none, "Needs you
     * now". The one pill leads to Inbox when anything is to decide or verify or came back through Inbox, else to the sent records ("Correct
     * rejected"); a second kind with a place of its own is a small chip ("1 rejected", to the sent records), beside
     * the urgent chip. Nothing to act on: no card (null).
     *
     * The count of Inbox is the list the bar's number is the size of, also without a connection (then "· no
     * connection, as last read"), so the card and the bar never differ. The list not read: without a connection
     * "Offline" and "Not known", with one "Approvals" and "Could not be read", each with the pill that reads again, and
     * nothing claimed; what is known (the rejected) is still shown, and the page's own line then names what could not
     * be read.
     */
    fun vault(facts: TodayFacts, now: LocalDateTime, open: Set<Lead> = Lead.entries.toSet()): Vault? {
        val inbox = Lead.INBOX in open
        val waiting = if (inbox) listOfNotNull(facts.toVerify, facts.toApprove).filter { it.count > 0 } else emptyList()
        val count = waiting.sumOf { it.count }
        // An entry that came back is counted once, by its document name: the Inbox items that came back (Inbox is
        // where such an entry can still be corrected), and the sent records' entries that are not among them. The
        // server does not promise that either list holds the other's entries, so the two are joined, never assumed equal.
        val inboxBack = if (inbox) facts.inboxReturned.size else 0
        val recordsOnly = when {
            Lead.TEAM_RECORDS !in open -> 0
            inbox && facts.returnedIds.isNotEmpty() -> (facts.returnedIds - facts.inboxReturned).size
            else -> facts.returned
        }
        val rejected = inboxBack + recordsOnly
        val rejectedLead = if (inboxBack > 0) Lead.INBOX else Lead.TEAM_RECORDS
        if (inbox && Source.APPROVALS in facts.failed && rejected == 0) {
            return if (!facts.online) Vault("Offline", "Not known", "No connection. The number shows when the phone is connected again.", 0)
            else Vault("Approvals", "Could not be read", "", 0)
        }
        if (count + rejected == 0) return null
        class Kind(val piece: String, val lead: Lead, val urgent: Boolean, val rank: Int)
        fun soon(w: Waiting) = w.deadline != null && !w.deadline.toLocalDate().isAfter(now.toLocalDate())
        // The short tail of a kind: its deadline, else how long the oldest has waited.
        fun tail(w: Waiting) = when {
            w.deadline == null -> w.oldestSince?.let { ", the oldest ${Format.waiting(it, now)}" }.orEmpty()
            now.isAfter(w.deadline) -> ", was due ${Format.inSentence(w.deadline, now)}"
            w.deadline.toLocalDate() == now.toLocalDate() -> ", due ${Format.time(w.deadline)}"
            else -> ", due ${Format.inSentence(w.deadline, now)}"
        }
        val kinds = listOfNotNull(
            facts.toApprove?.takeIf { inbox && it.count > 0 }?.let { Kind("${it.count} to decide" + tail(it), Lead.INBOX, soon(it), 0) },
            facts.toVerify?.takeIf { inbox && it.count > 0 }?.let { Kind("${it.count} to verify" + tail(it), Lead.INBOX, soon(it), 1) },
            rejected.takeIf { it > 0 }?.let { Kind("$it rejected to correct", rejectedLead, false, 2) },
        ).sortedWith(compareBy<Kind> { !it.urgent }.thenBy { it.rank })
        val total = count + rejected
        val figure = if (rejected == 0) "$total waiting" else if (total == 1) "1 needs you" else "$total need you"
        val label = if (rejected == 0 && waiting.all { it.signed }) "Waiting for fingerprint" else "Needs you now"
        // The line's two kinds: the first, then what came back through Inbox (it has no chip to say it) ahead of any
        // other. Held without a connection: those, and that it is as last read.
        val ahead = listOfNotNull(kinds.first(), kinds.firstOrNull { it.rank == 2 && inboxBack > 0 }).distinct()
        val pieces = if (!facts.online && count + inboxBack > 0) ahead.map { it.piece } + "no connection, as last read" else (ahead + kinds).distinct().take(2).map { it.piece }
        fun pill(lead: Lead) = VaultAction(if (lead == Lead.INBOX) "Open Inbox" else "Correct rejected", lead)
        // The pill leads to Inbox for anything that is there; the sent records get the pill only when all that waits is theirs alone, else a chip with their own count.
        val first = if (count + inboxBack > 0) Lead.INBOX else Lead.TEAM_RECORDS
        val chips = if (count + inboxBack > 0 && recordsOnly > 0) listOf(VaultAction("$recordsOnly rejected", Lead.TEAM_RECORDS)) else emptyList()
        return Vault(label, figure, pieces.joinToString(" · "), waiting.sumOf { it.urgent }, pill(first), chips)
    }

    /** The lines of the tasks card, the most pressing first; none when no task needs the person today. */
    fun taskRows(day: TasksDay): List<TaskRow> = listOfNotNull(
        day.overdue?.takeIf { it > 0 }?.let { TaskRow("Overdue", many(it, "task is", "tasks are") + " past the due date.", Tone.WRONG, "$it late") },
        day.dueToday?.takeIf { it > 0 }?.let { TaskRow("Due today", many(it, "task", "tasks") + " to finish today.", Tone.CARE, "$it today") },
        day.toConfirm?.takeIf { it > 0 }?.let { TaskRow("To confirm", many(it, "task waits", "tasks wait") + " for your confirmation.", Tone.WAITING, "$it") },
    )

    /** The one status line under the date. */
    fun status(facts: TodayFacts, now: LocalDateTime): Pair<Tone, String> = when {
        !facts.online -> {
            val waiting = if (facts.waitingToSend > 0) ": " + many(facts.waitingToSend, "thing waits", "things wait") + " to be sent" else ""
            val age = facts.asOf?.let { ". The numbers are as of ${Format.inSentence(it, now)}" }.orEmpty()
            Tone.PLAIN to "No connection$waiting$age."
        }
        kotlin.math.abs(facts.clockOffMinutes) >= 5 ->
            Tone.CARE to "Your phone's clock is ${kotlin.math.abs(facts.clockOffMinutes)} minutes ${if (facts.clockOffMinutes > 0) "ahead" else "behind"}. Attendance uses the company system's time."
        // Never "Up to date" above "Could not check" (walk F14).
        facts.failed.isNotEmpty() -> Tone.CARE to "Some numbers could not be checked."
        else -> Tone.GOOD to "Up to date."
    }

    /**
     * Things that cost access if ignored. (No "not opened for N days" here: an app on screen was just opened; S34
     * signs in again at the opening after `key_unused_days`, second review of b5014ac8.)
     */
    fun warnings(facts: TodayFacts): List<String> = listOfNotNull(
        facts.offlineHoursLeft?.takeIf { !facts.online && it > 0 }?.let { "Without a connection the app opens for ${many(it, "more hour", "more hours")}." },
        "Without a connection the app will not open again. Connect before you close it.".takeIf { !facts.online && facts.offlineHoursLeft != null && facts.offlineHoursLeft <= 0 },
    )

    /**
     * What is said when there is no card. "Nothing is waiting" is said only when everything could be checked just
     * now: a source that failed is named instead ([TodayFacts.failed]), and without a connection nothing is
     * claimed at all (the status line says "No connection"). Never an all-clear the app cannot stand behind.
     */
    fun emptyLine(facts: TodayFacts): String? = when {
        !facts.setUp -> "You are set up. Your site and your team appear here when the project manager adds you."
        facts.failed.isNotEmpty() -> null
        !facts.online -> null
        facts.holiday -> "Today is a holiday for your site. Nothing is waiting for you."
        else -> "Nothing is waiting for you today."
    }

    /** What could not be checked, by name; [said]: sources a card of the page already names (the vault card: approvals). */
    fun failedLine(facts: TodayFacts, said: Set<Source> = emptySet()): String? = (facts.failed - said).takeIf { it.isNotEmpty() }?.let { failed -> "Could not check: ${failed.joinToString(", ") { it.label }}. What is shown may be incomplete." }
}
