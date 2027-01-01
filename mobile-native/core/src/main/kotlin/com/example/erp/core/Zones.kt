package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDateTime

/*
 * Site zones on the phone (P215, our server PR S8, API.md "Site zones"; b86). A site may have several zones, each a
 * walked shape or a circle; a check-in inside any approved zone is at the site. The admin sets per site who approves
 * a zone, what happens to a check-in outside every zone, and how far a zone may lie from the site (the MD's rule: every
 * admin action also on the phone). The zone approver approves, declines or stops using a zone; the admin or the site's
 * project manager adds a circle; the admin invites someone to walk a site. These rules only read the server's answers
 * and build what is sent: the server decides again on every call, and behaviour follows its fields and codes, never
 * its sentences.
 *
 * Path table (one test per row in ZonesTest, named by its number):
 *
 * | #   | Part                  | Valid row                                                     | Invalid row / edge                                 |
 * |-----|-----------------------|---------------------------------------------------------------|----------------------------------------------------|
 * | Z1  | `zones`' answer       | rows with name, zone_label, shape, status; the three settings; | no list, a row without name, label or status, a   |
 * |     |                       | may_decide, max_zones; names as "Name (Role)"                  | number or flag that is none: unreadable            |
 * | Z2  | a zone's state        | Proposed, Approved, Rejected, Retired: words and tone         | another word: "State not known", no button         |
 * | Z3  | a zone's steps        | may_decide: Proposed: Approve, Decline, Stop using; Approved: | not may_decide, Rejected, Retired, unknown: none   |
 * |     |                       | Stop using                                                    |                                                    |
 * | Z4  | the settings in words | approver, outside rule, km                                    | an unknown value: "Not known"                      |
 * | Z5  | settings to send      | only what changed; km 1 to 200 (a point for decimals)         | nothing changed, km not a number or outside: none  |
 * | Z6  | a circle to send      | name 1 to 60 (spaces joined), latitude, longitude, radius     | otherwise not sent, its problem in words           |
 * | Z7  | refusals              | each code of API.md its sentence                              | an unknown code: null (the saver's own sentence)   |
 * | Z8  | the invitations       | rows with name, site, who to, until when                      | no list, a row without name or time: unreadable    |
 * | Z9  | the people search     | 2 letters or more after trimming; rows user, name, role; more | shorter: not sent; a damaged row: unreadable       |
 * | Z10 | a step's words        | what the fingerprint signs; the answer's state in words       | an answer without a state: "could not be read"     |
 * | Z13 | a step's reason (S8   | approve, decline, stop using, settings: `reason` 5 to 1,000   | shorter, longer or blank: not sent, its problem in |
 * |     | owner review, P172)   | (Presence's count), trimmed; a circle's reason optional       | words; a circle's reason typed but too short: not  |
 * |     |                       | (with it a decider's zone is in use at once)                  | sent; the key-phone codes in Presence's words      |
 * | Z14 | one fingerprint for a | [ZoneApproval]: name, reason and time once, for the question, | `approve_signed` missing or not true: the plain    |
 * |     | new zone and its      | the signature and what is sent; the question names the zone,  | signature, never an approval's                     |
 * |     | approval (#225)       | the site, the area, that it approves, the time, the reason    |                                                    |
 * | Z15 | a new zone only saved | Proposed and `may_decide` true (a drawing, a zone walk):      | false or missing, or a circle: today's words       |
 * |     | (#225)                | [Zones.APPROVE_IT]                                            |                                                    |
 */

enum class ZoneState(val server: String?, val word: String, val tone: Tone) {
    PROPOSED("Proposed", "Waiting for approval", Tone.WAITING),
    APPROVED("Approved", "In use", Tone.GOOD),
    REJECTED("Rejected", "Declined", Tone.WRONG),
    RETIRED("Retired", "No longer used", Tone.PLAIN),
    UNKNOWN(null, "State not known. Read the list again.", Tone.CARE),
    ;

    companion object {
        fun of(value: String?): ZoneState = entries.firstOrNull { it.server != null && it.server == value } ?: UNKNOWN
    }
}

/** Who approves a new zone of the site (`zone_approver`). */
enum class ZoneApprover(val server: String, val word: String) {
    PROJECT_MANAGER("project_manager", "Project manager"),
    ADMIN("admin", "Admin"),
    ;

