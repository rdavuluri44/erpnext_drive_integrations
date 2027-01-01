package com.example.erp.core

/*
 * A worker's face through the server (P155; #218 / p155/roles-and-switch API.md at 912e282). `face_sites` and
 * `face_people` give the workers the person may register and each one's state; `face_agreement` the agreement shown
 * (in English only: the MD, 1 December 2026); `face_enrol` registers the phone's straight-on frames with their face
 * points, the worker's ticked acceptance, the ticked identity check and a request ID (a resend is the same
 * registration); `face_reregistration_request` asks for a re-registration with a reason. Nobody removes a face (P159:
 * `face_withdraw` is refused `no_manual_removal`): a face goes when the employee leaves, and `face_people` lists it in
 * `removed[]` for 30 days. The site's project manager confirms on the server
 * (`face_registrations_pending`, `face_registration_decide`; their screen comes with the Inbox, a later piece). Plain
 * rules, free of Android.
 *
 * Path table (one test per row in FaceRegistrationTest, named by its number).
 *
 * | #   | Way in                                                        | Result                                                |
 * |-----|---------------------------------------------------------------|-------------------------------------------------------|
 * | R1  | a registration: 3 to 5 straight-on frames, each with its five | `face_enrol`: the photos, `points`, `straight_on`,    |
 * |     | points, the two ticks, the agreement's version, the live step | the consent, the live step, the request ID; fewer     |
 * |     | and a request ID                                              | than 3 frames is never sent (the server's minimum)    |
 * | R2  | the server took it                                            | "Sent. Waiting for the project manager." only with    |
 * |     |                                                               | `awaiting_confirmation`; otherwise "Registered."      |
 * | R3  | a rule refusal (4xx)                                          | its sentence (the app's by code, else the server's    |
 * |     |                                                               | readable words, else a fixed one); the ID is dropped  |
 * | R4  | no connection, 401, 409 `in_progress`, 5xx, an unreadable     | "try again" with the same request ID                  |
 * |     | answer                                                        |                                                       |
 * | R5  | `face_sites`, `face_people`                                   | the workers (name, state, may register); `waiting` is |
 * |     |                                                               | not registered yet                                    |
 * | R6  | the person signed in has no employee record                   | nobody is registered from this phone                  |
 * | R7  | the person's own face                                         | never on the list, never registered                   |
 * | R8  | a worker whose face was deleted, by anyone but HR or the admin| never: the server refuses (`hr_identity_check_needed`)|
 * |     |                                                               | and the screen says only HR or the admin may          |
 * | R9  | `face_registrations_pending`, `face_registration_decide`      | the PM's calls, read and built here for the Inbox;    |
 * |     |                                                               | `worker_has_no_site` has its sentence                 |
 * | R10 | consent                                                       | two ticks for one named worker: the agreement shown   |
 * |     |                                                               | (English) accepted, and the original ID document      |
 * |     |                                                               | checked; `identity_checked` only with its own tick    |
 * | R11 | re-registration asked (supervisor, engineer)                  | `face_reregistration_request` with a reason of 10 to  |
 * |     |                                                               | 300 characters and a request ID                       |
 * | R12 | removing a face (P159)                                        | no way in the app; `no_manual_removal` has its        |
 * |     |                                                               | sentence. `face_people` `face_event` (`replaced`) and |
 * |     |                                                               | `removed[]` (`employment_ended`) in plain words, date |
 * |     |                                                               | only                                                  |
 * | R13 | `face_off`: retired (#218 c27242c1, no face switch any more), | still understood: its plain sentence in place of the  |
 * |     | from an older server                                          | list, and no "Try again" (it would change nothing)    |
 * | R14 | a project manager anywhere (G1): 403 `not_allowed`            | the server's own sentence ("A project manager approves|
 * |     |                                                               | and does not mark attendance or register faces, ...") |
 * | R15 | `face_part_not_granted`, `engine_off`                         | their plain sentences (`Attendance`)                  |
 * | R16 | the PM's list (piece 2a, Faces to check): `kind`,             | each kind in words; `replaces_a_face` and a re-       |
 * |     | `replaces_a_face`, `request_reason`, `registered_at`,         | registration's reason said; `may_decide` false or     |
 * |     | `may_decide`                                                  | missing: no buttons; a row without `employee`, a time |
 * |     |                                                               | or a yes/no that is not one: the list unreadable; an  |
 * |     |                                                               | unknown kind: no words (never guessed)                |
 * | R17 | the decision's reason (Reject) and its refusals               | Reject needs 1 to 500 characters (none, 501: not sent);|
 * |     |                                                               | every code of `face_registration_decide` its sentence |
 */

