package com.example.erp.core

import java.text.Normalizer
import java.time.LocalDateTime

/*
 * "Heads and administrators" (owner and MD, 27 December 2026; the server's `custom_hr/installed.py`): the owner, and before the
 * handover the first administrator, sees who is HR Head, administrator or head of a department, chooses a person and takes one
 * off; a new owner confirms the list once. These are the highest rights there are: each step is signed, and the server decides
 * everything again at each call. The department and the sign-in name tell people apart; an account name is shown only where two
 * people of one name would look the same without it (agreed on the thread of the Windows client).
 *
 * Path table (one test per row in InstalledTest, named by its number):
 *
 * | #    | Part              | Valid row                                                  | Invalid row / edge                                  |
 * |------|-------------------|------------------------------------------------------------|-----------------------------------------------------|
 * | IN1  | the list          | `items` with `mark`                                        | no list: null; a damaged row: left out and said,    |
 * |      |                   |                                                            | and such a list can never be confirmed              |
 * |      | merged departments| the server's sentences, in place of [KNOW_THEM]            | a damaged one: said, and nothing can be confirmed   |
 * | IN2  | whom to choose    | `people`, `departments` of `installed_choices`             | a damaged one: left out and said; two people who    |
 * |      | who is who        | the department they work in, the sign-in name              | look the same, on the list too: the account as well |
 * | IN3  | a department      | its label                                                  | two of one label, or not in the list: record name   |
 * | IN4  | times             | with a "T" or a blank                                      | none: from before the list; damaged: IN1            |
 * | IN5  | the marks of a row| each in its own words                                      | "take one off" never while it is allowed            |
 * | IN6  | the question      | person, role and department; the HR Head's what they see;  |                                                     |
 * |      |                   | "Until the handover only." for the caller as HR Head, and  | nobody else; what tells two apart stands before the |
 * |      |                   | for a head where the server says so                        | explanation: some phones show the first lines only  |
 * | IN7  | what is sent      | `department` only for a head; the `mark` of the list shown |                                                     |
 * | IN8  | a refusal         | the server's agreed sentence for the codes of [SAID]       | any other: one general sentence, never the code     |
 * |      | too late          |                                                            | never "nothing was changed" (as in Mailboxes); the  |
 * |      |                   |                                                            | phone's clock ahead: the server's sentence          |
 * | IN9  | the second look   | the same words, person, department, row or mark            | anything else: nothing is signed; done already,     |
 * |      |                   |                                                            | gone or too old: in the agreed words                |
 * | IN10 | never kept        | the three steps are signed and only sent while their page  | the two readings are not signed; none is kept       |
 * |      |                   | is open (SignedDecision.NOT_RESENT)                        |                                                     |
 */

enum class InstalledRole(val server: String, val words: String) {
    HR_HEAD("hr_head", "HR Head"), ADMINISTRATOR("administrator", "Administrator"), HEAD("department_head", "Head of a department")
}

/** One role of one person. [department]: its record name, for a head only; [by], [at]: null when not known; [both]: the same person holds the other role too. */
data class InstalledRow(
    val role: InstalledRole, val user: String, val name: String, val department: String?, val by: String?, val at: LocalDateTime?,
    val enabled: Boolean, val owner: Boolean, val unknown: Boolean, val both: Boolean, val untilHandover: Boolean, val sameName: Boolean, val wasHrHead: Boolean,
)

/** What ended by itself at the handover. */
data class InstalledEnd(val name: String, val department: String)

/** [department]: the record name of where they work; [headUntilHandover]: chosen as a head now, it ends at the handover (an older server does not say it). */
data class InstalledPerson(val user: String, val name: String, val department: String?, val signIn: String?, val headUntilHandover: Boolean = false)

data class InstalledDepartment(val name: String, val label: String)