    companion object {
        fun of(value: String?): ZoneApprover? = entries.firstOrNull { it.server == value }
    }
}

/** What happens to a check-in outside every zone (`outside_zones`). */
enum class OutsideRule(val server: String, val word: String) {
    REVIEW("review", "Keep for review"),
    REFUSE("refuse", "Refuse"),
    ;

    companion object {
        fun of(value: String?): OutsideRule? = entries.firstOrNull { it.server == value }
    }
}

/** One zone of `zones`. [proposedBy] and [decidedBy] are names to show, never user IDs. */
data class Zone(
    val name: String,
    val label: String,
    val circle: Boolean,
    val state: ZoneState,
    val radiusM: BigDecimal?,
    val areaM2: BigDecimal?,
    val points: Int,
    val proposedBy: String?,
    val proposedOn: LocalDateTime?,
    val decidedBy: String?,
    val decidedOn: LocalDateTime?,
    /** F15 (b144): a drawn zone's on-site line (confirmed, words); null: not drawn, or the server does not say. */
    val onSite: Pair<Boolean, String>? = null,
    /** b144: the server says the zone was drawn on the map (`source` `drawn`). */
    val drawn: Boolean = false,
)

/** The site's three settings; null: a value this app does not know. */
data class ZoneSettings(val approver: ZoneApprover?, val outside: OutsideRule?, val maxKm: BigDecimal?)

/** [walked]: the site has a walked boundary (`main_boundary`), which counts as one approved zone. */
data class SiteZones(val site: String, val zones: List<Zone>, val settings: ZoneSettings, val mayDecide: Boolean, val maxZones: Int?, val walked: Boolean = false, val approveSigned: Boolean = false)

/**
 * Z14 (owner, 24 December 2026, #225): what one fingerprint signs beside a drawn or walked new zone, so that it approves
 * the zone too: its name and the typed reason as they are sent, and when. Taken once, before the question, and used for
 * the question, the signature and what is sent. Its own first line on the key (`Purpose.DRAWN_ZONE_APPROVE`,
 * `BOUNDARY_APPROVE`) makes it an approval; the server checks every field and the time again.
 */
data class ZoneApproval(private val name: String, private val why: String, private val atMs: Long, private val zone: java.time.ZoneId, private val clockOffsetS: Long?) {
    val label: String = Zones.label(name)
    val reason: String = why.trim()

    /** The signed fields, after the drawing's or the walk's own; the time as in a signed decision (SD2). */
    val fields: Map<String, Any?>
        get() = mapOf("label" to label, "reason" to reason, "signed_at" to SignedDecision.signedAt(atMs, zone)) + (clockOffsetS?.let { mapOf("clock_offset_s" to it) } ?: emptyMap())

    /** The question at the fingerprint: the name, the site, the area, that it approves, the time, the whole reason last. */
    fun question(siteLabel: String, areaM2: Double): String {
        val at = java.time.Instant.ofEpochMilli(atMs).atZone(zone).toLocalDateTime()
        return "Zone \"$label\" at $siteLabel\nArea: ${FenceShape.areaWords(areaM2)}\nYou approve it now.\nTime: ${Format.date(at.toLocalDate())}, ${Format.time(at)}\nWhy: $reason"
    }
}

/** A zone step of the approver. [decision] is what `decide_zone` takes; Stop using is `retire_zone`. */
enum class ZoneStep(val button: String, val decision: String?) {
    APPROVE("Approve", "approve"),
    DECLINE("Decline", "reject"),
    RETIRE("Stop using", null),
}

/** One open walk invitation; [to] the person's name to show. */
data class WalkInvitation(val name: String, val site: String, val siteLabel: String, val to: String, val by: String?, val until: LocalDateTime)

/** One person of the search; [user] is what the invitation takes and is never shown. */
data class Invitee(val user: String, val shown: String)

data class PeopleFound(val people: List<Invitee>, val more: Boolean)

object Zones {
    private const val API = "erpnext_drive_integrations.custom_hr.site_zones."
    const val ZONES = API + "zones"
    const val SETTINGS = API + "zone_settings"
    const val CIRCLE = API + "propose_circle"
    const val DECIDE = API + "decide_zone"
    const val RETIRE = API + "retire_zone"
    const val INVITATIONS = API + "invitations"
    const val PEOPLE = API + "people"
    private const val WALK = "erpnext_drive_integrations.custom_hr.site_boundary_service."
    const val INVITE = WALK + "issue_token"
    const val CANCEL_INVITE = WALK + "cancel_token"