/** The agreement shown before a registration: its [version] and its English [text]. */
data class Agreement(val version: String, val text: String)

/**
 * One worker of `face_people`. [mayEnrol]: the person may register this face. [event]: P159 `face_event`, `replaced`
 * (a confirmed re-registration replaced the face) or `removed` (one of `removed[]`: the worker left), on [eventOn].
 */
data class FacePerson(val employee: String, val name: String?, val face: WorkerFace, val mayEnrol: Boolean, val event: String? = null, val eventOn: java.time.LocalDate? = null, val site: String? = null)

/** One straight-on frame for `face_enrol`: the photo and its five points `[x, y]` in the photo's pixels. */
data class EnrolShot(val photo: String, val points: List<Pair<Double, Double>>)

/** The server's answer to a face call that saves (`face_enrol`, `face_reregistration_request`). */
sealed interface Enrolled {
    /** Taken. [waiting]: `awaiting_confirmation` (the project manager confirms it). */
    /** [otherTeam]: 5.9 (ead47fb), asked for a worker of another team of one's department; flagged for the PM. */
    data class Done(val waiting: Boolean, val kind: String?, val otherTeam: Boolean = false) : Enrolled

    /** A rule refusal: final for this request, its ID is dropped. */
    data class Refused(val code: String?, val sentence: String) : Enrolled

    /** Nothing final came back: try again with the same request ID. */
    data class TryAgain(val sentence: String) : Enrolled
}

/**
 * `face_people` for the person's sites: the workers, or null when not readable; [off]: an older server's `face_off`;
 * [unread]: why there is no list (null: it was read, or its answer could not be understood).
 */
data class People(val list: List<FacePerson>?, val off: Boolean = false, val unread: Unread? = null)

/**
 * A reading that failed (the faces page, an approval's whole document): [why], and [retry]: for the connection or a server failure, so read again by
 * itself (b42, Recovery R13), never a refusal.
 */
data class Unread(val why: Why, val retry: Boolean) {
    /**
     * What the faces page says: [what] didn't load, and why. Only no connection asks to check it; another failure says that
     * the app tries while it does ([offline]: without a network it tries nothing), and nothing more once its tries slowed
     * down ([slow]) or it was asked to wait and tries nothing: "Try again" shows then.
     */
    fun sentence(what: String, slow: Boolean = false, offline: Boolean = false): String = when {
        why == Why.NO_CONNECTION || (retry && offline) -> "$what Check your connection."
        slow || (!retry && why == Why.SLOW_DOWN) -> what
        !retry -> "$what ${why.sentence}"
        else -> "$what Trying..."
    }

    companion object {
        /** An answer came that could not be understood. */
        val ANSWER = Unread(Why.UNREADABLE, retry = false)
    }
}

/** A face save that got no final answer: sent again exactly, under its own request ID, only by "Send again" (R4). */
data class Unanswered(val method: String, val employee: String, val args: Map<String, String?>)

/**
 * One waiting registration for the project manager (`face_registrations_pending`). [registeredBy] is a user ID: never
 * shown. [kind]: `first`, `second`, `look_alike`, `reregistration`, `after_deletion`, `model_change`. S4 (NP-8, NM-1):
 * [registeredByShown] and [requestedByShown], who registered it and who asked for a re-registration, as shown
 * ("Meena (HR Exec)", [Format.person]), or null.
 */
data class WaitingRegistration(
    val employee: String, val employeeName: String?, val site: String?, val registeredBy: String?, val version: String?, val mayDecide: Boolean,
    val registeredAt: java.time.LocalDateTime? = null, val kind: String? = null, val replacesAFace: Boolean = false, val requestReason: String? = null,
    val registeredByShown: String? = null, val requestedByShown: String? = null,
    /** P290: the site's name (`site_label`), for someone who is no member of it (the HR Head); never the site's ID. */
    val siteLabel: String? = null,
)

