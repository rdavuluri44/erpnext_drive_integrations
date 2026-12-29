package com.example.erp.core

import java.time.LocalDate

/*
 * Presence incidents (P172/P173; the owner, 2 December 2026; API.md "Device and presence security"): a person away today
 * (absent or on leave) who acted in the app. HR and the admin see them (`presence_incidents`, GET) and decide each on
 * the key phone (`presence_incident_decide`, POST): Suspend (HR confirms: the key is suspended), Clear (the activity
 * was legitimate) or Lift (a suspension ends), always with a reason of 5 to 1,000 characters, the version seen and a
 * request ID. Never by the person it concerns. The server decides again; these rules only offer what it would take.
 *
 * Path table (one test per row in PresenceTest, named by its number):
 *
 * | #   | Part            | Valid row                                            | Invalid row / edge                                  |
 * |-----|-----------------|------------------------------------------------------|-----------------------------------------------------|
 * | PI1 | the list        | rows with name, user, state and version; why and day | a row without name, user, state or version, a day   |
 * |     |                 | read; an unknown state word allows nothing           | that is no date, no list: unreadable (null)         |
 * | PI2 | who may decide  | anyone the server lists it to, except the person     | the person it concerns: no decision at all          |
 * | PI3 | which decision  | Open: Suspend or Clear; Suspended: Lift              | Cleared, Lifted, unknown: none                      |
 * | PI4 | the reason      | 5 visible characters (N19: spaces, zero-width and     | 4 visible ("a b c" is 3, "ab\u200Bcd" is 4), 1,001, |
 * |     |                 | control characters do not count) to 1,000 after      | only spaces: not sent; the server's `reason_needed` |
 * |     |                 | trimming, counted as the server counts them (an      | says the same sentence                              |
 * |     |                 | emoji is one)                                        |                                                     |
 * | PI5 | what is sent    | name, decision, reason (trimmed), version, request_id| a decision the state does not allow: nothing        |
 * | PI6 | refusals        | each code of API.md its plain sentence               | an unknown code: the server's own words, or a fixed |
 * |     |                 |                                                      | sentence                                            |
 */

enum class IncidentState(val server: String?, val word: String, val tone: Tone) {
    OPEN("Open", "Open", Tone.CARE),
    SUSPENDED("Suspended", "Key suspended", Tone.WRONG),
    CLEARED("Cleared", "Cleared", Tone.GOOD),
    LIFTED("Lifted", "Suspension lifted", Tone.PLAIN),
    UNKNOWN(null, "Unknown", Tone.CARE);

    companion object {
        fun of(text: String?): IncidentState = entries.firstOrNull { it.server != null && it.server == text?.trim() } ?: UNKNOWN
    }
}

enum class IncidentDecision(val server: String, val button: String, val done: String) {
    SUSPEND("Suspend", "Suspend the key", "The key is suspended."),
    CLEAR("Clear", "Clear the incident", "Cleared. The rest of the day passes."),
    LIFT("Lift", "Lift the suspension", "The suspension is lifted. The key works again."),
}

data class Incident(
    val name: String,
    val user: String,
    /** The Employee ID. */
    val employee: String?,
    val site: String?,
    val day: LocalDate?,
    /** `absent` or `on_leave`, as the server says it. */
    val why: String?,
    val state: IncidentState,
    val decidedBy: String?,
    val reason: String?,
    val version: String,
    /** The person's name and the site's label, when the server sends them (`employee_name`, `site_label`). */
    val employeeName: String? = null,
    val siteLabel: String? = null,
) {
    /** Who it is about: the name, else the Employee ID; never the mail address. */
    val person: String get() = employeeName ?: employee ?: "Employee without an ID"

    val place: String? get() = siteLabel ?: site
}

object Presence {
    const val LIST = "erpnext_drive_integrations.custom_hr.api.presence_incidents"
    const val DECIDE = "erpnext_drive_integrations.custom_hr.api.presence_incident_decide"
    const val REASON_MIN = 5
    const val REASON_MAX = 1000

    private fun Map<String, Any?>.text(key: String): String? = when (val v = this[key]) {
        is String -> v.trim().takeIf { it.isNotEmpty() }
        else -> null
    }