    /** The server's limits (API.md; site_zones.py). */
    const val LABEL_MAX = 60
    const val QUERY_MIN = 2
    val KM_MIN = BigDecimal.ONE
    val KM_MAX = BigDecimal(200)

    const val NOT_KNOWN = "Not known"
    const val WALKED = "The walked boundary of the site counts as one zone in use."
    const val NONE_YET = "No zones yet. Until there is one, a check-in is measured from the site's point."
    const val UNREADABLE = "The zones came back damaged, so they are not shown. Nothing was changed."
    const val NOT_TOLD = "No answer came, so the app cannot tell whether it was saved. Read the list again before you do it again."
    const val NOT_SENT = "Nothing was sent. Try again when there is signal."

    /** P216 (`client_revoked`): the form stays; nothing was done. Zone steps are never sent again by themselves. */
    const val PAUSED = "Nothing was sent. " + SignIn.PAUSED

    // ---- Reading.

    /** A strict reader of one nested row: a field present but of the wrong kind makes the row damaged. */
    private class Row(private val row: Map<*, *>) {
        var bad = false
        fun text(key: String): String? = when (val v = row[key]) {
            null -> null
            is String -> v.trim().takeIf { it.isNotEmpty() }
            else -> null.also { bad = true }
        }
        fun number(key: String): BigDecimal? = when (val v = row[key]) {
            null -> null
            is Number -> v.toString().toBigDecimalOrNull().also { if (it == null) bad = true }
            is String -> v.trim().takeIf { it.isNotEmpty() }?.let { s -> s.toBigDecimalOrNull().also { if (it == null) bad = true } }
            else -> null.also { bad = true }
        }
        fun time(key: String): LocalDateTime? = text(key)?.let { Attendance.time(it) ?: null.also { bad = true } }
        fun person(field: String): String? = Format.person(row, field) { bad = true; return null }
        fun list(key: String): List<*>? = when (val v = row[key]) {
            null -> null
            is List<*> -> v
            else -> null.also { bad = true }
        }
    }

    private fun flag(value: String?): Boolean? = when (value?.trim()?.lowercase()) {
        "true", "1" -> true
        "false", "0", null, "" -> false
        else -> null
    }

    /** Z1, Z2: `zones`' answer ([fields] as text, [zones] and [main] the nested lists); null when anything cannot be read. */
    fun site(fields: Map<String, String?>, zones: Any?, main: Any? = null): SiteZones? {
        if (main != null && main !is List<*>) return null
        val site = fields["site"]?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        val rows = (zones as? List<*>)?.map { r ->
            val row = Row(r as? Map<*, *> ?: return null)
            val zone = Zone(
                row.text("name") ?: return null, row.text("zone_label") ?: return null, row.text("shape") == "Circle",
                ZoneState.of(row.text("status") ?: return null), row.number("radius_m"), row.number("area_m2"), row.list("points")?.size ?: 0,
                row.person("proposed_by"), row.time("proposed_on"), row.person("decided_by"), row.time("decided_on"),
                DrawnFence.onSite(r as Map<*, *>),
                row.text("source") == "drawn",
            )
            if (row.bad) return null
            zone
        } ?: return null
        val km = fields["zone_max_distance_km"]?.trim()?.takeIf { it.isNotEmpty() }?.let { it.toBigDecimalOrNull() ?: return null }
        val max = fields["max_zones"]?.trim()?.takeIf { it.isNotEmpty() }?.let { it.toBigDecimalOrNull()?.toInt() ?: return null }
        val decide = flag(fields["may_decide"]) ?: return null
        return SiteZones(site, rows, ZoneSettings(ZoneApprover.of(fields["zone_approver"]), OutsideRule.of(fields["outside_zones"]), km), decide, max, (main as? List<*>).orEmpty().isNotEmpty(), flag(fields["approve_signed"]) == true)
    }

