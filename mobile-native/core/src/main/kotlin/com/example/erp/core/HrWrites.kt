package com.example.erp.core

import java.math.BigDecimal
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId

/*
 * HR's work for other people on the key phone (R29 writes, builder P-G; MD, 13 December 2026: everything in the app).
 * The owner's API.md "HR's work for other people" (server branch sg-hr-writes, contract ca1b57b0b8a3): ask for leave
 * for an employee (`hr_leave_apply`), withdraw or cancel it (`hr_leave_cancel`), mark an office employee's day
 * (`hr_attendance_mark`), correct a submitted day (`hr_attendance_correct`), change the emergency contact, the
 * addresses, the mobile and the personal mail (`hr_employee_contact`, `hr_employee_contact_save`), and give leave days
 * (`hr_leave_allocate`). Every write is a signed decision (one fingerprint,
 * `X-Signed-Decision`) with a reason of 5 to 1,000 characters and one request ID; a lost answer is kept and sent again
 * by itself (SignedDecision SD6). The server runs each as the HR person (Frappe HR's permissions decide), never on
 * HR's own record, and never gives a field worker attendance (the site's marking and the exceptions stay the way).
 * These rules only build what is sent and read the answers.
 *
 * Path table (one test per row in HrWritesTest, named by its number):
 *
 * | #    | Part                  | Valid row                                                  | Invalid row / edge                                   |
 * |------|-----------------------|------------------------------------------------------------|------------------------------------------------------|
 * | HW1  | the server has them   | a contract in [CONTRACTS], or one this app does not know   | a known contract without them, or none: nothing      |
 * |      |                       | (newer)                                                    | offered (People in HR stays read only)               |
 * | HW2  | signed                | every write signed and sent again by itself (SD6); the     | the read (`hr_employee_contact`) is not signed       |
 * |      |                       | outbox rows C59 to C65 and C69                             |                                                      |
 * | HW3  | leave for someone     | employee, `payload` (kind, days, half day within, the      | no kind, no days, last before first, a half day      |
 * |      |                       | leave's own reason), HR's reason trimmed                   | outside, a reason problem: not sent, with its words   |
 * | HW4  | a leave row's step    | Open draft: Withdraw; submitted, not cancelled: Cancel     | cancelled, or a decided draft: none                  |
 * | HW5  | withdraw or cancel    | name, the `modified` read, reason                          | no `modified` read: not sent                         |
 * | HW6  | mark a day            | employee, a day up to today, one of [STATUSES], reason     | a future day, another status: not sent               |
 * | HW7  | correct a day         | name, another status, the `modified` read, reason          | the same status: not sent                            |
 * | HW8  | contact read          | the five fields as text, `employee`, `modified`, `own`     | a field missing or no text, no `modified`, `own` no  |
 * |      |                       |                                                            | true/false: unreadable                               |
 * | HW9  | contact change        | only the fields that changed, as JSON; `modified` as read  | nothing changed, a value too long: not sent          |
 * | HW10 | refusals              | each code of API.md its sentence; Frappe HR's own          | an unknown code: the signature's or request ID's     |
 * |      |                       | (`refused`, `not_allowed`): the server's sentence          | words, else the server's sentence                    |
 * | HW11 | answers               | each write's answer in words (`already` on a cancel)       |                                                      |
 * | HW12 | one's own record      | `own` true: no write offered ("Use My HR")                 |                                                      |
 *
 * The owner's answers on #383 (15 December 2026):
 *
 * | HW13 | marking days (Q4)     | the owner's `hr_attendance_on_phone` (B75) yes: "Mark a    | no (default): neither offered; the server refuses    |
 * |      |                       | day" and "Correct this day"                                | `hr_attendance_off`; Work From Home off an approved  |
 * |      |                       |                                                            | work-from-home day: `wfh_not_approved`               |
 * | HW14 | leave days (Q5)       | `hr_leave_allocate`: kind, period, days (more than 0, at   | no kind, no period, last before first, days not in   |
 * |      |                       | most 366, in halves), HR's reason; signed, C64             | halves or out of range: not sent, with its words     |
 * | HW15 | the owner's record    | `owner_record` true: no write offered (Q10)                | `owner_record` missing or no true/false: unreadable  |
 * | HW16 | mobile and mail (Q3,  | 10 to 15 digits (+, spaces, -, brackets); a mail with one  | otherwise not sent; `mobile_taken` (one number, one  |
 * |      | Q13)                  | @ and a dot; a new mobile: "ask them to verify it"         | person) in words                                     |
 * | HW18 | a second HR manager   | above the server's `leave_allocation_second_approver_days`:| a row of another kind: unreadable; the maker:         |
 * |      | (Q5, the owner's      | "Leave days asked ... Another HR manager approves them";   | `raised_by_you`; decided meanwhile: `not_pending`     |
 * |      | answer)               | the drafts listed, approve or reject signed, C65           |                                                      |
 * | HW19 | link again (#391,     | the HR Head (`hr_head`) on a person's page: employee, the  | not the HR Head, one's own or the owner's record, a   |
 * |      | option (b))           | `modified` read, reason; signed, C69; "Link set again."    | reason problem: not offered or not sent               |
 * | HW17 | made offline (Q8)     | a kept write and its sent line say when it was made;       |                                                      |
 * |      |                       | "Made offline at" only from the server's `made_offline_at` |                                                      |
 */