/** [mark]: of exactly these [rows]; [noTopLine]: read, not shown before its words are agreed; [self]: the caller's account while they may choose themselves as HR Head; [beforeHandover]: no owner has ever confirmed; [merged]: one sentence for each department that became part of another; [unread], [mergedUnread], [choicesUnread]: a part could not be read. */
data class InstalledLists(
    val rows: List<InstalledRow>, val mark: String?, val toConfirm: Boolean, val noHrHead: Boolean, val self: String?,
    val setupLine: String?, val noTopLine: String?, val ended: List<InstalledEnd>, val unread: Boolean,
    val people: List<InstalledPerson>, val departments: List<InstalledDepartment>, val choicesUnread: Boolean,
    val beforeHandover: Boolean, val merged: List<String>, val mergedUnread: Boolean,
) {
    /** An administrator and an HR Head have one name and are not known to be one person; the server compares these two roles only. */
    val alikeRoles: Boolean get() = rows.any { it.role != InstalledRole.HEAD && it.sameName && !it.both }

    /** IN1: a row left out would be a person the owner did not see; and confirming takes the merged departments off the server, so none may be unread. */
    val confirmable: Boolean get() = toConfirm && !unread && !mergedUnread && mark != null

    /** IN2: the accounts behind each name as it is read, of the people to choose from and of those on the list. */
    internal val accounts: Map<String, Set<String>> by lazy {
        (people.map { it.name to it.user } + rows.map { it.name to it.user }).groupBy({ Installed.sameName(it.first) }, { it.second.lowercase() }).mapValues { it.value.toSet() }
    }
}

object Installed {
    private const val API = "erpnext_drive_integrations.custom_hr.installed."
    const val LIST = API + "installed_list"
    const val CHOICES = API + "installed_choices"
    const val GIVE = API + "installed_give"
    const val TAKE = API + "installed_take"
    const val CONFIRM = API + "installed_confirm"

    /** Agreed (owner and MD, 27 December 2026), as every sentence below without a mark. */
    const val TITLE = "Heads and administrators"
    const val CHOOSE_ONE = "Choose a person"
    const val CHOOSE = "Choose"
    const val TAKE_OFF = "Take off"
    const val CANCEL = Mailboxes.CANCEL
    const val BACK = "Back"
    const val KNOW_THEM = "These people were chosen before you became the owner. Do you know them all?"
    const val CONFIRM_LIST = "Yes, confirm the list"
    const val LATER = "Later"
    const val NO_HR_HEAD = "There is no HR Head. Choose one."
    const val UNTIL_HANDOVER = "Until the handover only."
    const val TWO_ROLES = "One person cannot be administrator and HR Head. Choose another person. Nothing was changed."
    const val YOU_ARE_ADMINISTRATOR = "You are now the administrator, because the last one left."
    const val YOU_ARE_ONE = "You are now an administrator."
    const val DONE_ALREADY = "This is already done. Nothing was changed."
    const val NOT_FOUND = "This person was not found or cannot sign in. Nothing was changed."
    const val TOO_OLD = "This request is too old. Start again. Nothing was changed."