    /** Z1: what the zone is, in a line: its kind, size and who proposed and decided it. */
    fun line(zone: Zone, now: LocalDateTime): String = listOfNotNull(
        if (zone.circle) zone.radiusM?.let { "Circle of ${whole(it)} m around its centre" } ?: "Circle"
        // P298 (M3 of the Opus review): a drawn zone says its area, so the approver sees how much it takes in.
        else if (zone.drawn) "Drawn on the map, ${zone.points} ${if (zone.points == 1) "corner" else "corners"}" +
            zone.areaM2?.let { ", " + FenceShape.areaWords(it.toDouble()).replaceFirstChar(Char::lowercase) }.orEmpty()
        else "Walked, ${zone.points} ${if (zone.points == 1) "point" else "points"}",
        zone.proposedBy?.let { who -> "Proposed by $who" + zone.proposedOn?.let { ", ${Format.dateTime(it, now)}" }.orEmpty() },
        zone.decidedBy?.let { who -> "Decided by $who" + zone.decidedOn?.let { ", ${Format.dateTime(it, now)}" }.orEmpty() },
    ).joinToString("\n")

    private fun whole(value: BigDecimal): String = value.setScale(0, java.math.RoundingMode.HALF_UP).toPlainString()

    /** Z3: the steps the server lets this person take on [zone]; never for a state this app does not know. */
    fun steps(zone: Zone, mayDecide: Boolean): List<ZoneStep> = when {
        !mayDecide -> emptyList()
        zone.state == ZoneState.PROPOSED -> listOf(ZoneStep.APPROVE, ZoneStep.DECLINE, ZoneStep.RETIRE)
        zone.state == ZoneState.APPROVED -> listOf(ZoneStep.RETIRE)
        else -> emptyList()
    }

    /** Z4: the settings in words, one line each. */
    fun settingsLines(settings: ZoneSettings): List<String> = listOf(
        "Who approves a new zone: ${settings.approver?.word ?: NOT_KNOWN}",
        "A check-in outside every zone: ${settings.outside?.let(::outsideWords) ?: NOT_KNOWN}",
        "A zone may be up to ${settings.maxKm?.let { km(it) } ?: NOT_KNOWN} from the site",
    )

    fun outsideWords(rule: OutsideRule): String = when (rule) {
        OutsideRule.REVIEW -> "kept, and the approver checks it"
        OutsideRule.REFUSE -> "refused"
    }

    fun km(value: BigDecimal): String = value.stripTrailingZeros().toPlainString() + " km"

    /** Z5: the km typed, or null when it is no number from 1 to 200 (a point for decimals, no thousands mark). */
    fun kmTyped(text: String): BigDecimal? = text.trim().takeIf { Regex("[0-9]{1,3}(\\.[0-9]{1,2})?").matches(it) }?.toBigDecimal()?.takeIf { it in KM_MIN..KM_MAX }

    const val KM_PROBLEM = "Type a distance from 1 to 200 km."

    /**
     * Z5, Z13: `zone_settings`' fields: only what differs from [now], with the [reason]; null when nothing changed, the
     * km is not right or the reason has a problem ([Presence.reasonProblem]).
     */
    fun settingsArgs(site: String, now: ZoneSettings, approver: ZoneApprover?, outside: OutsideRule?, kmText: String, reason: String): Map<String, String?>? {
        if (Presence.reasonProblem(reason) != null) return null
        val km = if (kmText.isBlank()) null else kmTyped(kmText) ?: return null
        val change = listOfNotNull(
            approver?.takeIf { it != now.approver }?.let { "zone_approver" to it.server },
            outside?.takeIf { it != now.outside }?.let { "outside_zones" to it.server },
            km?.takeIf { now.maxKm == null || it.compareTo(now.maxKm) != 0 }?.let { "zone_max_distance_km" to it.toPlainString() },
        )
        return if (change.isEmpty()) null else mapOf("site" to site) + change + ("reason" to reason.trim())
    }

    /** Z5: what the fingerprint signs for a settings change. */
    fun settingsQuestion(siteLabel: String, args: Map<String, String?>): String = "Change the zone settings of $siteLabel: " + listOfNotNull(
        args["zone_approver"]?.let { "who approves: ${ZoneApprover.of(it)?.word}" },
        args["outside_zones"]?.let { "outside every zone: ${OutsideRule.of(it)?.word?.lowercase()}" },
        args["zone_max_distance_km"]?.let { "up to ${km(BigDecimal(it))}" },
    ).joinToString(", ")

    /** Z6: a name as the server keeps it (spaces joined); its problem, or null. */
    fun label(text: String): String = text.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    private fun coordinate(text: String, limit: Int): BigDecimal? =
        text.trim().takeIf { Regex("-?[0-9]{1,3}(\\.[0-9]{1,8})?").matches(it) }?.toBigDecimal()?.takeIf { it.abs() <= BigDecimal(limit) }

