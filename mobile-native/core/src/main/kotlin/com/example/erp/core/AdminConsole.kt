package com.example.erp.core

import java.time.LocalDateTime

/*
 * The admin's start page (the designer's AD-Home, 22 December 2026; MD, 13 December 2026: everything in the app): what
 * waits for the admin, and every admin job in eight groups. Only the calls the server has today are used: a queue is
 * counted from its own list, and a job the app does not have yet says so and leads nowhere (never to the web). These
 * rules only order and word what was read; the server decides on every call.
 *
 * Path table (one test per row in AdminConsoleTest, named by its number):
 *
 * | #   | Part                  | Valid row                                                   | Invalid row / edge                                     |
 * |-----|-----------------------|-------------------------------------------------------------|--------------------------------------------------------|
 * | AC1 | the groups            | eight, each job in exactly one                              | -                                                      |
 * | AC2 | a queue that waits    | its count and how long the oldest has waited, oldest first  | no time read: the count alone, after those with one;   |
 * |     |                       |                                                             | a list the server cut: "150 or more" of what it gave   |
 * | AC3 | a queue not readable  | "Could not be read", after those that wait                  | never a 0, and never "Nothing in these lists waits..." |
 * | AC4 | nothing waiting       | "None waiting for you" in each row, last                    | "Nothing in these lists waits for you." once each read |
 * | AC5 | a group's own count   | the sum of its queues ("3 waiting")                         | one not read (yet): no count; one cut: "or more"       |
 * | AC6 | the search            | every word in the job's title, line or group                | an empty search: no jobs (the groups are shown)        |
 */

/** One admin job. [ready] false: not in the app yet, so it leads nowhere. Where a ready one leads is the app's `tool`. */
enum class AdminJob(val title: String, val text: String, val ready: Boolean = true) {
    PEOPLE("People and roles", "Give or take a role, switch an account off or on, block a person."),
    ACCESS("Access requests", "New people and new phones waiting for a check or an approval."),
    TEAMS("Teams", "A worker's first team, or a change of team."),
    ROLE_ACCESS("What each role sees", "The parts of the app and the Cockpit cards of each role.", ready = false),
    SITES("Site setup", "A site's project, shifts, people and machines."),
    ZONES("Site zones", "Where a check-in counts as at the site."),
    OFFICE_COMPUTERS("Office computers", "The shared computers of a site and who used them.", ready = false),
    APPROVAL_RULES("Approval rules", "Who approves what."),
    EXCEPTIONS("Attendance problems", "Rejected days, and days marked by hand or without a location."),
    PRESENCE("Away-day incidents", "People away who used the app that day."),
    DELEGATION("Handing over approvals", "Someone else approves while you are on leave."),
    FACE_PHONES("Phones", "Phones that hold workers' faces: remove or lift."),
    SESSIONS("Sign out other devices", "Your other sign-ins, and a tablet to allow again."),
    RECEIVERS("Number-check receivers", "Phones set up for number checks. In this version you can only switch them off."),
    NETWORK("Company network devices", "Computers and sticks that may join the company network.", ready = false),
    FACES("Faces of the team", "Register the faces of the workers, with their consent."),
    FACE_CHECKS("Faces to check", "New faces and team photos to confirm."),
    FACE_SETTINGS("Face check settings", "How strict the face check is, and its limits."),
    SETTINGS("All settings", "Search a setting, see its value, change it."),
    COMPUTER_CHANGE(ComputerChanges.TITLE, "Scan the computer's code, then your fingerprint."),
    ADMIN_ALERTS("Problems for the admin", "What the company system reports to the admin.", ready = false),
    ALERTS("Alerts", "Whether alerts reach this phone, and a test."),
    TRACE("Data trace", "Where the data of each action went."),
    PERSON_PHONE("A person's phone", "Why someone's phone does not work.", ready = false),
    SCREEN_HELP("Screen help", "See a person's app screen to help them.", ready = false),
    HISTORY("Change history", "Who changed what, when and why.", ready = false),
}