    const val ROW = "Who is HR Head, head of a department or administrator. Choose or take off." // the owner agreed, 8125820418; the MD's word is asked
    const val CONFIRMED = "The list is confirmed." // the owner agreed, 8125820418; the MD's word is asked
    const val OWNER = "Owner" // the owner agreed, 8126263374; the MD's word is asked
    const val UNKNOWN = "Was not chosen in the app. Choose this person again or take them off." // the owner agreed, 8125820418; the MD's word is asked
    const val OFF = "Cannot sign in at the moment." // the owner agreed, 8125820418; the MD's word is asked
    const val BOTH = "The same person is administrator and HR Head. Take one off." // the owner agreed, 8125820418; the MD's word is asked
    const val SAME_NAME = "Another person on this list has the same name." // the owner agreed, 8125820418; the MD's word is asked
    const val WAS_HR_HEAD = "Was the HR Head before. One person cannot be both." // the owner agreed, 8125820418; the MD's word is asked
    const val BEFORE = "Chosen before this list began." // the owner agreed, 8125820418; the MD's word is asked
    const val NOT_SIGNED_IN = "Has not signed in yet." // the owner agreed, 8125820418; the MD's word is asked
    const val SEARCH_PERSON = "Search a name or department" // the owner agreed, 8125820418; the MD's word is asked
    const val SEARCH_DEPARTMENT = "Search a department" // the owner agreed, 8125820418; the MD's word is asked
    const val NO_DEPARTMENT = "No department with this name." // the owner agreed, 8125820418; the MD's word is asked
    const val NOT_HANDED_OVER = "The handover has not happened yet. The owner has not confirmed." // the owner agreed, 8126416902; the MD's word is asked
    const val LIST_WAITS = "The list waits for you. Everybody can work." // the owner agreed, 8126416902; the MD's word is asked
    const val ROLES_ALIKE = "The administrator and the HR Head have the same name. Make sure these are two people." // the owner agreed, 8126416902; the MD's word is asked
    const val LIST_CHANGED = "The list has changed. Please look again. Nothing was changed." // the owner agreed, 8126416902; the MD's word is asked

    /** As on the page "Mailboxes", marked there. */
    const val READING = Mailboxes.READING
    const val UNREAD_ROW = Mailboxes.UNREAD_ROW
    const val NO_PERSON = Mailboxes.NO_PERSON
    const val CHANGED = Mailboxes.CHANGED
    const val TOO_LATE = Mailboxes.TOO_LATE
    const val NOT_DONE = Mailboxes.NOT_DONE
    const val NO_ANSWER_YET = Mailboxes.NO_ANSWER_YET

    private const val UNREADABLE = "The answer could not be read. Read the list again."

    /** Whole on a page: a name is never cut. */
    private fun safe(text: String) = Mailboxes.address(text)

    // ---------- the list ----------

    /** IN3: the label, where it names one department only; else the record name. */
    fun department(lists: InstalledLists, record: String): String {
        val label = lists.departments.firstOrNull { it.name == record }?.label ?: return safe(record)
        val read = sameName(label)
        return safe(if (read.isNotEmpty() && lists.departments.count { sameName(it.label) == read } == 1) label else record)
    }

    fun rowTitle(lists: InstalledLists, row: InstalledRow): String = safe(row.name) + row.department?.let { ", ${department(lists, it)}" }.orEmpty()

    /** Signs that take no place or show nothing: format signs (the joiners too), fillers, variation selectors. */
    private val UNSEEN = Regex("[\\p{Cf}\\u034F\\u115F\\u1160\\u17B4\\u17B5\\u180B-\\u180F\\u2800\\u3164\\uFFA0\\uFE00-\\uFE0F\\x{E0100}-\\x{E01EF}]")
    private val SPACES = Regex("\\s+")

    /**
     * IN2: [name] as an eye reads it, only to compare, never shown; empty: nothing of it can be seen.
     * ponytail: letters of other alphabets that look alike stay different; Unicode's table of look-alikes if that ever happens.
     */
    internal fun sameName(name: String): String = Normalizer.normalize(UNSEEN.replace(safe(name), ""), Normalizer.Form.NFKC).replace(SPACES, " ").trim().lowercase()

    /** What `installed_choices` says of an account; nothing of one that is switched off. */
    private fun known(lists: InstalledLists, user: String): List<String> = lists.people.firstOrNull { it.user.equals(user, ignoreCase = true) }?.let { person ->
        listOfNotNull(
            person.signIn?.let { "Sign-in name: ${safe(it)}" } ?: NOT_SIGNED_IN, // the owner agreed, 8125820418; the MD's word is asked
            person.department?.let { "Works in: ${department(lists, it)}" }, // the owner agreed, 8125820418; the MD's word is asked
        )
    }.orEmpty()