    /** Z13: the words beside a reason box (approve, decline, stop using, settings). */
    const val REASON_LABEL = "Why? (at least 5 letters)"

    /** Z13: the words beside the optional reason of a new zone, for a person who may approve it. */
    const val REASON_OPTIONAL = "Why? (at least 5 letters). With a reason the zone can be in use at once; without one it waits for approval."

    /**
     * Z13: the key-phone rule's codes (`presence.guard`, `phone_only`). Frappe answers some with 401 (its
     * AuthenticationError), so a zone step reads these before taking a 401 as signed out.
     */
    val GUARD = setOf("phone_only", "no_check_in", "away_today", "key_suspended", "send_only")

    /** Z13: said on the circle page and the zone walk to a person who may not approve zones. */
    const val WAITS = "The new zone waits for approval."

    /** Z13: an optional reason: blank is none; typed, it follows [Presence.reasonProblem]. */
    fun optionalReasonProblem(reason: String): String? = if (reason.isBlank()) null else Presence.reasonProblem(reason)

    /** Z13: an optional reason as sent: none when blank. */
    fun reasonField(reason: String): Map<String, String?> = if (reason.isBlank()) emptyMap() else mapOf("reason" to reason.trim())

    /** Z6, Z13: the problem with a circle as typed, in words; null when it may be sent. */
    fun circleProblem(name: String, latitude: String, longitude: String, radius: String, reason: String = ""): String? = when {
        label(name).isEmpty() -> "Give the zone a name."
        label(name).length > LABEL_MAX -> "The name may have at most $LABEL_MAX letters."
        coordinate(latitude, 90) == null -> "Type the latitude as a number from -90 to 90, with a point for decimals."
        coordinate(longitude, 180) == null -> "Type the longitude as a number from -180 to 180, with a point for decimals."
        radius.trim().toIntOrNull()?.takeIf { it in 1..100_000 } == null -> "Type the radius in whole metres."
        else -> optionalReasonProblem(reason)
    }

    /** Z6, Z13: `propose_circle`'s fields (`reason` only when typed), or null when [circleProblem] has one. */
    fun circleArgs(site: String, name: String, latitude: String, longitude: String, radius: String, reason: String = ""): Map<String, String?>? {
        if (circleProblem(name, latitude, longitude, radius, reason) != null) return null
        return mapOf("site" to site, "label" to label(name), "latitude" to latitude.trim(), "longitude" to longitude.trim(), "radius_m" to radius.trim()) + reasonField(reason)
    }

    /** Z6: the phone's place as the circle's centre (6 decimals, about 10 cm). */
    fun typed(value: Double): String = BigDecimal(value.toString()).setScale(6, java.math.RoundingMode.HALF_UP).stripTrailingZeros().toPlainString()

    fun circleQuestion(siteLabel: String, args: Map<String, String?>): String = "Add the circle zone \"${args["label"]}\" at $siteLabel, ${args["radius_m"]} m around ${args["latitude"]}, ${args["longitude"]}"

    /** Z10, Z13: `decide_zone` or `retire_zone`'s fields with the `reason` trimmed; null when the reason has a problem. */
    fun stepArgs(step: ZoneStep, zone: Zone, reason: String): Map<String, String?>? {
        if (Presence.reasonProblem(reason) != null) return null
        return mapOf("zone" to zone.name) + (step.decision?.let { mapOf("decision" to it) } ?: emptyMap()) + ("reason" to reason.trim())
    }

    fun method(step: ZoneStep): String = if (step == ZoneStep.RETIRE) RETIRE else DECIDE

    fun stepQuestion(step: ZoneStep, zone: Zone, siteLabel: String): String = "${step.button} the zone \"${zone.label}\" at $siteLabel"

    /** Z10: the answer's `status` in words; one without a state the app knows: null ("could not be read"). */
    fun answered(fields: Map<String, String?>): String? = when (ZoneState.of(fields["status"])) {
        ZoneState.PROPOSED -> "Saved. The zone waits for approval."
        ZoneState.APPROVED -> "Saved. The zone is in use now."
        ZoneState.REJECTED -> "Declined. The zone is not used."
        ZoneState.RETIRED -> "Done. The zone is no longer used; it stays in the list as history."
        ZoneState.UNKNOWN -> null
    }