/** An employee's contact fields as `hr_employee_contact` reads them. [own]: the HR person's own record; [ownerRecord]: an owner's (HW15). */
data class HrContact(
    val employee: String, val name: String?, val modified: String, val values: Map<String, String>, val own: Boolean, val ownerRecord: Boolean = false,
    /** HW19 (#391): the account the record is linked to, whether that link counts, who set it, and whether the server lets this person link it again. */
    val link: HrLink? = null,
) {
    /** HW12, HW15: no write is offered. */
    val closed: Boolean get() = own || ownerRecord
}

/** HW19: a staff record's link to its user as `hr_employee_contact` reads it (#391). */
data class HrLink(
    val userId: String, val counts: Boolean, val linkedBy: String?, val mayRelink: Boolean,
    /** Whether the account is enabled, and its other staff records (#391, the review of 0b557e1a, point 5); null: an older server. */
    val enabled: Boolean? = null, val otherRecords: List<String> = emptyList(),
)

/** HW14: the leave days HR gives (a Leave Allocation): kind, period, days as typed. */
data class HrAllocation(val type: String? = null, val from: LocalDate? = null, val to: LocalDate? = null, val days: String = "")

/** A write HR may do on one leave row or one attendance row. */
enum class HrStep(val button: String) {
    WITHDRAW("Withdraw this request"),
    CANCEL("Cancel this leave"),
    CORRECT("Correct this day"),
}

object HrWrites {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val LEAVE_APPLY = API + "hr_leave_apply"
    const val LEAVE_CANCEL = API + "hr_leave_cancel"
    const val MARK = API + "hr_attendance_mark"
    const val CORRECT = API + "hr_attendance_correct"
    const val CONTACT = API + "hr_employee_contact"
    const val CONTACT_SAVE = API + "hr_employee_contact_save"
    /** HW19 (#391): the HR Head sets a staff record's link to its user again, so it counts for HR's requests. */
    const val RELINK = API + "hr_employee_relink"
    const val ALLOCATE = API + "hr_leave_allocate"
    const val DECIDE_ALLOCATION = API + "hr_leave_allocation_decide"

    /** HW2: the signed writes (SignedDecision.METHODS). */
    val CHANGES = setOf(LEAVE_APPLY, LEAVE_CANCEL, MARK, CORRECT, CONTACT_SAVE, ALLOCATE, DECIDE_ALLOCATION, RELINK)