    /**
     * IN2: who this is, beside the name: the wrong one of two would get or lose the rights. The account too, where another
     * person of the same name is there and what is known of one says nothing against the other. What tells two apart comes first.
     */
    private fun who(lists: InstalledLists, user: String, name: String): List<String> {
        val own = known(lists, user)
        val words = own.map(::sameName)
        val alike = lists.accounts[sameName(name)].orEmpty().any { other ->
            other != user.lowercase() && known(lists, other).map(::sameName).let { it.containsAll(words) || words.containsAll(it) }
        }
        return if (alike) listOf("Account: ${safe(user)}") + own else own // the owner agreed, 8125820418; the MD's word is asked
    }

    fun rowText(lists: InstalledLists, row: InstalledRow): String = who(lists, row.user, row.name).joinToString("\n")

    fun chosen(row: InstalledRow): String = when {
        row.unknown -> UNKNOWN
        row.at == null -> BEFORE
        row.by == null -> "Chosen on ${Format.date(row.at.toLocalDate())}." // the owner agreed, 8125820418; the MD's word is asked
        else -> "Chosen by ${safe(row.by)} on ${Format.date(row.at.toLocalDate())}." // the owner agreed, 8125820418; the MD's word is asked
    }

    /** IN5: what the owner should look at, one sentence each. */
    fun marks(row: InstalledRow): List<String> = listOfNotNull(
        OFF.takeIf { !row.enabled }, UNTIL_HANDOVER.takeIf { row.untilHandover }, BOTH.takeIf { row.both && !row.untilHandover },
        SAME_NAME.takeIf { row.sameName && !row.both }, WAS_HR_HEAD.takeIf { row.wasHrHead },
    )

    fun endedLine(lists: InstalledLists, end: InstalledEnd): String =
        "${safe(end.name)} is no longer the head of ${department(lists, end.department)}. It ended at the handover." // the owner agreed, 8125820418; the MD's word is asked

    // ---------- choosing ----------

    fun personTitle(person: InstalledPerson): String = safe(person.name)

    /** IN2: shown wherever the person is chosen, the page before the fingerprint too. */
    fun personText(lists: InstalledLists, person: InstalledPerson): String = who(lists, person.user, person.name).joinToString("\n")

    fun findPerson(lists: InstalledLists, typed: String): List<InstalledPerson> = typed.trim().let { word ->
        lists.people.filter { person -> listOfNotNull(person.name, person.signIn, person.department?.let { department(lists, it) }).any { it.contains(word, ignoreCase = true) } }
    }

    fun findDepartment(lists: InstalledLists, typed: String): List<InstalledDepartment> = typed.trim().let { word ->
        lists.departments.filter { it.label.contains(word, ignoreCase = true) || it.name.contains(word, ignoreCase = true) }
    }

    fun whatShouldBe(person: InstalledPerson): String = "What should ${safe(person.name)} be?"

    fun whichDepartment(person: InstalledPerson): String = "Which department does ${safe(person.name)} head?"

    /** IN6. [record]: the department's record name, for a head. */
    fun question(lists: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?): String {
        val name = safe(person.name)
        return when (role) {
            InstalledRole.HEAD -> "$name will be the head of ${department(lists, record.orEmpty())}."
            InstalledRole.HR_HEAD -> "$name will be the HR Head."
            InstalledRole.ADMINISTRATOR -> "$name will be an administrator." // the owner agreed, 8125820418; the MD's word is asked
        }
    }

    /** IN6: what the role lets a person do; it stands after who the person is. */
    fun explained(role: InstalledRole): String? = when (role) {
        InstalledRole.HEAD -> null
        InstalledRole.HR_HEAD -> "This person sees everybody's pay and personal records."
        InstalledRole.ADMINISTRATOR -> "This person can change settings and accounts." // the owner agreed, 8125820418; the MD's word is asked
    }

    /**
     * IN6: what ends at the handover: what the first administrator chooses for themselves as HR Head, and as a head whom the server
     * names ([InstalledPerson.headUntilHandover], its rule `_ends`): the app cannot know a second account or who is named as the owner.
     */
    fun untilHandover(lists: InstalledLists, person: InstalledPerson, role: InstalledRole): String? = UNTIL_HANDOVER.takeIf {
        when (role) {
            InstalledRole.HR_HEAD -> person.user.equals(lists.self, ignoreCase = true)
            InstalledRole.HEAD -> person.headUntilHandover
            InstalledRole.ADMINISTRATOR -> false
        }
    }