object FaceRegistration {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val SITES = API + "face_sites"
    const val PEOPLE = API + "face_people"
    const val AGREEMENT = API + "face_agreement"
    const val ENROL = API + "face_enrol"
    const val REREGISTRATION = "erpnext_drive_integrations.custom_hr.face_api.face_reregistration_request"
    const val PENDING = API + "face_registrations_pending"
    const val DECIDE = API + "face_registration_decide"

    /** The server's `minimum_angles` (default 3) and the phone's five straight-on frames. */
    const val FEWEST_SHOTS = 3
    const val MOST_SHOTS = 5

    /** The agreement is shown and sent in English only (the MD, 1 December 2026). */
    const val LANGUAGE = "English"

    const val NEEDS_SERVER = "Registration needs a connection. Try again with signal."
    const val SENT = "Sent. Waiting for the project manager."
    const val REGISTERED = "Registered."
    const val OWN_FACE = "You cannot register your own face. HR registers it."
    const val AFTER_DELETION = "This worker's face was deleted. Only HR or the admin can register it again."
    const val NO_AGREEMENT = "Agreement didn't load."
    const val NO_WORKERS = "Workers didn't load."
    const val NO_AGREEMENT_TEXT = "The face agreement's text is not in the company system yet. Ask your admin."
    const val TOO_FEW = "Not enough straight-on photos were taken. Take it again."
    /** R13: `face_off` is retired (no face switch since #218 c27242c1); an older server's answer still reads plainly. */
    const val FACE_OFF = "The company system refused face work with an old answer. Ask your admin to update the company system."

    /** The one name of a save of [method] for [employee], on every path (first send, "Send again"). */
    fun key(method: String, employee: String): String = "$method|$employee"
    const val ACCEPTED_TICK = "The worker accepted the agreement shown above."
    const val ID_TICK = "I checked the original ID document."

    private fun quote(text: String) = Attendance.json(mapOf("x" to text)).removePrefix("{\"x\":").removeSuffix("}")
    private fun number(v: Double) = java.math.BigDecimal.valueOf(v).setScale(1, java.math.RoundingMode.HALF_UP).toPlainString()

    /**
     * R1, R10: `face_enrol`'s arguments, or null when they may not be sent: fewer than [FEWEST_SHOTS] frames, a frame
     * without its five points, or a tick missing.
     */
    fun enrolArgs(employee: String, shots: List<EnrolShot>, agreement: Agreement, accepted: Boolean, idChecked: Boolean, requestId: String, liveActions: List<String>, passed: Boolean): Map<String, String?>? {
        val sent = shots.take(MOST_SHOTS)
        if (!accepted || !idChecked || sent.size < FEWEST_SHOTS || sent.any { it.points.size != 5 }) return null
        return mapOf(
            "employee" to employee,
            "photos" to sent.joinToString(",", "[", "]") { quote(it.photo) },
            "points" to sent.joinToString(",", "[", "]") { s -> s.points.joinToString(",", "[", "]") { (x, y) -> "[${number(x)},${number(y)}]" } },
            "straight_on" to "true",
            "consent" to "{\"accepted\":true,\"identity_checked\":true,\"agreement_version\":${quote(agreement.version)},\"language\":${quote(LANGUAGE)}}",
            "live_step" to liveActions.take(3).takeIf { it.isNotEmpty() }?.let { a -> "{\"challenge\":[" + a.joinToString(",") { quote(it) } + "],\"passed\":$passed}" },
            "request_id" to requestId,
        ).filterValues { it != null }
    }

    /** R11. Null when the reason is not 10 to 300 characters. */
    fun reregistrationArgs(employee: String, reason: String, requestId: String): Map<String, String?>? =
        reason.trim().takeIf { it.length in 10..300 }?.let { mapOf("employee" to employee, "reason" to it, "request_id" to requestId) }