    /**
     * HW1: the contracts with these calls: `ca1b57b0b8a3` (#383, merged into the owner's main 462bbf62, 16 Dec 2026,
     * with `payroll_done`, `status_changed` and the owner's answers Q3 to Q13), and `fedeecfdd66f` (#391 on that main). The earlier `56a8fce8a43e`,
     * `664b93eadcd8`, `75e736c8345b`, `5fc08c9617a6`, `376d24e9eab2`, `a55aac3de641` and `6ca52315dac9` were never merged.
     * `4eb884e227ec` (the owner's main with P284, 18 Dec) and `3048e22cb2b4` (P299 on it; `70f315748538` after the P293-to-P299 renumber, 19 Dec): P299 (alert retries, 17 Dec 2026) on the owner's main with #383; the same calls.
     * P288 (site entry and exit times) `db4e6b1afd16` (the owner's main 28cdbc4b, after P284 `4eb884e227ec`), `8ae66ec98b64` (his mains 916d33b6 and 4304fa58) `3e67820e6eab` (his main d24a8c70, 19 Dec 2026) and `272004e00d84` (P288 on his main b3d1db70, 20 Dec 2026); the same calls.
     */
    val CONTRACTS = setOf("ca1b57b0b8a3", "04853b047267", "e364eb40225b", "4eb884e227ec", "3048e22cb2b4", "70f315748538", "b00727192a23", "0a9857c26983", "fd05fb30087d", "d594da4ad1f9", "db4e6b1afd16", "8ae66ec98b64", "3e67820e6eab", "272004e00d84", "fedeecfdd66f", "ca564738c547", "84283ae39460", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5", "cd5d3d2ab7ee", "8e95269e8bd6", "2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "45c1662f4a50", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "7adbca8070a2", "8539ce4842cd", "218973a33a16", "21a43dea1f24", "89ba94512a0b", "91c58d7ff20b", "4da59840d49b")