/** The eight groups of the start page, in the design's order. */
enum class AdminGroup(val title: String, val text: String, val jobs: List<AdminJob>) {
    PEOPLE("People and roles", "Roles, accounts, access requests, teams", listOf(AdminJob.PEOPLE, AdminJob.ACCESS, AdminJob.TEAMS, AdminJob.ROLE_ACCESS)),
    SITES("Sites and zones", "Sites, shifts, zones, office computers", listOf(AdminJob.SITES, AdminJob.ZONES, AdminJob.OFFICE_COMPUTERS)),
    APPROVALS("Approvals", "Who approves what, attendance problems", listOf(AdminJob.APPROVAL_RULES, AdminJob.EXCEPTIONS, AdminJob.PRESENCE, AdminJob.DELEGATION)),
    PHONES("Phones and sign-ins", "Face phones, other devices, receivers", listOf(AdminJob.FACE_PHONES, AdminJob.SESSIONS, AdminJob.RECEIVERS, AdminJob.NETWORK)),
    FACES("Faces", "Registering, checking, face settings", listOf(AdminJob.FACES, AdminJob.FACE_CHECKS, AdminJob.FACE_SETTINGS)),
    SETTINGS("Settings", "Every setting of the app, by topic", listOf(AdminJob.SETTINGS, AdminJob.COMPUTER_CHANGE)),
    SUPPORT("Alerts and support", "Alerts, data trace, help for a phone", listOf(AdminJob.ADMIN_ALERTS, AdminJob.ALERTS, AdminJob.TRACE, AdminJob.PERSON_PHONE, AdminJob.SCREEN_HELP)),
    HISTORY("History", "Who changed what, when and why", listOf(AdminJob.HISTORY)),
}

/** What was read for one queue: since when each of its items waits; [cut]: the server gave only the first part of its list; [site]: where the oldest is. */
data class Queued(val since: List<LocalDateTime?>, val cut: Boolean = false, val site: String? = null)

/**
 * What may wait for the admin, each counted from the list the server already gives ([job] shows that same list). [most]:
 * the server cuts that list at this many (`signup.pending`, `attendance_exception.listing`, `admin_tools.LIST_CAP`);
 * null: it does not cut it (`notifications` `waiting`).
 *
 * ponytail: `signup.pending` cuts at 500 before it leaves out the requests this person may not decide, and adds up to 500
 * new phones that may still be undone, so its answer can be a cut one below 500 (no "or more") or a whole one above it.
 * Exact only once the server counts itself (`needs_you_counts`).
 */
enum class AdminQueue(val title: String, val job: AdminJob, val most: Int?, private val waits: Boolean = true) {
    ACCESS("New phones waiting", AdminJob.ACCESS, 500),
    ZONES("New site zones to approve", AdminJob.ZONES, null),
    EXCEPTIONS("Attendance problems to look into", AdminJob.EXCEPTIONS, 200),

    /** Nothing to hurry for: a removed phone stays removed until someone lifts it. */
    REMOVED("Phones with the face part removed", AdminJob.FACE_PHONES, 500, waits = false),
    ;

    /** The queue out of the server's whole answer [all]: [mine] are the ones that count. Cut or not is said by [all], never by what is left of it. */
    fun <T> of(all: List<T>, at: (T) -> LocalDateTime?, site: (T) -> String? = { null }, mine: (T) -> Boolean = { true }): Queued {
        val own = all.filter(mine)
        return Queued(own.map(at), most != null && all.size >= most, own.minWithOrNull(compareBy(nullsLast<LocalDateTime>()) { at(it) })?.let(site))
    }

    /** AC2: "3 waiting, the oldest for 19 h"; [oldest] null, or only just now: the count alone. */
    fun words(count: Int, oldest: LocalDateTime?, now: LocalDateTime, cut: Boolean = false): String {
        if (cut && count == 0) return AdminConsole.TOO_MANY
        val many = if (cut) "$count or more" else "$count"
        val age = oldest?.let { Format.waiting(it, now) }?.takeIf { it != "just now" }
        return "$many ${if (waits) "waiting" else "removed"}" + (age?.let { if (count == 1) " for $it" else ", the oldest for $it" } ?: "")
    }

    val none: String get() = if (waits) "None waiting for you" else "None removed"
}

enum class QueueState { WAITING, UNREADABLE, READING, NONE }