    /** R2-R4: the answer of a face call that saves. */
    fun answered(reply: Reply): Enrolled {
        if (reply is Reply.Unsafe) return Enrolled.TryAgain(reply.sentence)
        if (reply !is Reply.Answer) return Enrolled.TryAgain(NEEDS_SERVER)
        val s = reply.status
        return when {
            s in 200..299 -> if (reply.fields.isEmpty()) Enrolled.TryAgain("The answer could not be read. Try again: it is the same request.")
                else Enrolled.Done(reply.fields["awaiting_confirmation"]?.lowercase() in setOf("true", "1"), reply.fields["kind"], reply.fields["other_team"]?.lowercase() in setOf("true", "1"))
            s == 401 || s in 300..399 -> Enrolled.TryAgain("You are signed out. Sign in again, then try again: it is the same request.")
            s == 409 -> Enrolled.TryAgain("The company system is still working on it. Try again in a moment: it is the same request.")
            s >= 500 -> Enrolled.TryAgain("The company system has a problem right now. Nothing was saved twice. Try again in a few minutes.")
            else -> Enrolled.Refused(reply.fields["code"], refusal(reply.fields["code"], reply.message))
        }
    }

    /** R2: what the screen says after a registration was taken. */
    fun sentence(done: Enrolled.Done): String = when {
        // 6fb435cb (owner's decision 8): registered again after a face model change, not confirmed as the same person.
        done.waiting && done.kind == "model_change" -> "Sent. The face model changed, so the project manager confirms this face first."
        done.waiting -> SENT
        else -> REGISTERED
    }

    /** The sentence of a refused face call: the app's own where it knows the code, else the server's readable words. */
    fun refusal(code: String?, server: String?): String = when (code) {
        // R14: the server's own words first (G1's sentence for a project manager, "Only HR or the admin ..." for a removal).
        "not_allowed" -> readable(server) ?: "You may not do this for this face. Ask HR."
        "hr_identity_check_needed" -> AFTER_DELETION
        "agreement_not_accepted" -> "The worker's acceptance of the agreement is needed first."
        // Drift check, 2 Dec (agreement version 4): the worker accepted an older version.
        "agreement_outdated" -> AGREEMENT_CHANGED
        "identity_not_checked" -> "The original ID document must be checked first."
        "angles_missing" -> "The company system asks for more photos than this phone takes. Ask your admin."
        "face_off" -> FACE_OFF
        "face_part_not_granted" -> Attendance.NO_FACE_PART
        "engine_off" -> Attendance.ENGINE_OFF
        "worker_has_no_site" -> "This worker has no site yet. Ask your admin to assign one."
        // M2: the server's own sentence carries the counts (how many failed checks or hand marks are still needed).
        "reregistration_not_open" -> readable(server) ?: "Re-registration is not open for this worker yet."
        "employment_not_ended" -> "This worker's employment has not ended."
        "employee_inactive" -> "This worker is no longer active."
        // R12 (P159): nobody removes a face; it goes when the employee leaves.
        "no_manual_removal" -> "A face cannot be removed by hand. It goes when the worker leaves the company."
        // S3 (3da0443): a re-registration needs a registered face.
        "not_registered" -> "This worker has no registered face, so there is nothing to register again. HR registers the face first."
        // P157: the request ID itself (Requests, Q2 to Q5). A refusal is final here, so the next try has a new ID.
        else -> Requests.sentence(code) ?: readable(server) ?: "The company system did not accept this."
    }

    /** `agreement_outdated`: the screen loads the current agreement again and the worker accepts it anew. */
    fun agreementChanged(code: String?): Boolean = code == "agreement_outdated"

    const val AGREEMENT_CHANGED = "The agreement has changed. Show the worker the new agreement and ask them to accept it again, then take the face again."

    /** `face_agreement` (as plain values, `texts` already an object): its version and English text, or null. */
    fun agreement(fields: Map<String, Any?>?): Agreement? {
        val version = fields?.get("version")?.toString()?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        val text = (fields["texts"] as? Map<*, *>)?.get(LANGUAGE)?.toString()?.trim().orEmpty()
        return Agreement(version, text)
    }

    /** R5: `face_sites`'s `sites[]` (plain values) as their names. */
    fun sites(sites: Any?): List<String>? = (sites as? List<*>)?.mapNotNull { (it as? Map<*, *>)?.get("name") as? String }