    /** Z15 (owner, 24 December 2026, #225): a new zone only saved, said to a person who may approve it. */
    const val APPROVE_IT = "Saved. The zone is not in use yet. Approve it in the list of zones."

    /** Z15: [APPROVE_IT] when the server says that this person may approve the waiting zone; null: today's words. */
    fun approveIt(status: String?, mayDecide: String?): String? = APPROVE_IT.takeIf { ZoneState.of(status) == ZoneState.PROPOSED && flag(mayDecide) == true }

    const val ANSWER_UNREADABLE = "The answer could not be read. Read the list again to see what was saved."

    /** Z7: each refusal code of API.md in plain words; an unknown one: null. */
    fun refusal(code: String?): String? = when (code) {
        "not_allowed" -> "You may not do this at this site. Nothing was changed."
        "setting_invalid" -> "That setting was not taken. Nothing was changed."
        "site_unknown" -> "This site is not known any more. Nothing was changed."
        "circle_invalid" -> "The centre or the radius is not right. Check the numbers."
        "area_too_small" -> "This circle is too small for a zone. Make the radius bigger."
        "area_too_large" -> "This circle is too big for a zone. Make the radius smaller."
        // P298 (owner, 22 December 2026, #476): approving a drawing; the server's site_zones.OVER_THE_LIMIT_NOW.
        "drawn_too_large" -> "This drawing is larger than the limit set now. Ask for a smaller one, or raise the limit in the settings."
        "zone_label_invalid" -> "This name cannot be used. Give a name of at most $LABEL_MAX letters."
        "zone_label_taken" -> "This site already has a zone with this name. Choose another name."
        "zone_limit_reached" -> "This site has as many zones as it may have. Stop using one first."
        "zone_too_far" -> "This zone is too far from the site. The admin sets how far a zone may be."
        "site_point_missing" -> "This site has no point or boundary yet, so a zone cannot be placed near it. Set the site's point first."
        "zone_unknown" -> "This zone is not known any more. Read the list again."
        "zone_not_open" -> "This zone was already decided or is no longer used. Read the list again."
        "decision_invalid" -> "This decision is not known. Update the app."
        // Z13 (S8 owner review, P172): a zone decision is an approval on the key phone, with a reason; the guard's codes
        // in the same words as the other signed decisions (Away-day incidents, face registrations).
        "reason_needed" -> Presence.REASON_SHORT
        "phone_only", "no_check_in", "away_today", "key_suspended" -> Presence.refusal(code)
        "send_only" -> "Open the app with your fingerprint and do it again. Nothing was changed."
        "query_too_short" -> "Type at least $QUERY_MIN letters of the name."
        "token_not_open" -> "This invitation has already been used, cancelled or has ended."
        "token_already_open" -> "This person already has an open invitation for this site. Cancel it first to give a new one."
        else -> null
    }

    /** The codes after which what is shown is out of date: the list is read again. */
    /**
     * The contracts that send the zone fields (S8, P215): `dc161e3d7a9a`, then `5e492f859333`, then `89bdaff6678a` (S8
     * owner review: zone decisions on the key phone with a `reason`, `phone_only`, `reason_needed`; 11 Dec 2026), and the S4-S9
     * joins `d0428a2c64e4`, `669353f820fe`, `ec963aa6c1ef` (b96), and S10 on the owner's main 7bb79a40 `2fcbbe845df8` (b100), and the owner's main
     * after #364, #360, #362 (`3d64c8d6d057`, `29d3a1b6e527`, `215c6c8cbc7d`; 14 Dec 2026), and #383 on that main (`ca1b57b0b8a3`, 15 Dec 2026), and P299 (`4eb884e227ec` (the owner's main with P284, 18 Dec) and `3048e22cb2b4` (P299 on it; `70f315748538` after the P293-to-P299 renumber, 19 Dec), 17 Dec 2026), and P288 (site entry and exit times) `db4e6b1afd16` (the owner's main 28cdbc4b, after P284 `4eb884e227ec`), `8ae66ec98b64` (his mains 916d33b6 and 4304fa58) `3e67820e6eab` (his main d24a8c70, 19 Dec 2026) and `272004e00d84` (P288 on his main b3d1db70, 20 Dec 2026). A server
     * whose contract is known and not one of these has no zones, so a missing `outside_zones` there means "not outside";
     * an unknown or missing contract may be newer and stays strict.
     */
    val ZONE_CONTRACTS = setOf("dc161e3d7a9a", "5e492f859333", "89bdaff6678a", "d0428a2c64e4", "669353f820fe", "ec963aa6c1ef", "2fcbbe845df8", "bf73e5977e28", "11477f79132f", "b0a2a89e096e", "b584ec7f6d4e", "fa6ff30a58d0", "3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d", "ca1b57b0b8a3", "a3beb9083b9d", "04853b047267", "e364eb40225b", "4eb884e227ec", "3048e22cb2b4", "70f315748538", "b00727192a23", "0a9857c26983", "fd05fb30087d", "d594da4ad1f9", "db4e6b1afd16", "8ae66ec98b64", "3e67820e6eab", "272004e00d84", "fedeecfdd66f", "ca564738c547", "84283ae39460", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5", "cd5d3d2ab7ee", "8e95269e8bd6", "2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "45c1662f4a50", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "21a43dea1f24", "602210afa813", "0481f82df58f", "e47a0cfbdc69", "bf3c7d35401e", "79986fef5eff", "4bddd07f33ff")