    /** PI1: `presence_incidents`' rows; null when it cannot be read. */
    fun incidents(value: Any?): List<Incident>? {
        val list = value as? List<*> ?: return null
        return list.map { item ->
            val row = (item as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
            val day = row.text("day")?.let { Attendance.day(it) ?: return null }
            Incident(
                name = row.text("name") ?: return null,
                user = row.text("user") ?: return null,
                employee = row.text("employee"),
                site = row.text("site"),
                day = day,
                why = row.text("why"),
                state = row.text("state")?.let(IncidentState::of) ?: return null,
                decidedBy = row.text("decided_by"),
                reason = row.text("decision_reason"),
                version = row.text("version") ?: return null,
                employeeName = row.text("employee_name"),
                siteLabel = row.text("site_label"),
            )
        }
    }

    /** "Absent" or "On leave" (the server's word otherwise) and the incident's day: never "today", it may be an older one. */
    fun whyWords(incident: Incident): String {
        val word = when (val why = incident.why) {
            "absent" -> "Absent"
            "on_leave" -> "On leave"
            null -> "Away"
            else -> why
        }
        return word + incident.day?.let { " on ${Format.date(it)}" }.orEmpty()
    }

    /** PI2, PI3: what [me] may decide on [incident]; never the person it concerns. */
    fun decisions(incident: Incident, me: String?): List<IncidentDecision> = when {
        me == null || incident.user == me -> emptyList()
        incident.state == IncidentState.OPEN -> listOf(IncidentDecision.SUSPEND, IncidentDecision.CLEAR)
        incident.state == IncidentState.SUSPENDED -> listOf(IncidentDecision.LIFT)
        else -> emptyList()
    }

    /** The reader's own key, wherever a request is refused for it (`key_suspended`). */
    const val KEY_SUSPENDED = "Your sign-in key is suspended. HR will contact you." // the owner agreed, 8126980869; the MD's word is asked

    /** PI4: the one sentence for too short a reason, typed or refused by the server (`reason_needed`). */
    const val REASON_SHORT = "Give a reason of at least five characters, not counting spaces."

    /** PI4: how many visible characters [text] has: spaces, line breaks, zero-width and control characters do not count. */
    fun visible(text: String): Int = text.codePoints().filter { !Character.isWhitespace(it) && !Character.isSpaceChar(it) && Character.getType(it).let { t -> t != Character.CONTROL.toInt() && t != Character.FORMAT.toInt() } }.count().toInt()

    /** PI4: why the reason cannot go, or null. */
    fun reasonProblem(reason: String): String? = reason.trim().let {
        when {
            visible(it) < REASON_MIN -> REASON_SHORT
            it.codePointCount(0, it.length) > REASON_MAX -> "At most 1,000 characters."
            else -> null
        }
    }

    /** What the reason field keeps of what was typed: one character over the most, so the problem is said; never half an emoji. */
    fun limit(typed: String): String =
        if (typed.codePointCount(0, typed.length) <= REASON_MAX + 1) typed else typed.substring(0, typed.offsetByCodePoints(0, REASON_MAX + 1))

    /** The refusals after which the incident on screen is out of date: only reading the list again helps. */
    fun stale(code: String?): Boolean = code in setOf("changed", "decided", "not_found")

    /** PI5: the fields of one decision, or null when it may not be sent. */
    fun args(incident: Incident, decision: IncidentDecision, reason: String, me: String?, requestId: String): Map<String, String?>? {
        if (decision !in decisions(incident, me) || reasonProblem(reason) != null) return null
        return mapOf("name" to incident.name, "decision" to decision.server, "reason" to reason.trim(), "version" to incident.version, "request_id" to requestId)
    }

    /** One request ID per incident, version, decision and reason: a retry is the same request. */
    fun idKey(incident: Incident, decision: IncidentDecision, reason: String): String = listOf(incident.name, incident.version, decision.server, reason.trim()).joinToString("\n")

    /** PI6: the plain sentence for a refusal's code. */
    fun refusal(code: String?): String? = when (code) {
        "decision_invalid" -> "Choose Suspend, Clear or Lift."
        "reason_needed" -> REASON_SHORT
        "not_found" -> "This incident is no longer there. Refresh the list."
        "not_allowed" -> "Only HR decides this." // the server's own sentence (presence.py)
        "changed" -> "This incident changed after you opened it. Refresh before deciding."
        "decided" -> "This incident is already decided. Refresh the list."
        "signin_service_error" -> "The login service could not do it. Nothing was changed. Try again later."
        "phone_only" -> "Decide this on your key phone."
        "no_check_in" -> "Check in for today first, then decide."
        "away_today" -> "You are absent or on leave today, so you cannot decide this."
        "key_suspended" -> KEY_SUSPENDED
        "apple_pay_limit" -> "Decide this on your key phone."
        else -> Requests.sentence(code)
    }
}
