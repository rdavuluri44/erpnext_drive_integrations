package com.example.erp.core

import java.time.LocalDate

/*
 * HR's requests for other people on the key phone (Q6 on #383; MD, 13 December 2026: everything in the app). The
 * owner's API.md "HR's requests for other people" (contract fedeecfdd66f): HR asks, for another employee, for a day off
 * for holiday work (Compensatory Leave Request), on-duty or work-from-home days (Attendance Request) or a shift (Shift
 * Assignment) with `hr_request_make`, as a draft; the person's approver on record (HR for a shift or when they have
 * none; #391 option (a), decided by the owner, 16 Dec 2026) approves or rejects it (`hr_request_decide`); HR
 * withdraws a draft or cancels a decided one (`hr_request_cancel`). Every write is a signed decision (one fingerprint,
 * `X-Signed-Decision`) with a reason of 5 to 1,000 characters and one request ID; a lost answer is kept and sent again
 * by itself (SignedDecision SD6). The server runs each as the HR person (ERPNext's permissions decide), never on HR's
 * own or the owner's record, never by the maker, never twice for the same days, never on days payroll is done. These
 * rules only build what is sent and read the answers.
 *
 * Path table (one test per row in HrRequestsTest, named by its number):
 *
 * | #    | Part                  | Valid row                                                  | Invalid row / edge                                   |
 * |------|-----------------------|------------------------------------------------------------|------------------------------------------------------|
 * | HQ1  | the server has them   | a contract in [CONTRACTS], or one this app does not know   | a known contract without them, or none: nothing      |
 * |      |                       | (newer)                                                    | offered                                              |
 * | HQ2  | signed                | every write signed and sent again by itself (SD6); outbox  |                                                      |
 * |      |                       | rows C66 to C68                                            |                                                      |
 * | HQ3  | day off for holiday   | kind of leave, worked days up to today, a half day within, | no kind, a future day, last before first, a half day |
 * |      | work                  | HR's reason trimmed                                        | outside, a reason problem: not sent, with its words  |
 * | HQ4  | on duty or work from  | On duty or Work from home, days up to today, a half day    | no choice, a future day, last before first: not sent |
 * |      | home                  | within                                                     |                                                      |
 * | HQ5  | a shift               | the shift, a first day, an optional last day               | no shift, last before first: not sent                |
 * | HQ6  | a person's requests   | each kind of that employee, newest first; Waiting,         | a row of another employee, without its days, or a    |
 * |      |                       | Approved or Closed with its icon kind                      | `docstatus` not 0, 1 or 2: unreadable                |
 * | HQ7  | waiting for a decision| drafts of each kind, never the ones [me] made              | a row that is no draft: unreadable                   |
 * | HQ8  | a row's step          | a draft: Withdraw; approved: Cancel                        | closed: none                                         |
 * | HQ9  | withdraw, cancel,     | kind, name, the `modified` read, the reason                | no `modified` read, a reason problem: not sent       |
 * |      | approve, reject       |                                                            |                                                      |
 * | HQ10 | refusals              | each code of API.md its sentence; Frappe HR's own          | an unknown code: the signature's or request ID's     |
 * |      |                       | (`refused`, `not_allowed`): the server's sentence          | words, else the server's sentence                    |
 * | HQ11 | answers               | each write's answer in words (`already` on a cancel)       | an answer without its fields: not done               |
 * | HQ12 | a closed request      | `hr_request_outcome`: Rejected, Withdrawn or Cancelled     | another state or no text: unreadable; a closed one   |
 * |      | (after the research)  | with HR's reason (the draft is kept, never deleted)        | without a reason line: Closed                        |
 * | HQ13 | who decides a waiting | `hr_request_outcome`'s `you_decide` false: why, in words   | no `you_decide` (older server): the buttons, the     |
 * |      | one (#391 (a))        | (`why_not`'s sentence); no buttons                         | server decides                                       |
 */