    /** HW1: a known contract without them offers nothing; an unknown one may be newer and is tried (the server decides). */
    fun server(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CONTRACTS

    /** HW6: the statuses HR may mark (On Leave comes only from an approved leave). */
    val STATUSES = listOf("Present", "Absent", "Half Day", "Work From Home")

    /** HW8: the fields HR may change, with their words and longest value. */
    val CONTACT_FIELDS: Map<String, Pair<String, Int>> = linkedMapOf(
        "person_to_be_contacted" to ("Emergency contact: name" to 140),
        "emergency_phone_number" to ("Emergency contact: phone" to 140),
        "relation" to ("Emergency contact: relation" to 140),
        "current_address" to ("Address now" to 1000),
        "permanent_address" to ("Permanent address" to 1000),
        "cell_number" to ("Mobile number" to 20),
        "personal_email" to ("Personal mail" to 140),
    )
    const val MOBILE = "cell_number"
    const val MAIL = "personal_email"

    /** HW14: the most days one allocation gives. */
    val MAX_DAYS = BigDecimal(366)

    /** The kinds of leave HR may choose from: Frappe HR's Leave Type list, read as HR (one page). */
    // ponytail: one page of DocLists.PAGE kinds; a company with more kinds than that needs "Show more" here.
    val LEAVE_TYPES = DocList("Leave Type", listOf("name"), emptyList<Any?>(), "name asc", { row ->
        (row["name"] as? String)?.trim()?.takeIf { it.isNotEmpty() }?.let { ListRow(it, it, "") }
    })

    const val OWN = "This is your own record. Use My HR for your own."
    const val OWNER = "This is the owner's record. HR does not change it."
    const val RAISED_BY_YOU = "You asked for this leave for them, so someone else decides it."
    const val PAYROLL_DONE = "Payroll for these days is done, so they cannot be changed here. Ask the owner."
    const val WAITS_SECOND = "Another HR manager approves them before they count."
    const val ALLOCATION_RAISED = "You asked for these leave days, so another HR manager approves them."
    const val NOT_VERIFIED = "The new mobile number is not verified yet: ask them to open More, Verify my number, on their phone."
    const val FIELD_WORKERS = "Field workers' days come from the site's marking; a wrong one is put right through Attendance problems."

    // ---------- leave ----------

    /** HW3: the first problem of a leave HR asks for, or null. */
    fun leaveProblem(form: LeaveForm, reason: String): String? {
        val from = form.from
        val to = form.to
        return when {
            form.type.isNullOrBlank() -> "Choose the kind of leave."
            from == null || to == null -> "Choose the first and the last day."
            to.isBefore(from) -> "The last day is before the first day."
            form.halfDay && MyHr.halfDayOf(form).let { it == null || it.isBefore(from) || it.isAfter(to) } -> "Choose which day is the half day. It must be one of the leave days."
            form.reason.trim().length > MyHr.MAX_REASON -> "The leave's reason is too long: at most ${MyHr.MAX_REASON} characters."
            else -> Presence.reasonProblem(reason)
        }
    }

    /** HW3: `hr_leave_apply`'s arguments (without `request_id`), or null when it may not be sent. */
    fun leaveArgs(employee: String, form: LeaveForm, reason: String): Map<String, String?>? {
        if (leaveProblem(form, reason) != null) return null
        val doc = linkedMapOf<String, Any?>(
            "leave_type" to form.type!!.trim(), "from_date" to form.from.toString(), "to_date" to form.to.toString(), "half_day" to if (form.halfDay) 1 else 0,
        )
        if (form.halfDay) doc["half_day_date"] = MyHr.halfDayOf(form).toString()
        form.reason.trim().takeIf { it.isNotEmpty() }?.let { doc["description"] = it }
        return mapOf("employee" to employee, "payload" to Attendance.json(doc), "reason" to reason.trim())
    }

    /** HW4: the step a leave row allows, from its `docstatus` and `status`; null: none. */
    fun leaveStep(row: ListRow): HrStep? = when {
        row.facts["docstatus"] == "1" -> HrStep.CANCEL
        row.facts["docstatus"] == "0" && row.facts["status"] == "Open" -> HrStep.WITHDRAW
        else -> null
    }

    /** HW5: `hr_leave_cancel`'s arguments, or null. */
    fun cancelArgs(row: ListRow, reason: String): Map<String, String?>? {
        val modified = row.facts["modified"]
        if (leaveStep(row) == null || modified == null || Presence.reasonProblem(reason) != null) return null
        return mapOf("name" to row.name, "modified" to modified, "reason" to reason.trim())
    }

    // ---------- attendance ----------

    /** HW6: the first problem of a day HR marks, or null. */
    fun markProblem(day: LocalDate, status: String?, reason: String, today: LocalDate): String? = when {
        day.isAfter(today) -> "A day in the future cannot be marked."
        status !in STATUSES -> "Choose Present, Absent, Half Day or Work From Home."
        else -> Presence.reasonProblem(reason)
    }

    /** HW6: `hr_attendance_mark`'s arguments, or null. */
    fun markArgs(employee: String, day: LocalDate, status: String?, reason: String, today: LocalDate): Map<String, String?>? {
        if (markProblem(day, status, reason, today) != null) return null
        return mapOf("employee" to employee, "attendance_date" to day.toString(), "status" to status, "reason" to reason.trim())
    }

    /** HW13: "Mark a day" and "Correct this day" only while the owner's B75 is yes (the server refuses either way). */
    fun mayMark(settings: AppSettings): Boolean = settings.hrAttendanceOnPhone

    /** HW7: the statuses a day may be corrected to (not the one it has). */
    fun corrections(row: ListRow): List<String> = STATUSES.filter { it != row.facts["status"] }

    /** HW7: `hr_attendance_correct`'s arguments, or null. */
    fun correctArgs(row: ListRow, status: String?, reason: String): Map<String, String?>? {
        val modified = row.facts["modified"]
        if (status !in corrections(row) || modified == null || Presence.reasonProblem(reason) != null) return null
        return mapOf("name" to row.name, "status" to status, "modified" to modified, "reason" to reason.trim())
    }

    // ---------- contact ----------

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** HW8: `hr_employee_contact`'s answer, strictly; null when it cannot be read. */
    fun contact(fields: Map<String, Any?>): HrContact? {
        val employee = fields.text("employee") ?: return null
        val modified = fields.text("modified") ?: return null
        val own = when (fields["own"]) {
            true, "true", "1", 1 -> true
            false, "false", "0", 0 -> false
            else -> return null
        }
        val values = CONTACT_FIELDS.keys.associateWith { key -> (fields[key] as? String ?: return null).trim() }
        val name = fields["employee_name"]?.let { it as? String ?: return null }?.trim()?.takeIf { it.isNotEmpty() }
        val ownerRecord = when (fields["owner_record"]) {
            true, "true", "1", 1 -> true
            false, "false", "0", 0 -> false
            else -> return null
        }
        // HW19: an older server sends no link: nothing about it is shown and "Link to this user again" is not offered.
        val link = fields.text("user_id")?.let { userId ->
            val others = when (val raw = fields["user_other_records"]) {
                null -> emptyList()
                is List<*> -> raw.map { it as? String ?: return null }
                else -> return null
            }
            HrLink(userId, flag(fields["link_counts"]) ?: return null, fields.text("linked_by"), flag(fields["may_relink"]) ?: return null,
                fields["user_enabled"]?.let { flag(it) ?: return null }, others)
        }
        return HrContact(employee, name, modified, values, own, ownerRecord, link)
    }

    private fun flag(value: Any?): Boolean? = when (value) {
        true, "true", "1", 1 -> true
        false, "false", "0", 0 -> false
        else -> null
    }

    /** HW9: what changed, within each field's length; null when a value is too long. */
    fun contactChanges(now: HrContact, typed: Map<String, String>): Map<String, String>? {
        val changed = CONTACT_FIELDS.keys.mapNotNull { key -> typed[key]?.trim()?.takeIf { it != now.values[key] }?.let { key to it } }.toMap()
        return changed.takeIf { it.all { (key, value) -> value.length <= CONTACT_FIELDS.getValue(key).second } }
    }

    /** HW16: a mobile number as the server takes it: 10 to 15 digits, with +, spaces, - and brackets; empty clears it. */
    fun mobileOk(value: String): Boolean = value.isEmpty() ||
        (value.all { it in '0'..'9' || it in "+ ()-" } && value.count { it in '0'..'9' } in 10..15)

    /** HW16: a mail address as the server takes it: one @, something before it, a dot after it, no spaces. */
    fun mailOk(value: String): Boolean {
        if (value.isEmpty()) return true
        val parts = value.split('@')
        if (parts.size != 2 || value.any { it.isWhitespace() } || parts[0].isEmpty()) return false
        val domain = parts[1].split('.')
        return domain.size >= 2 && domain.first().isNotEmpty() && domain.last().isNotEmpty()
    }

    /** HW9, HW16: the first problem of a contact change, or null. */
    fun contactProblem(now: HrContact, typed: Map<String, String>, reason: String): String? {
        val changes = contactChanges(now, typed) ?: return "One of the values is too long."
        return when {
            changes.isEmpty() -> "Nothing was changed."
            changes[MOBILE]?.let { !mobileOk(it) } == true -> "The mobile number needs 10 to 15 digits."
            changes[MAIL]?.let { !mailOk(it) } == true -> "This mail address cannot be used. Check it."
            else -> Presence.reasonProblem(reason)
        }
    }

    /** HW19: `hr_employee_relink`'s arguments, or null (one's own or the owner's record, a reason problem). */
    fun relinkArgs(now: HrContact, reason: String): Map<String, String?>? {
        val link = now.link?.takeIf { it.mayRelink } ?: return null
        if (now.closed || Presence.reasonProblem(reason) != null) return null
        return mapOf("employee" to now.employee, "modified" to now.modified, "user_id" to link.userId, "reason" to reason.trim())
    }

    /** HW19: the link in words, for the re-link page (status as icon and words, never colour alone). */
    fun linkCounts(link: HrLink): String = if (link.counts) "Counts now: yes" else "Counts now: no"

    /** HW19: whether the account can sign in, in words; null when the server did not say. */
    fun linkEnabled(link: HrLink): String? = link.enabled?.let { if (it) "Account: enabled" else "Account: disabled" }

    /** HW19: the account's other staff records, in words. */
    fun linkOthers(link: HrLink): String = if (link.otherRecords.isEmpty()) "None" else link.otherRecords.joinToString(", ")

    /** HW9: `hr_employee_contact_save`'s arguments, or null. */
    fun contactArgs(now: HrContact, typed: Map<String, String>, reason: String): Map<String, String?>? {
        if (contactProblem(now, typed, reason) != null || now.closed) return null
        return mapOf("employee" to now.employee, "modified" to now.modified, "values" to Attendance.json(contactChanges(now, typed)!!), "reason" to reason.trim())
    }

    // ---------- leave days (HW14) ----------

    /** HW14: the days as typed, or null: more than 0, at most [MAX_DAYS], whole or half days. */
    fun days(typed: String): BigDecimal? = typed.trim().toBigDecimalOrNull()?.takeIf {
        it.signum() > 0 && it <= MAX_DAYS && it.multiply(BigDecimal(2)).stripTrailingZeros().scale() <= 0
    }

    /** HW14: the first problem of leave days HR gives, or null. */
    fun allocationProblem(form: HrAllocation, reason: String): String? {
        val from = form.from
        val to = form.to
        return when {
            form.type.isNullOrBlank() -> "Choose the kind of leave."
            from == null || to == null -> "Choose the first and the last day of the period."
            to.isBefore(from) -> "The last day is before the first day."
            days(form.days) == null -> "Give between half a day and 366 days, in whole or half days."
            else -> Presence.reasonProblem(reason)
        }
    }

    /** HW14: `hr_leave_allocate`'s arguments (without `request_id`), or null when it may not be sent. */
    fun allocationArgs(employee: String, form: HrAllocation, reason: String): Map<String, String?>? {
        if (allocationProblem(form, reason) != null) return null
        val doc = linkedMapOf<String, Any?>(
            "leave_type" to form.type!!.trim(), "from_date" to form.from.toString(), "to_date" to form.to.toString(),
            "new_leaves_allocated" to days(form.days)!!.stripTrailingZeros().toPlainString(),
        )
        return mapOf("employee" to employee, "payload" to Attendance.json(doc), "reason" to reason.trim())
    }

    // ---------- a second HR manager (HW18) ----------

    /**
     * HW18: leave days waiting for a second HR manager (`pending_second`, the server's
     * `leave_allocation_second_approver_days`): Leave Allocation drafts the server counted above the setting
     * (`custom_second_approver_pending`, so a draft amendment within it is not shown), read as HR, newest first.
     * [facts]: `modified`, `owner` (who asked). A row of another kind is unreadable. Never the rows [me] asked for: left out by the server
     * (`owner != me`), so "Show more" pages only what may be decided.
     */
    fun pendingAllocations(me: String?) = DocList(
        "Leave Allocation", listOf("name", "employee", "employee_name", "leave_type", "new_leaves_allocated", "from_date", "to_date", "owner", "modified", "docstatus"),
        listOfNotNull(
            listOf("Leave Allocation", "docstatus", "=", 0), listOf("Leave Allocation", "custom_second_approver_pending", "=", 1),
            me?.let { listOf("Leave Allocation", "owner", "!=", it) },
        ), "modified desc, name desc", { row ->
            fun text(key: String) = (row[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }
            if (row["docstatus"]?.toString()?.substringBefore('.') != "0") return@DocList null
            val name = text("name") ?: return@DocList null
            val kind = text("leave_type") ?: return@DocList null
            val days = row["new_leaves_allocated"]?.let { HrRead.decimal(it) } ?: return@DocList null
            val from = Attendance.day(text("from_date")) ?: return@DocList null
            val to = Attendance.day(text("to_date")) ?: return@DocList null
            val modified = text("modified") ?: return@DocList null
            val who = text("employee_name") ?: text("employee") ?: return@DocList null
            ListRow(
                name, "${Inbox.short(who)}: ${days.stripTrailingZeros().toPlainString()} days of ${Inbox.short(kind)}",
                "${MyHr.span(from, to)} · asked by ${Inbox.short(text("owner") ?: "HR")}",
                listOfNotNull("modified" to modified, text("owner")?.let { "owner" to it }).toMap(),
            )
        },
    )

    /** HW18: the waiting section only for an HR manager (`bootstrap` `hr_head`), never with the rows [me] asked for. */
    fun waitingFor(rows: List<ListRow>, hrHead: Boolean, me: String?): List<ListRow> =
        if (!hrHead) emptyList() else rows.filter { me == null || !it.facts["owner"].equals(me, ignoreCase = true) }

    /** HW18: a refusal on the second approver's page; `raised_by_you` in this page's own words. */
    fun decideRefusal(code: String?): String? = if (code == "raised_by_you") ALLOCATION_RAISED else refusal(code)

    /** HW18: `hr_leave_allocation_decide`'s arguments (without `request_id`), or null when it may not be sent. */
    fun decideArgs(row: ListRow, approve: Boolean, reason: String): Map<String, String?>? {
        val modified = row.facts["modified"] ?: return null
        if (Presence.reasonProblem(reason) != null) return null
        return mapOf("name" to row.name, "decision" to if (approve) "approve" else "reject", "modified" to modified, "reason" to reason.trim())
    }

    // ---------- made offline (HW17) ----------

    internal fun at(madeAtMs: Long): String = Format.dayTime(LocalDateTime.ofInstant(Instant.ofEpochMilli(madeAtMs), ZoneId.systemDefault()))

    /** HW17: the kept-notice of an HR write the phone could not send yet, with when it was made. */
    fun kept(madeAtMs: Long): String = "Saved on this phone, made at ${at(madeAtMs)}. It will send by itself."

    /** HW17: the outbox's line once a kept HR write was sent ("made offline" only when the server's answer says so, [result]). */
    fun sent(item: Pending): String = "Sent: ${item.what}, made at ${at(item.madeAt)}."

    /** One request ID per change: the same act with the same reason is the same request. */
    fun key(method: String, args: Map<String, String?>): String = (listOf("hr", method) + args.toSortedMap().map { (k, v) -> "$k=$v" }).joinToString("\n")

    // ---------- answers ----------

    /** HW10: each refusal code in words; null: the server's own sentence. */
    fun refusal(code: String?): String? = when (code) {
        "not_allowed", "refused" -> null
        "own_record" -> OWN
        "not_found" -> "This is not found any more. Read the person again."
        "field_managed" -> "This worker's attendance comes from the site's marking. Use Attendance problems."
        "attendance_exists" -> "This day already has an attendance record. Correct that day instead."
        "not_submitted" -> "Only a submitted day can be corrected."
        "nothing_to_do" -> "Nothing changed: it is already so."
        "changed" -> "This changed meanwhile. Read it again, then decide."
        "leave_decided" -> "This request was decided meanwhile. Read the person again."
        "leave_type_needed" -> "Choose the kind of leave."
        "leave_dates_needed" -> "Choose the first and the last day."
        "leave_dates_invalid" -> "These dates cannot be used. Check the first and the last day and the half day."
        "leave_approver_invalid" -> "This person's leave approver is not set up rightly. Set their leave approver first."
        "day_invalid" -> "Choose today or an earlier day."
        "status_unknown" -> "Choose Present, Absent, Half Day or Work From Home."
        "field_not_allowed" -> "Only the emergency contact, the addresses, the mobile number and the personal mail can be changed here."
        "owner_record" -> OWNER
        "no_user_linked" -> "This staff record has no user linked. Ask the admin to set this person's user first."
        "hr_attendance_off" -> "Marking days on the phone is switched off by the owner. Mark it on the computer's Attendance screen."
        "wfh_not_approved" -> "This day has no approved work-from-home request, so it cannot be Work From Home."
        "days_invalid" -> "Give between half a day and 366 days, in whole or half days."
        "mobile_invalid" -> "The mobile number needs 10 to 15 digits."
        "email_invalid" -> "This mail address cannot be used. Check it."
        "mobile_taken" -> "Another employee already has this mobile number. One number belongs to one person."
        "mail_taken" -> null // the server's own sentence: another employee's, or an unlinked sign-in's ("link that sign-in first")
        "you_are_their_approver" -> "You are their leave approver. Ask another approver to be set first, or let the person ask themselves."
        "raised_by_you" -> RAISED_BY_YOU
        "not_pending" -> "These leave days were decided meanwhile. Read the list again."
        "second_approver_not_ready" -> "Leave days cannot be given on the phone until the company system is updated. Ask the admin."
        "decision_unknown" -> "The company system could not read this decision. Nothing was changed. Update the app."
        "too_long" -> "One of the values is too long."
        "reason_needed" -> Presence.REASON_SHORT
        "reason_too_long" -> "Keep the reason under 1,000 characters."
        "payroll_done" -> PAYROLL_DONE
        "status_changed" -> "The company system would save this day with another status, so nothing was changed. Read the person again."
        "hr_invalid" -> "The company system could not read this. Nothing was changed. Update the app."
        else -> SignedDecision.sentence(code) ?: Requests.sentence(code)
    }

    /** HW11, HW17: a write's answer in words, with "Made offline at ..." when the server says so; [ok] false when it cannot be read as done. */
    fun result(method: String, fields: Map<String, String?>): Pair<Boolean, String> =
        done(method, fields).let { (ok, words) -> ok to (fields["made_offline_at"]?.let { "$words Made offline at $it." } ?: words) }

    private fun done(method: String, fields: Map<String, String?>): Pair<Boolean, String> = when (method) {
        LEAVE_APPLY -> (fields["name"] != null) to "Leave request made. It waits for their leave approver."
        LEAVE_CANCEL -> when {
            fields["already"] == "true" -> true to "It was cancelled already. Nothing changed."
            fields["docstatus"] == "2" -> true to "Leave cancelled."
            fields["status"] == "Cancelled" -> true to "Leave request withdrawn."
            else -> false to "The answer could not be read. Read the person again to see where it stands."
        }
        MARK -> (fields["name"] != null) to "Day marked: ${fields["status"] ?: "as chosen"}."
        CORRECT -> (fields["name"] != null) to "Day corrected to ${fields["status"] ?: "the new status"}."
        RELINK -> (fields["employee"] != null) to "Link set again. Their staff record now counts for HR's requests."
        CONTACT_SAVE -> (fields["employee"] != null) to if (fields["number_check_needed"] == "true") "Contact details saved. $NOT_VERIFIED" else "Contact details saved."
        ALLOCATE -> (fields["name"] != null) to (fields["new_leaves_allocated"]?.removeSuffix(".0") ?: "as asked").let { days ->
            val kind = fields["leave_type"] ?: "the kind chosen"
            if (fields["pending_second"] == "true") "Leave days asked: $days days of $kind. $WAITS_SECOND" else "Leave days given: $days days of $kind."
        }
        DECIDE_ALLOCATION -> when (fields["decision"]) {
            "approve" -> true to "Leave days approved. They count now."
            // The server keeps a rejected draft (Frappe's Discard) and sends the reason back; an older server sends none.
            "reject" -> true to (fields["reason"]?.trim()?.takeIf { it.isNotEmpty() }
                ?.let { "Rejected: $it. Nothing was given; the request stays on record." } ?: "Leave days rejected. Nothing was given.")
            else -> false to "The answer could not be read. Read the list again to see where it stands."
        }
        else -> false to "The answer could not be read."
    }
}