    /** The fingerprint's question: all that the page says, in its order. Android 9 cuts it after a few lines and says nothing of it. */
    private fun asked(vararg lines: String?) = lines.filterNot { it.isNullOrEmpty() }.joinToString("\n").replace("\u200B", "")

    fun signs(lists: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?): String =
        asked(question(lists, person, role, record), personText(lists, person), explained(role), untilHandover(lists, person, role))

    fun takeQuestion(lists: InstalledLists, row: InstalledRow): String {
        val name = safe(row.name)
        return when (row.role) {
            InstalledRole.HEAD -> "Take $name off as head of ${department(lists, row.department.orEmpty())}?"
            InstalledRole.HR_HEAD -> "Take $name off as HR Head?" // the owner agreed, 8125820418; the MD's word is asked
            InstalledRole.ADMINISTRATOR -> "Take $name off as administrator?" // the owner agreed, 8125820418; the MD's word is asked
        }
    }

    fun takeSigns(lists: InstalledLists, row: InstalledRow): String = asked(takeQuestion(lists, row), rowText(lists, row))

    /** IN7: of a person to choose and of one to take off. */
    fun args(user: String, role: InstalledRole, record: String?): Map<String, String?> = buildMap {
        put("user", user)
        put("role", role.server)
        if (role == InstalledRole.HEAD) put("department", record)
    }

    fun confirmArgs(lists: InstalledLists): Map<String, String?> = mapOf("mark" to lists.mark)

    /** One request ID for one decision: another person, role, department or list is another one. */
    fun key(method: String, args: Map<String, String?>): String = Mailboxes.key(method, args)

    // ---------- IN9: read once more before the fingerprint; null: as it was ----------

    fun giveMoved(was: InstalledLists, now: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?): String? = when {
        !now.choicesUnread && now.people.none { it.user.equals(person.user, ignoreCase = true) } -> NOT_FOUND
        person !in now.people || role == InstalledRole.HEAD && now.departments.none { it.name == record } -> CHANGED
        else -> CHANGED.takeIf { signs(now, person, role, record) != signs(was, person, role, record) }
    }

    fun takeMoved(was: InstalledLists, now: InstalledLists, row: InstalledRow): String? = when {
        !now.unread && now.rows.none { it.user.equals(row.user, ignoreCase = true) && it.role == row.role && it.department == row.department } ->
            // A department that is not there under this name any more may have a new one, with the same head.
            if (row.department == null || now.departments.any { it.name == row.department }) DONE_ALREADY else CHANGED
        else -> CHANGED.takeIf { row !in now.rows || takeSigns(now, row) != takeSigns(was, row) }
    }

    /** The mark covers neither where somebody works, nor the sign-in name, nor the merged departments, so what the page says is compared too. */
    fun confirmMoved(was: InstalledLists, now: InstalledLists): String? = when {
        !now.toConfirm -> DONE_ALREADY
        else -> LIST_CHANGED.takeUnless {
            now.confirmable && now.mark == was.mark && now.rows == was.rows && now.merged == was.merged && now.mergedUnread == was.mergedUnread &&
                now.rows.all { takeSigns(now, it) == takeSigns(was, it) }
        }
    }

    // ---------- answers ----------

    private fun done(fields: Map<String, String?>, words: String) = if (fields["code"] == "done") true to words else false to UNREADABLE