/** The three kinds of request, with their words for people who are not in IT. */
enum class HrKind(val doctype: String, val words: String, val ask: String, val first: String, val last: String) {
    COMP_OFF("Compensatory Leave Request", "Day off for holiday work", "Ask for a day off for holiday work", "work_from_date", "work_end_date"),
    ATTENDANCE("Attendance Request", "On duty or work from home", "Ask for on-duty or work-from-home days", "from_date", "to_date"),
    SHIFT("Shift Assignment", "Shift", "Give a shift", "start_date", "end_date"),
}

/** Where a request stands, shown as an icon and words (never colour alone). A list row says [CLOSED]; its page reads which (HQ12). */
enum class HrRequestState(val words: String) {
    WAITING("Waiting for a decision"),
    APPROVED("Approved"),
    CLOSED("Closed"),
    REJECTED("Rejected"),
    WITHDRAWN("Withdrawn"),
    CANCELLED("Cancelled"),
}

/** HQ12: a closed request's state and the reason HR gave (`hr_request_outcome`); HQ13: for a waiting one, [notYours]
 * says why this person does not decide it (null: they do, or an older server did not say). */
data class HrOutcome(val state: HrRequestState, val reason: String?, val notYours: String? = null)

/** A request HR asks for: [choice] is the kind of leave (HQ3), On Duty or Work From Home (HQ4), or the shift (HQ5). */
data class HrRequestForm(
    val kind: HrKind, val choice: String? = null, val from: LocalDate? = null, val to: LocalDate? = null,
    val halfDay: Boolean = false, val halfDayDate: LocalDate? = null,
)

object HrRequests {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val MAKE = API + "hr_request_make"
    const val DECIDE = API + "hr_request_decide"
    const val CANCEL = API + "hr_request_cancel"
    const val OUTCOME = API + "hr_request_outcome"

    /** HQ2: the signed writes (SignedDecision.METHODS). */
    val CHANGES = setOf(MAKE, DECIDE, CANCEL)

