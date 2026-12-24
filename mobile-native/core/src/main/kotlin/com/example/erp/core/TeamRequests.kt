package com.example.erp.core

/*
 * Teams on the phone (A3; the owner's P159, API.md "Team requests and the approval screen"): the site's HR Exec, the
 * HR Head or the admin ask for a new worker's first team (`unassigned`, then `team_request`: kind Setup) or a change of
 * team (a worker of `team`, then `team_request`: kind Change). Nobody moves a worker directly: the approver the
 * approval screen names decides each request in the Inbox (`team_request_decide`, R8, core `TeamDecisions`, which
 * reads the same `team_requests` with the same reader). The Teams screen's own reads go straight to the server and are
 * not kept on the phone (Inbox's reading of `team_requests` is a kept copy, OfflineCopies); a request without an answer
 * is kept in the outbox (TR7) until sent.
 *
 * Path table (one test per row in TeamRequestsTest, named by its number):
 *
 * | #   | Part                 | Valid                                                      | Invalid / edge                                   |
 * |-----|----------------------|------------------------------------------------------------|--------------------------------------------------|
 * | TR1 | who                  | a site with `may_request_team` (bootstrap): Teams under    | no such site: no Teams; the server refuses       |
 * |     |                      | More, for those sites only                                 | anyone else (`not_allowed`)                      |
 * | TR2 | workers without team | `unassigned` read strictly, a waiting request said         | a row without ID or name: unreadable             |
 * | TR3 | waiting requests     | `team_requests` read by [TeamDecisions.rows] (one call, one| a row it cannot read: unreadable; no lead name:  |
 * |     |                      | reader): kind, worker, the leads by name, never a user ID  | "the lead now"/"a new lead"                      |
 * | TR4 | the new lead         | one of the site's `supervisors[]`, not the worker's lead   | none left: nothing to send                       |
 * | TR5 | what is sent         | `payload`: site, supervisor, employee, remarks (at most    | no lead, remarks over 2,000: not sent            |
 * |     |                      | 2,000), request_id; one ID per worker, lead and remarks    |                                                  |
 * | TR6 | answers              | saved: it waits for approval; each refusal code its words  | an unknown code: the request ID's or the         |
 * |     |                      |                                                            | server's sentence                                |
 * | TR7 | no answer            | a lost answer, a server failure or no signal: kept in the  | the outbox cannot keep it: the screen's Try      |
 * |     |                      | outbox (C58) under the same request ID, sent by itself     | again sends the same request                     |
 */

/** TR2: a worker without a team (`unassigned`). */
data class LooseWorker(val employee: String, val name: String, val designation: String?, val department: String?, val pending: Boolean)

object TeamRequests {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val UNASSIGNED = API + "unassigned"
    const val REQUEST = API + "team_request"
    const val REMARKS_MAX = 2000
    const val ASKED = "Asked. It waits for approval; the approver decides it in their Inbox."
    const val REMARKS_TOO_LONG = "Remarks can be at most 2,000 characters."
    const val NO_LEAD = "Choose the new team's lead."
    /** TR6 (MD 9 Dec, automatic, no human retry): a lost answer or no signal: kept on the phone and sent by itself. */
    const val KEPT = "Request saved on the phone. It will send by itself."

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }
    private fun Map<*, *>.yes(key: String): Boolean = when (val v = this[key]) {
        is Boolean -> v
        is Number -> v.toInt() == 1
        is String -> v.trim() == "1" || v.trim().equals("true", ignoreCase = true)
        else -> false
    }

    /** TR1: the sites where this person asks for teams. */
    fun sites(all: List<TeamSite>): List<TeamSite> = all.filter { it.mayRequestTeam }

    /** TR2: `unassigned`'s `workers`; null when the list or any row cannot be read. */
    fun unassigned(workers: Any?): List<LooseWorker>? = (workers as? List<*>)?.map { row ->
        val m = row as? Map<*, *> ?: return null
        LooseWorker(m.text("name") ?: return null, m.text("employee_name") ?: return null, m.text("designation"), m.text("department"), m.yes("team_request_pending"))
    }

    /** TR3: a request in one line, names only. */
    fun line(r: PendingTeamRequest): String =
        if (!r.change) "First team, with ${r.newLead ?: "a new lead"}." else "From ${r.currentLead ?: "the lead now"} to ${r.newLead ?: "a new lead"}."

    /** TR4: the leads a worker may be asked for: the site's, without the worker's lead now. */
    fun leads(site: TeamSite, current: String?): List<Pair<String, String>> = site.supervisors.filterKeys { it != current }.toList()

    /** TR5: why the request cannot go; null when it may. */
    fun problem(lead: String?, remarks: String): String? = when {
        lead == null -> NO_LEAD
        remarks.trim().codePointCount(0, remarks.trim().length) > REMARKS_MAX -> REMARKS_TOO_LONG
        else -> null
    }

    /** TR5: `team_request`'s one argument, or null when it may not go. */
    fun args(site: String, lead: String?, employee: String, remarks: String, requestId: String): Map<String, String?>? {
        if (problem(lead, remarks) != null) return null
        return Attendance.payload(mapOf("site" to site, "supervisor" to lead, "employee" to employee, "remarks" to remarks.trim(), "request_id" to requestId))
    }

    /** TR5: one request ID per worker, lead and remarks. */
    fun key(site: String, lead: String, employee: String, remarks: String): String = listOf(site, lead, employee, remarks.trim()).joinToString("\n")

    /** TR6: each refusal of `team_request` in plain words; null: not one of these. */
    fun refusal(code: String?): String? = when (code) {
        "not_allowed" -> "Only the project's HR Exec, the HR Head or the admin asks for a team, never a project manager."
        "request_pending" -> "A team request for this worker is waiting for approval already."
        "other_department" -> "That lead does not mark for this worker's department at this site. Choose another lead."
        "no_department" -> "This worker's record names no department. HR sets it first."
        "same_team" -> "The worker is in that team already."
        "supervisor_needed" -> "Choose an enabled lead of this site."
        "other_site" -> "This worker is in a team at another project."
        "company_mismatch" -> "This worker belongs to another company than this site."
        "site_disabled" -> "This site is switched off."
        "selection_size" -> "Choose one worker."
        "employee_inactive" -> "This worker is no longer active."
        "remarks_too_long" -> REMARKS_TOO_LONG
        else -> Requests.sentence(code)
    }
}