    /** R5, R7: `face_people`'s `workers[]` (plain values); never [me]. Null when the answer is not readable. */
    fun people(workers: Any?, me: String? = null): List<FacePerson>? {
        val list = workers as? List<*> ?: return null
        return list.mapNotNull { it as? Map<*, *> }.mapNotNull { w ->
            val employee = w["employee"] as? String ?: return@mapNotNull null
            if (me != null && employee.trim().equals(me.trim(), ignoreCase = true)) return@mapNotNull null
            FacePerson(employee, w["employee_name"] as? String, FacePicks.workerFace(w["face_state"] as? String), w["may_enrol"] == true,
                (w["face_event"] as? String)?.takeIf { it == REPLACED }, eventOn(w), w["site"] as? String)
        }
    }

    /** R12 (P159): `face_people`'s `removed[]`: the workers who left, their face removed; none when it is not sent. */
    fun removed(rows: Any?, me: String? = null): List<FacePerson> = (rows as? List<*>).orEmpty().mapNotNull { it as? Map<*, *> }.mapNotNull { w ->
        val employee = (w["employee"] as? String)?.takeIf { w["face_event"] == REMOVED } ?: return@mapNotNull null
        if (me != null && employee.trim().equals(me.trim(), ignoreCase = true)) return@mapNotNull null
        FacePerson(employee, w["employee_name"] as? String, WorkerFace.NOT_REGISTERED, mayEnrol = false, event = REMOVED, eventOn = eventOn(w), site = w["site"] as? String)
    }

    private fun eventOn(w: Map<*, *>) = (w["face_event_at"] as? String)?.let { Attendance.time(it)?.toLocalDate() ?: Attendance.day(it) }

    /** 3 (second review): what a re-registration request says once the server took it. */
    const val REREGISTRATION_ASKED = "Re-registration asked. The project manager is told; HR then registers the face again."

    /** 5.9: asked for a worker of another team of one's department: the server tells the project manager separately. */
    const val REREGISTRATION_ASKED_OTHER_TEAM = "Re-registration asked for a worker of another team. The project manager is told; HR then registers the face again."

    const val REPLACED = "replaced"
    const val REMOVED = "removed"

    /** R12: a worker's face state in words, with what happened to the face (date only, never a reason beyond the code). */
    fun stateWords(person: FacePerson): String {
        val on = person.eventOn?.let { " on ${Format.date(it)}" }.orEmpty()
        return when {
            person.event == REMOVED -> "face removed$on: the worker left the company"
            person.face == WorkerFace.REGISTERED && person.event == REPLACED -> "face replaced$on"
            person.face == WorkerFace.REGISTERED -> "registered"
            person.face == WorkerFace.WAITING_FOR_PM -> FacePicks.WAITING_FOR_PM_WORDS
            else -> "not registered"
        }
    }

    /**
     * R6-R8: why [employee] cannot be registered by [me] now, or null. [deletedBefore]: their face was deleted. [me]
     * null: the HR Head or the admin without an Employee record (P158) registers through the server, which refuses
     * one's own face itself.
     */
    fun blocked(me: String?, employee: String, deletedBefore: Boolean, hrOrAdmin: Boolean): String? = when {
        !me.isNullOrBlank() && me.trim().equals(employee.trim(), ignoreCase = true) -> OWN_FACE
        deletedBefore && !hrOrAdmin -> AFTER_DELETION
        else -> null
    }

    /** R9, R16: `face_registrations_pending`'s `registrations[]` (plain values); null when a row cannot be read. */
    fun pending(registrations: Any?): List<WaitingRegistration>? = (registrations as? List<*>)?.map { item ->
        val r = item as? Map<*, *> ?: return null
        val at = r["registered_at"] as? String
        WaitingRegistration(
            r["employee"] as? String ?: return null, r["employee_name"] as? String, r["site"] as? String, r["registered_by"] as? String, r["version"]?.toString(),
            yesNo(r["may_decide"]) ?: return null,
            registeredAt = at?.let { Attendance.time(it) ?: return null }, kind = r["kind"] as? String, replacesAFace = yesNo(r["replaces_a_face"]) ?: return null,
            requestReason = (r["request_reason"] as? String)?.trim()?.takeIf { it.isNotEmpty() },
            registeredByShown = Format.person(r, "registered_by") { return null }, requestedByShown = Format.person(r, "requested_by") { return null },
            siteLabel = r["site_label"]?.let { it as? String ?: return null }?.trim()?.takeIf { it.isNotEmpty() },
        )
    }