    /** HQ1: the contracts with these calls: `fedeecfdd66f` (Q6, sh-hr-requests on the owner's main a20c8933, 15 Dec 2026). */
    val CONTRACTS = setOf("fedeecfdd66f", "ca564738c547", "84283ae39460", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5", "8e95269e8bd6", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "7adbca8070a2", "8539ce4842cd", "218973a33a16", "21a43dea1f24", "89ba94512a0b", "91c58d7ff20b", "4da59840d49b")

    /** HQ1: a known contract without them offers nothing; an unknown one may be newer and is tried (the server decides). */
    fun server(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CONTRACTS

    /** HQ4: the server's values and their words. */
    const val ON_DUTY = "On Duty"
    const val WFH = "Work From Home"
    val ATTENDANCE_CHOICES = linkedMapOf(ON_DUTY to "On duty (working away from the office)", WFH to "Work from home (approved days only)")

    const val RAISED_BY_YOU = "You asked for this, so another person decides it."
    const val NOT_THEIR_APPROVER = "This person's approver on record decides this request."
    const val NO_ONE_ELSE = "Nobody else can decide this request yet: have an approver set for this person first."
    const val SELF_APPOINTED = "You changed who approves for this person, so another person decides this request."
    const val HISTORY_OFF = "Who decides this cannot be checked now: the change history is switched off. Ask the admin to switch it on again."
    const val NO_EMPLOYEE = "Your user has no employee record. Ask HR."
    const val LINK_UNTRUSTED = "Your employee record's link must be set by the HR Head or the admin."
    const val ONLY_APPROVER = "You are this person's only approver on record, so you cannot ask for them. Ask another HR person to ask."
    /** Who decides, under the form (#391 option (a)): a shift is HR's; the other kinds the person's approver on record. */
    fun whoDecides(kind: HrKind): String = if (kind == HrKind.SHIFT) "Another HR person approves or rejects it. You cannot decide your own request."
        else "Their approver on record approves or rejects it (another HR person if they have none). You cannot decide your own request."
    const val NOT_MINE = "The one who asked for it cannot decide it."
    const val ELSE_DECIDES = "Someone else decides this request."
    const val FIELD_WORKERS = "Field workers' days come from the site's marking, so they get no on-duty or work-from-home request here."

    /** The kinds of leave a day off for holiday work may be (Frappe HR's compensatory kinds), read as HR (one page). */
    // ponytail: one page of DocLists.PAGE kinds or shifts; a company with more needs "Show more" here.
    val LEAVE_TYPES = names("Leave Type", listOf(listOf("Leave Type", "is_compensatory", "=", 1)))

    /** The shifts HR may give, read as HR (one page). */
    val SHIFT_TYPES = names("Shift Type", emptyList<Any?>())

    private fun names(doctype: String, filters: Any?) = DocList(doctype, listOf("name"), filters, "name asc", { row ->
        (row["name"] as? String)?.trim()?.takeIf { it.isNotEmpty() }?.let { ListRow(it, it, "") }
    })

    // ---------- asking (HQ3 to HQ5) ----------

    /** Also under the calendar, where these days cannot be picked (P314). */
    const val NOT_FUTURE = "Days in the future cannot be asked for here."
    const val HALF_DAY = "Choose which day is the half day. It must be one of the days."

    fun halfDayOf(form: HrRequestForm): LocalDate? = if (form.from != null && form.from == form.to) form.from else form.halfDayDate

    /** HQ3 to HQ5: the first problem of a request HR asks for, or null. */
    fun problem(form: HrRequestForm, reason: String, today: LocalDate): String? {
        val from = form.from
        val to = form.to
        val past = form.kind != HrKind.SHIFT
        return when {
            form.choice.isNullOrBlank() -> when (form.kind) {
                HrKind.COMP_OFF -> "Choose the kind of leave."
                HrKind.ATTENDANCE -> "Choose On duty or Work from home."
                HrKind.SHIFT -> "Choose the shift."
            }
            form.kind == HrKind.ATTENDANCE && form.choice !in ATTENDANCE_CHOICES -> "Choose On duty or Work from home."
            from == null || (to == null && past) -> "Choose the first and the last day."
            to != null && to.isBefore(from) -> "The last day is before the first day."
            past && to!!.isAfter(today) -> NOT_FUTURE
            past && form.halfDay && halfDayOf(form).let { it == null || it.isBefore(from) || it.isAfter(to!!) } -> HALF_DAY
            else -> Presence.reasonProblem(reason)
        }
    }

    /** HQ3 to HQ5: `hr_request_make`'s arguments (without `request_id`), or null when it may not be sent. */
    fun makeArgs(employee: String, form: HrRequestForm, reason: String, today: LocalDate): Map<String, String?>? {
        if (problem(form, reason, today) != null) return null
        val choice = form.choice!!.trim()
        val doc = linkedMapOf<String, Any?>()
        when (form.kind) {
            HrKind.COMP_OFF -> doc["leave_type"] = choice
            HrKind.ATTENDANCE -> doc["kind"] = choice
            HrKind.SHIFT -> doc["shift_type"] = choice
        }
        doc[form.kind.first] = form.from.toString()
        form.to?.let { doc[form.kind.last] = it.toString() }
        if (form.kind != HrKind.SHIFT) {
            doc["half_day"] = if (form.halfDay) 1 else 0
            if (form.halfDay) doc["half_day_date"] = halfDayOf(form).toString()
        }
        return mapOf("employee" to employee, "doctype" to form.kind.doctype, "payload" to Attendance.json(doc), "reason" to reason.trim())
    }

    // ---------- the lists (HQ6, HQ7) ----------

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    private fun docstatus(value: Any?): Int? = HrRead.decimal(value)?.let { d -> listOf(0, 1, 2).firstOrNull { java.math.BigDecimal(it).compareTo(d) == 0 } }

    /** HQ6: where a row stands from its `docstatus`. */
    fun state(row: ListRow): HrRequestState? = when (row.facts["docstatus"]) {
        "0" -> HrRequestState.WAITING
        "1" -> HrRequestState.APPROVED
        "2" -> HrRequestState.CLOSED
        else -> null
    }

    /** HQ12: `hr_request_outcome`'s answer; null when it cannot be read. */
    fun outcome(fields: Map<String, String?>): HrOutcome? {
        val state = when (fields["state"]) {
            "waiting" -> HrRequestState.WAITING
            "approved" -> HrRequestState.APPROVED
            "rejected" -> HrRequestState.REJECTED
            "withdrawn" -> HrRequestState.WITHDRAWN
            "cancelled" -> HrRequestState.CANCELLED
            "closed" -> HrRequestState.CLOSED
            else -> return null
        }
        // HQ13 (#391 (a)): the server says whether this person decides a waiting request, so no fingerprint is asked
        // for a decision it then refuses.
        val notYours = if (state == HrRequestState.WAITING && fields["you_decide"]?.lowercase() in setOf("false", "0")) refusal(fields["why_not"]) ?: ELSE_DECIDES else null
        return HrOutcome(state, fields["reason"]?.let { HrRead.plain(it) }?.trim()?.takeIf { it.isNotEmpty() && it != "None" && it != "null" }, notYours)
    }

    private fun fields(kind: HrKind) = listOf("name", "employee", "employee_name", kind.first, kind.last, "docstatus", "modified", "owner") + when (kind) {
        HrKind.COMP_OFF -> listOf("leave_type")
        HrKind.ATTENDANCE -> listOf("reason")
        HrKind.SHIFT -> listOf("shift_type")
    }

    private fun what(kind: HrKind, row: Map<String, Any?>): String? = when (kind) {
        HrKind.COMP_OFF -> row.text("leave_type")?.let { "Day off for holiday work: ${Inbox.short(it)}" }
        HrKind.ATTENDANCE -> row.text("reason")?.let { if (it == WFH) "Work from home" else if (it == ON_DUTY) "On duty" else Inbox.short(it) }
        HrKind.SHIFT -> row.text("shift_type")?.let { "Shift: ${Inbox.short(it)}" }
    }

    private fun row(kind: HrKind, row: Map<String, Any?>, employee: String?, waitingOnly: Boolean): ListRow? {
        val id = row.text("employee") ?: return null
        if (employee != null && id != employee) return null
        val status = docstatus(row["docstatus"]) ?: return null
        if (waitingOnly && status != 0) return null
        val name = row.text("name") ?: return null
        val from = Attendance.day(row.text(kind.first)) ?: return null
        val to = row.text(kind.last)?.let { Attendance.day(it) ?: return null }
        val title = what(kind, row) ?: return null
        val days = when {
            to != null -> MyHr.span(from, to)
            kind == HrKind.SHIFT -> "from ${Format.date(from)}, no end"
            else -> Format.date(from)
        }
        val facts = listOfNotNull("doctype" to kind.doctype, "docstatus" to status.toString(), row.text("modified")?.let { "modified" to it }, row.text("owner")?.let { "owner" to it }).toMap()
        val state = listOf(HrRequestState.WAITING, HrRequestState.APPROVED, HrRequestState.CLOSED)[status]
        val who = if (employee == null) "${Inbox.short(row.text("employee_name") ?: id)}: " else ""
        return ListRow(name, who + title, listOf(days, state.words).joinToString(" · "), facts)
    }

    /** HQ6: [employee]'s requests of [kind], newest first. */
    fun list(kind: HrKind, employee: String) = DocList(
        kind.doctype, fields(kind), listOf(listOf(kind.doctype, "employee", "=", employee)), "${kind.first} desc, name desc", { row(kind, it, employee, false) },
    )

    /** HQ7: the requests of [kind] waiting for a decision, newest change first; never the ones [me] made (the server refuses them anyway). */
    fun waiting(kind: HrKind, me: String?) = DocList(
        kind.doctype, fields(kind),
        listOfNotNull(listOf(kind.doctype, "docstatus", "=", 0), me?.let { listOf(kind.doctype, "owner", "!=", it) }),
        "modified desc, name desc", { row(kind, it, null, true) },
    )

    // ---------- deciding and cancelling (HQ8, HQ9) ----------

    /** HQ8: the step a row allows. */
    enum class Step(val button: String) {
        WITHDRAW("Withdraw this request"),
        CANCEL("Cancel this request"),
    }

    /** HQ8: a draft may be withdrawn, an approved one cancelled; a closed one nothing. */
    fun step(row: ListRow): Step? = when (state(row)) {
        HrRequestState.WAITING -> Step.WITHDRAW
        HrRequestState.APPROVED -> Step.CANCEL
        else -> null
    }

    /** HQ9: `hr_request_cancel`'s arguments, or null. */
    fun cancelArgs(row: ListRow, reason: String): Map<String, String?>? {
        val doctype = row.facts["doctype"] ?: return null
        val modified = row.facts["modified"] ?: return null
        if (step(row) == null || Presence.reasonProblem(reason) != null) return null
        return mapOf("doctype" to doctype, "name" to row.name, "modified" to modified, "reason" to reason.trim())
    }

    /** HQ9: `hr_request_decide`'s arguments, or null (only a waiting one). */
    fun decideArgs(row: ListRow, approve: Boolean, reason: String): Map<String, String?>? {
        val doctype = row.facts["doctype"] ?: return null
        val modified = row.facts["modified"] ?: return null
        if (state(row) != HrRequestState.WAITING || Presence.reasonProblem(reason) != null) return null
        return mapOf("doctype" to doctype, "name" to row.name, "decision" to if (approve) "approve" else "reject", "modified" to modified, "reason" to reason.trim())
    }

    /** One request ID per change: the same act with the same reason is the same request. */
    fun key(method: String, args: Map<String, String?>): String = (listOf("hr-request", method) + args.toSortedMap().map { (k, v) -> "$k=$v" }).joinToString("\n")

    // ---------- answers (HQ10, HQ11) ----------

    /** HQ10: each refusal code in words; null: the server's own sentence. */
    fun refusal(code: String?): String? = when (code) {
        "not_allowed", "refused" -> null
        "own_record" -> "This is your own record. Another HR person can do this."
        "owner_record" -> "This is the owner's record. HR does not change it."
        "raised_by_you" -> RAISED_BY_YOU
        "not_their_approver" -> NOT_THEIR_APPROVER
        "self_appointed_approver" -> SELF_APPOINTED
        "no_one_else_decides" -> NO_ONE_ELSE
        "you_are_their_approver" -> ONLY_APPROVER
        "history_off" -> HISTORY_OFF
        "no_employee" -> NO_EMPLOYEE
        "link_untrusted" -> LINK_UNTRUSTED
        "not_found" -> "This is not found any more. Read the person again."
        "not_pending" -> "This request was decided meanwhile. Read the list again."
        "changed" -> "This changed meanwhile. Read it again, then decide."
        "duplicate" -> "This person already has such a request for these days. Look at their requests first."
        "payroll_done" -> "Payroll for these days is done, so they cannot be changed here. Ask the owner."
        "field_managed" -> "This worker's days come from the site's marking. Use Attendance exceptions."
        "wfh_not_approved" -> "One of these days has no approved work-from-home request, so it cannot be Work from home."
        "kind_unknown", "decision_unknown", "hr_invalid" -> "The company system could not read this. Nothing was changed. Update the app."
        "leave_type_needed" -> "Choose the kind of leave."
        "shift_type_needed" -> "Choose the shift."
        "dates_needed" -> "Choose the first and the last day."
        "dates_invalid" -> "These dates cannot be used. Check the first and the last day and the half day."
        "day_invalid" -> "Days in the future cannot be asked for here."
        "reason_needed" -> Presence.REASON_SHORT
        "reason_too_long" -> "Keep the reason under 1,000 characters."
        else -> SignedDecision.sentence(code) ?: Requests.sentence(code)
    }

    /** HQ11: a write's answer in words; [first] false when it cannot be read as done. */
    fun result(method: String, fields: Map<String, String?>): Pair<Boolean, String> = when (method) {
        MAKE -> (fields["name"] != null) to "Request made. It waits for a decision."
        DECIDE -> when (fields["decision"]) {
            "approve" -> true to "Request approved."
            "reject" -> true to "Request rejected. It is kept with your reason."
            else -> false to "The answer could not be read. Read the list again to see where it stands."
        }
        CANCEL -> when {
            fields["already"] == "true" -> true to "It was cancelled already. Nothing changed."
            fields["outcome"] == "cancelled" -> true to "Request cancelled. It is kept with your reason."
            fields["outcome"] == "withdrawn" -> true to "Request withdrawn. It is kept with your reason."
            else -> false to "The answer could not be read. Read the person again to see where it stands."
        }
        else -> false to "The answer could not be read."
    }
}