    /** [me]: the caller's account; the owner may make themselves an administrator. */
    fun given(lists: InstalledLists, person: InstalledPerson, role: InstalledRole, record: String?, me: String?, fields: Map<String, String?>): Pair<Boolean, String> {
        val name = safe(person.name)
        return done(
            fields,
            when (role) {
                InstalledRole.HEAD -> "$name is now the head of ${department(lists, record.orEmpty())}."
                InstalledRole.HR_HEAD -> "$name is now the HR Head." // the owner agreed, 8125820418; the MD's word is asked
                InstalledRole.ADMINISTRATOR -> if (person.user.equals(me, ignoreCase = true)) YOU_ARE_ONE else "$name is now an administrator."
            },
        )
    }

    fun taken(lists: InstalledLists, row: InstalledRow, fields: Map<String, String?>): Pair<Boolean, String> {
        val name = safe(row.name)
        val words = when (row.role) {
            InstalledRole.HEAD -> "$name is no longer the head of ${department(lists, row.department.orEmpty())}." // the owner agreed, 8125820418; the MD's word is asked
            InstalledRole.HR_HEAD -> "$name is no longer the HR Head." // the owner agreed, 8125820418; the MD's word is asked
            InstalledRole.ADMINISTRATOR -> "$name is no longer an administrator."
        }
        return done(fields, words + ownerToo(fields))
    }

    private fun ownerToo(fields: Map<String, String?>) = if (fields["owner_is_administrator"] == "true") " $YOU_ARE_ADMINISTRATOR" else ""

    /** The same after a lost answer, when the server repeats the first one: the owner must not miss what they became. */
    fun takenBefore(fields: Map<String, String?>): String = SAVED_BEFORE + ownerToo(fields)

    fun confirmed(fields: Map<String, String?>): Pair<Boolean, String> = done(fields, CONFIRMED)

    /** IN8: the codes whose agreed sentence the server sends itself (its `owner_rules.py`). */
    internal val SAID: Set<String> = setOf(
        "owner_only", "not_allowed", "phone_only", "owner_phone_only", "phone_not_confirmed", "signature_needed", "two_roles", "already_admin", "not_admin", "already_paused",
        "not_found", "person_inactive", "role_profile", "administrator_protected", "admin_paused", "last_admin", "no_owner", "owner_phone_needed", "request_too_old", "server_only", "owner_record_unreadable",
    )

    /** The agreed sentence of a code of [SAID] when the server sent the code alone. */
    private val AGREED = mapOf(
        "two_roles" to TWO_ROLES, "already_admin" to DONE_ALREADY, "not_admin" to DONE_ALREADY, "already_paused" to DONE_ALREADY,
        "not_found" to NOT_FOUND, "person_inactive" to NOT_FOUND, "request_too_old" to TOO_OLD,
    )

    /** Refused only for its time: an earlier try of the same decision, whose answer was lost, may have been carried out. */
    private val LATE = SignedDecision.STALE_CODES + SignedDecision.EXPIRED_CODE

    /** The refusals of every approval that the app words as on its other pages. */
    private val AS_ELSEWHERE = setOf("no_check_in", "away_today", "key_suspended", "signin_service_error")

    /** Nothing is wrong with what was chosen: the page stays for another try. After every other refusal the list is read again. */
    fun stays(code: String?): Boolean = code == "signin_service_error"

    private fun sentence(said: String?) = said?.takeIf { ' ' in it.trim() }

    /** IN8: a refused step in words. [said]: the server's own sentence, taken for the codes of [SAID] only: any other may hold a name. */
    fun refusal(code: String?, said: String?): String = when (code) {
        in SAID -> sentence(said) ?: AGREED[code] ?: SignedDecision.sentence(code)
        ApprovedDays.CLOCK_AHEAD_CODE -> sentence(said)
        in LATE -> TOO_LATE
        in AS_ELSEWHERE -> AdminPhone.refusal(code)
        else -> SignedDecision.sentence(code) ?: Requests.sentence(code)
    } ?: NOT_DONE

    /** IN8: of the confirmation: there `request_too_old` means that the list is another one by now. */
    fun confirmRefusal(code: String?, said: String?): String = if (code == "request_too_old") sentence(said) ?: LIST_CHANGED else refusal(code, said)