    /** S4: when and by whom it was registered, "Registered by Meena (HR Exec), 03-Dec 18:04."; null when neither is known. */
    fun registeredWords(r: WaitingRegistration): String? {
        val at = r.registeredAt?.let(Format::dayTime)
        return when {
            r.registeredByShown != null -> "Registered by ${r.registeredByShown}" + (at?.let { ", $it" } ?: "") + "."
            at != null -> "Registered $at."
            else -> null
        }
    }

    /** S4: who asked for a re-registration, "New photo asked for by Ravi (Project Manager)."; null when not named. */
    fun requestedWords(r: WaitingRegistration): String? = r.requestedByShown?.let { "New photo asked for by $it." }

    /** R16: a waiting registration's kind in words; an unknown kind: none (never guessed). */
    fun kindWords(kind: String?): String? = when (kind) {
        "first" -> "First registration"
        "second" -> "Second registration"
        "look_alike" -> "Looks like another worker; registered with an override"
        "reregistration" -> "Registered again"
        "after_deletion" -> "Registered again after it was removed"
        "model_change" -> "Registered again after the face system changed; the old face could not be matched"
        else -> null
    }

    const val REPLACES = "Confirming replaces the face in use now."
    const val CONFIRMED = "Confirmed. The face is in use."
    const val REJECTED = "Rejected. The face was removed; the person who registered it is told."
    const val REASON_MAX = 500

    /** R17: why a Reject reason cannot go, or null (Confirm needs none). Counted as characters a person sees (an emoji is one). */
    fun reasonProblem(reason: String): String? = reason.trim().let {
        when {
            it.isEmpty() -> "Write why you reject it."
            it.codePointCount(0, it.length) > REASON_MAX -> "At most 500 characters."
            else -> null
        }
    }

    /** R9, R17: `face_registration_decide`: Confirm, or Reject with a reason (needed, at most 500 characters); null when it may not go. */
    fun decideArgs(employee: String, confirm: Boolean, reason: String?, version: String?, requestId: String): Map<String, String?>? {
        if (!confirm && reasonProblem(reason.orEmpty()) != null) return null
        return mapOf(
            "employee" to employee, "decision" to if (confirm) "Confirm" else "Reject",
            "reason" to reason?.trim()?.takeIf { !confirm }, "version" to version, "request_id" to requestId,
        ).filterValues { it != null }
    }

    /** R17: the sentence of a refused decision. `not_registered` here means nothing waits any more (decided meanwhile). */
    fun decideRefusal(code: String?, server: String?): String = when (code) {
        "not_allowed" -> "Only the project manager of this worker's site decides this, and not the person who registered the face."
        "changed" -> CHANGED
        "not_registered", "not_found", "decided", "already_decided" -> "This registration no longer waits. The list has been read again."
        "reason_needed" -> "Write why you reject it."
        "decision_invalid" -> "Choose Confirm or Reject."
        else -> Presence.refusal(code)?.takeIf { code in KEY_PHONE } ?: refusal(code, server)
    }

    /** Both PM screens: the key phone's guard (`presence.guard`) answers these, with Presence's sentences. */
    val KEY_PHONE = setOf("phone_only", "no_check_in", "away_today", "key_suspended")

    const val CHANGED = "This changed after you opened it. It has been read again."

    /** P290: the person opening it registered this face (the HR Head, for a site's only project manager): someone else registers it again. */
    const val OWN_REGISTRATION = "Another HR person must register this face again so that you can confirm it."
    const val NOT_YOURS = "You cannot decide this one."

    /** Why [r] has no buttons for [me]: the face they registered themself, or not theirs to decide. */
    fun cannotDecide(r: WaitingRegistration, me: String?): String =
        if (me != null && r.registeredBy == me) OWN_REGISTRATION else NOT_YOURS
}