    fun zonesServer(contract: String?): Boolean = contract !in SignIn.KNOWN_CONTRACTS - ZONE_CONTRACTS

    /** Circle centre from the phone: only as close as the server's default point accuracy (`point_accuracy_m`, 20 m). */
    const val CENTRE_ACCURACY_M = 20.0

    fun centreTooRough(accuracyM: Double): String? =
        if (accuracyM <= CENTRE_ACCURACY_M) null
        else "This phone's place is only known within ${accuracyM.toInt()} m, not close enough for a centre (${CENTRE_ACCURACY_M.toInt()} m). Wait for a better signal outdoors, or type the centre."

    fun stale(code: String?): Boolean = code in setOf("zone_unknown", "zone_not_open", "site_unknown", "token_not_open")

    // ---- Walk invitations and the people search.

    /** Z8: `invitations`' list; null when anything cannot be read. */
    fun invitations(value: Any?): List<WalkInvitation>? = (value as? List<*>)?.map { r ->
        val row = Row(r as? Map<*, *> ?: return null)
        val site = row.text("site") ?: return null
        val invitation = WalkInvitation(
            row.text("name") ?: return null, site, row.text("site_label") ?: site,
            row.person("issued_to") ?: "Name not known", row.person("issued_by"), row.time("expires_at") ?: return null,
        )
        if (row.bad) return null
        invitation
    }

    fun invitationLine(invitation: WalkInvitation, now: LocalDateTime): String = listOfNotNull(
        "Open until ${Format.dateTime(invitation.until, now)}",
        invitation.by?.let { "Invited by $it" },
    ).joinToString("\n")

    /** Z9: the search text to send, or null when it is shorter than [QUERY_MIN] after trimming. */
    fun query(text: String): String? = text.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").takeIf { it.length >= QUERY_MIN }?.take(100)

    fun peopleArgs(query: String, site: String?): Map<String, String?> = mapOf("query" to query) + (site?.let { mapOf("site" to it) } ?: emptyMap())

    /** Z9: `people`' answer; null when anything cannot be read. */
    fun people(value: Any?, more: String?): PeopleFound? {
        val list = (value as? List<*>)?.map { r ->
            val row = Row(r as? Map<*, *> ?: return null)
            val user = row.text("user") ?: return null
            val name = row.text("name")?.takeIf { '@' !in it } ?: "Name not known"
            // The department after the role word tells people of the same name and role apart (S8, 11 Dec 2026); it may be null.
            val word = listOfNotNull(row.text("role_word"), row.text("department")).joinToString(", ").takeIf { it.isNotEmpty() }
            if (row.bad) return null
            Invitee(user, Format.person(name, word) ?: name)
        } ?: return null
        return PeopleFound(list, flag(more) ?: return null)
    }

    const val MORE = "More people have this in their name. Type more of it to find the one you mean."
    const val NOBODY = "Nobody found. Check the spelling, or type part of the name."

    fun inviteArgs(site: String, who: Invitee): Map<String, String?> = mapOf("site" to site, "user" to who.user)

    fun inviteQuestion(siteLabel: String, who: Invitee): String = "Invite ${who.shown} to walk $siteLabel once"
}