    /** IN8: why the list is not shown; null: no refusal with words of its own. */
    fun listRefusal(code: String?, said: String?): String? = when (code) {
        "phone_only" -> "Open this on your key phone."
        "signin_service_error" -> Mailboxes.SIGN_IN_SERVICE
        in SAID -> sentence(said) ?: NOT_DONE
        else -> null
    }?.let(Mailboxes::onlyRead)

    // ---------- IN1, IN2: the answers ----------

    /** `installed_list`'s and `installed_choices`' answers; [items], [ended], [people], [departments] and [merged] as plain values. Null when they are no such answers. */
    fun read(fields: Map<String, String?>, items: Any?, ended: Any?, people: Any?, departments: Any?, merged: Any?): InstalledLists? {
        val all = items as? List<*> ?: return null
        val everybody = people as? List<*> ?: return null
        val places = departments as? List<*> ?: return null
        val over = ended as? List<*> // the server always sends one: without it somebody may be missing
        val rows = all.mapNotNull(::row)
        val ends = over.orEmpty().mapNotNull(::end)
        val persons = everybody.mapNotNull(::person)
        val known = places.mapNotNull(::place)
        fun line(said: String?) = said?.let(Inbox::clean)?.takeIf { it.isNotBlank() }
        val joined = merged as? List<*> // may be missing: then there are none
        val sentences = joined.orEmpty().mapNotNull { line(it as? String) }
        return InstalledLists(
            rows, fields["mark"]?.trim()?.takeIf { it.isNotEmpty() }, toConfirm = fields["to_confirm"] == "true", noHrHead = fields["no_hr_head"] == "true",
            self = fields["both_until_handover"]?.trim()?.takeIf { it.isNotEmpty() }, setupLine = line(fields["setup_line"]), noTopLine = line(fields["no_top_line"]), ended = ends,
            unread = over == null || rows.size + ends.size < all.size + over.size, people = persons, departments = known, choicesUnread = persons.size + known.size < everybody.size + places.size,
            beforeHandover = fields["handover_done"] == "false", merged = sentences, mergedUnread = merged != null && sentences.size != joined?.size,
        )
    }

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** The name; the account where nothing of the name could be seen. */
    private fun Map<*, *>.named(): String? = text("full_name")?.let { if (sameName(it).isEmpty()) text("user") else it }

    private fun row(item: Any?): InstalledRow? {
        val row = item as? Map<*, *> ?: return null
        val role = InstalledRole.entries.firstOrNull { it.server == row["role"] } ?: return null
        val record = row.text("department")
        if ((role == InstalledRole.HEAD) != (record != null)) return null
        // IN4: a time that cannot be read is not the same as none.
        val at = PersonalRecords.time(row.text("at"))
        if (at == null && row["at"] != null) return null
        fun yes(key: String) = row[key] as? Boolean
        return InstalledRow(
            role, row.text("user") ?: return null, row.named() ?: return null, record, row.text("by_name"), at,
            enabled = yes("enabled") ?: return null, owner = yes("owner") ?: return null, unknown = yes("unknown") ?: return null, both = row["both_roles"] != null,
            untilHandover = yes("until_handover") ?: return null, sameName = yes("same_name") ?: return null, wasHrHead = yes("was_hr_head") ?: return null,
        )
    }

    private fun end(item: Any?): InstalledEnd? {
        val row = item as? Map<*, *> ?: return null
        return InstalledEnd(row.named() ?: return null, row.text("department") ?: return null)
    }

    private fun person(item: Any?): InstalledPerson? {
        val row = item as? Map<*, *> ?: return null
        return InstalledPerson(row.text("user") ?: return null, row.named() ?: return null, row.text("department"), row.text("sign_in_name"), row["head_until_handover"] == true)
    }

    private fun place(item: Any?): InstalledDepartment? {
        val row = item as? Map<*, *> ?: return null
        return InstalledDepartment(row.text("name") ?: return null, row.text("label") ?: return null)
    }
}