/** One line of "Needs you". */
data class QueueRow(val queue: AdminQueue, val state: QueueState, val words: String, val oldest: LocalDateTime? = null, val site: String? = null)

object AdminConsole {
    const val TITLE = "Admin"
    const val NEEDS_YOU = "Needs you"
    const val ALL_JOBS = "All admin jobs"
    const val NOTHING = "Nothing in these lists waits for you."

    /** A list so long that the server sent only a part of it, and that part has none of the kind counted. */
    const val TOO_MANY = "Too many to count here"
    const val NOT_READ = "Could not be read"
    const val NOT_YET = "Not in the app yet"
    const val PICK = "Pick an item on the left to check its details and decide."
    const val NO_JOB = "No admin job has this word. To find a setting, open Settings and search there."

    /** What "Needs you" does not count, said under it, so that [NOTHING] is never read as more than it is. */
    const val NOT_COUNTED = "Not counted here: faces to check, away-day incidents, other approvals in Inbox, problems for the admin, company network sticks, and settings that need a look."

    const val COMING = "Coming soon"
    const val DELEGATION = "Coming soon. Handing your approvals to someone while you are on leave is not ready yet."
    val DELEGATION_LATER = listOf(
        "You choose the person who approves for you.",
        "You choose the first and the last day.",
        "Each approval says who gave it, and for whom.",
    )

    /** AD19: fixed in the company system's code (`approval_rules.FIXED`), shown for reference only. */
    val FIXED_RULES = listOf(
        "Approving or rejecting attendance" to "Project manager only",
        "Confirming a face registration" to "Project manager only",
    )

    /**
     * AC2 to AC4: the lines of "Needs you" for the queues this admin has: [reads] holds what was read of each
     * queue; no entry: still being read. Waiting first, the oldest first; then what could not be
     * read; then what is being read; then the empty ones.
     */
    fun needsYou(queues: Collection<AdminQueue>, reads: Map<AdminQueue, Part<Queued>>, now: LocalDateTime): List<QueueRow> = queues.map { queue ->
        when (val read = reads[queue]) {
            null -> QueueRow(queue, QueueState.READING, "Reading")
            is Part.Missing -> QueueRow(queue, QueueState.UNREADABLE, NOT_READ)
            is Part.Shown -> {
                val (since, cut, site) = read.value
                val oldest = since.filterNotNull().minOrNull()
                if (since.isEmpty() && !cut) QueueRow(queue, QueueState.NONE, queue.none)
                else QueueRow(queue, QueueState.WAITING, queue.words(since.size, oldest, now, cut), oldest, site)
            }
        }
    }.sortedWith(compareBy<QueueRow> { it.state }.thenBy(nullsLast<LocalDateTime>()) { it.oldest })

    /** AC4: every queue was read and none has anything. */
    fun nothing(rows: List<QueueRow>): Boolean = rows.isNotEmpty() && rows.all { it.state == QueueState.NONE }

    /** AC5: how many wait in [group], in words; null when none do, or when one of its queues is not read. */
    fun waitingIn(group: AdminGroup, queues: Collection<AdminQueue>, reads: Map<AdminQueue, Part<Queued>>): String? {
        val own = queues.filter { it.job in group.jobs && it != AdminQueue.REMOVED }
        val read = own.map { (reads[it] as? Part.Shown)?.value ?: return null }
        val count = read.sumOf { it.since.size }
        return if (count == 0) null else if (read.any { it.cut }) "$count or more waiting" else SignupChecks.waitingWords(count)
    }

    /** AC6: the jobs whose title, line or group holds every word typed. */
    fun search(typed: String): List<AdminJob> {
        if (typed.isBlank()) return emptyList()
        return AdminGroup.entries.flatMap { group -> group.jobs.filter { hasWords(typed, it.title, it.text, group.title) } }
    }

    /** Whether every word [typed] is somewhere in [texts], whatever the capitals. */
    fun hasWords(typed: String, vararg texts: String?): Boolean {
        val all = texts.filterNotNull().joinToString(" ")
        return typed.trim().split(Regex("\\s+")).all { all.contains(it, ignoreCase = true) }
    }
}