/**
 * P290 (owner, 17 December 2026): HR's list of every new face registration (`face_registrations_list`, HR Manager and
 * HR User only; the server decides who sees which site): who, when, registered by whom, the closest score against
 * another person's face (only the number), and the state. Read live, a page at a time, as rows of People in HR.
 *
 * | #   | Way in                                                  | Result                                                    |
 * |-----|---------------------------------------------------------|-----------------------------------------------------------|
 * | N1  | a server with the call: this contract, or one newer than| the list is offered; a known older contract: not offered  |
 * |     | any this app knows                                      |                                                           |
 * | N2  | a row: `employee`, `registered_at`, `state`,            | the name (else the ID), the state with its mark and words,|
 * |     | `site_label`                                            | the site's name (never its ID), who registered it and when|
 * |     |                                                         | who decided it and when                                   |
 * | N3  | `state` waiting, confirmed, rejected, stopped; another  | each its mark and words; another word: "state not known", |
 * |     |                                                         | never guessed                                             |
 * | N4  | `closest_other_score` a number, null, or anything else  | four decimals, as the server rounds it (exact, no floating|
 * |     |                                                         | point); null: "No other face to compare"; anything else:  |
 * |     |                                                         | the page unreadable                                       |
 * | N5  | a row without `employee` or a time that is no time, a   | the whole page unreadable (fail closed), never a part     |
 * |     | name field that is not text, `more` not yes or no       |                                                           |
 */
object NewFaces {
    const val LIST = "erpnext_drive_integrations.custom_hr.api.face_registrations_list"

    /** N1: the contracts with the call: P290's (17 Dec 2026, on the owner's main 462bbf62); 272004e00d84, P288 on his main b3d1db70 (20 Dec 2026); P310 merged with his mains 2f9786dc (6fb98e0d2abf) 83b6feab (274a0b14753c) and 399fd2dd (3318ed07602a). */
    val CONTRACTS = setOf("d594da4ad1f9", "272004e00d84", "16a549d1e82a", "020a21ee72f5", "cd5d3d2ab7ee", "8e95269e8bd6", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "21a43dea1f24", "602210afa813", "0481f82df58f", "e47a0cfbdc69", "bf3c7d35401e", "79986fef5eff", "4bddd07f33ff")

    fun server(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CONTRACTS

    fun args(start: Int): Map<String, String?> = mapOf("start" to start.toString(), "limit" to DocLists.PAGE.toString())

    /** N3: the state's mark and words. */
    fun stateWords(state: String?): String = when (state) {
        "waiting" -> "◷ Waiting for the project manager"
        "confirmed" -> "✓ Confirmed"
        "rejected" -> "✗ Rejected"
        "stopped" -> "■ Stopped: registered again, or the person left"
        else -> "? State not known to this app"
    }

    /** N4: the closest score in words; null when the value is damaged. */
    fun scoreWords(score: Any?): String? = when (score) {
        null -> "No other face to compare"
        is Number, is String -> score.toString().toBigDecimalOrNull()?.let { "Closest other face: " + it.setScale(4, java.math.RoundingMode.HALF_UP).toPlainString() }
        else -> null
    }

    /** N2, N5: one row; null when damaged. */
    fun row(r: Map<*, *>): ListRow? {
        val employee = (r["employee"] as? String)?.takeIf { it.isNotBlank() } ?: return null
        val at = Attendance.time(r["registered_at"] as? String ?: return null) ?: return null
        val decidedAt = (r["decided_at"] as? String)?.let { Attendance.time(it) ?: return null }
        val by = Format.person(r, "registered_by") { return null }
        val decider = Format.person(r, "decided_by") { return null }
        val name = r["employee_name"]?.let { it as? String ?: return null }?.trim()?.takeIf { it.isNotEmpty() }
        // The site's name (`site_label`); its ID is a hash nobody reads, so a row without a name says no site.
        val site = r["site_label"]?.let { it as? String ?: return null }?.trim()?.takeIf { it.isNotEmpty() }
        val decided = if (decidedAt != null) listOfNotNull("Decided", decider?.let { "by $it" }, Format.dayTime(decidedAt)).joinToString(" ") else null
        val line = listOfNotNull(
            stateWords(r["state"] as? String),
            site?.let { "Site: $it" },
            "Registered" + (by?.let { " by $it" } ?: "") + ", " + Format.dayTime(at),
            decided,
            scoreWords(r["closest_other_score"]) ?: return null,
        ).joinToString(" · ")
        return ListRow(employee, name ?: employee, line)
    }

    /** N5: `registrations` (plain values) and `more`; null when anything cannot be read. */
    fun page(registrations: Any?, more: Any?): ListPage? {
        val rows = (registrations as? List<*>)?.map { (it as? Map<*, *>)?.let(::row) ?: return null } ?: return null
        return ListPage(rows, yesNo(more) ?: return null)
    }
}
