package com.example.erp.core

import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeParseException

/*
 * Site entry and exit times for a missed check-in (P288; owner, 17 December 2026, "fence crossing is better. go!",
 * agreed on #225; the owner's API.md "Site entry and exit times", contract FenceTimes.CONTRACTS). The owner's words:
 * "this is not tracking ... only record in and out of the fence .. only to support his missed attendance claims".
 *
 * Its own unit (owner, 17 Dec: features separable for a later split): these rules, the app's `fence` folder (the
 * phone's geofencing, the sealed list, the screens) and two lines elsewhere (the start answer plans it, the HR page
 * offers the claim). The phone's own geofencing reports only "entered" and "left" for the circle of each of the
 * person's own check-in sites; the app keeps no position, sends none, and records nothing outside the shift and its
 * margin. Every rule is applied again by the server.
 *
 * Path table (one test per row in FenceTimesTest, named by its number):
 *
 * | #   | Rule                                   | What the app does                                                    |
 * |-----|----------------------------------------|----------------------------------------------------------------------|
 * | F1  | when it records                        | the server takes it (CONTRACTS), the owner's `fence_times` is yes,   |
 * |     |                                        | the start answer's `fence_times` is true (agreement version 6), a    |
 * |     |                                        | person, and at least one own check-in site with a circle (latitude,  |
 * |     |                                        | longitude, a radius above 0) and a shift; otherwise no plan: nothing |
 * |     |                                        | is registered and nothing recorded                                   |
 * | F2  | the shift window                       | inside a shift of that site, `fence_shift_margin_minutes` before its |
 * |     |                                        | start and after its end; a night shift runs past midnight            |
 * | F3  | an event                               | only for a site of the plan, inside its window (on the phone's clock |
 * |     |                                        | plus the last measured difference), never from a made-up (mock)      |
 * |     |                                        | location; else nothing is kept                                       |
 * | F4  | what is sent                           | site, entered or left, the phone's time with its zone, the clock     |
 * |     |                                        | difference, the accuracy (none when unknown), the client ID, `mock`  |
 * |     |                                        | 0 (the server refuses 1); never a position                           |
 * | F5  | an answer                              | taken: removed; refused with a code: removed (nothing to retry);     |
 * |     |                                        | no answer, busy, a gateway page without a code: kept and sent again  |
 * |     |                                        | under the same ID; the token ended: kept, nothing more now           |
 * | F6  | too old                                | past `late_save_max_days`: removed unsent (the server refuses it)    |
 * | F7  | the kept list                          | at most [MOST_KEPT] events; the oldest go first                      |
 * | F8  | permission off                         | without location "all the time" nothing is registered; This phone    |
 * |     |                                        | says so                                                              |
 * | F9  | the claim's days                       | today and the days before, at most 7 and within `fence_keep_days`,   |
 * |     |                                        | without an own check-in that was not rejected                        |
 * | F10 | the claim's reason                     | 5 to 1,000 letters after joining spaces; else its sentence           |
 * | F11 | the claim's answer                     | the times of that day as lines; none: says so; refusals: own words   |
 */

object FenceTimes {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."
    const val EVENT = HR + "fence_event"
    const val CLAIM = HR + "fence_claim"

    /** F1: the contracts with these calls: P288's (renewed 18 Dec 2026 on the owner's main 28cdbc4b; 8ae66ec98b64 on his main b75b0c49 3e67820e6eab on d24a8c70, 19 Dec 2026; 272004e00d84 on b3d1db70, 20 Dec 2026; 274a0b14753c, P310 on his main 83b6feab; 3318ed07602a on 399fd2dd). */
    val CONTRACTS = setOf("db4e6b1afd16", "8ae66ec98b64", "3e67820e6eab", "272004e00d84", "16a549d1e82a", "020a21ee72f5", "8e95269e8bd6", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "274a0b14753c", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "21a43dea1f24", "602210afa813", "0481f82df58f", "e47a0cfbdc69", "bf3c7d35401e", "79986fef5eff", "4bddd07f33ff")

    fun server(contract: String?): Boolean = contract != null && contract in CONTRACTS

    /** F7: the most events kept on the phone waiting to be sent. */
    const val MOST_KEPT = 200

    /** F9: the most days offered for a claim. */
    const val CLAIM_DAYS = 7

    const val REASON_MIN = 5
    const val REASON_MAX = 1000

    data class Site(val name: String, val label: String, val latitude: Double, val longitude: Double, val radiusM: Double, val shifts: List<Pair<LocalTime, LocalTime>>)

    /** What the phone watches for [user]: [offsetS] is the server's clock minus the phone's at the last start answer. */
    data class Plan(val user: String, val sites: List<Site>, val marginMinutes: Int, val offsetS: Long, val keepDays: Int)

    /** One entry or exit kept on the phone until the server answers. [at]: the phone's time with its zone (ISO). */
    data class Event(val id: String, val user: String, val site: String, val entered: Boolean, val at: String, val offsetS: Long, val accuracyM: Double?, val madeMs: Long)

    /** The server's "HH:MM" (or "HH:MM:SS"); null when it is not a time. */
    private fun time(text: String?): LocalTime? = try {
        text?.trim()?.takeIf { it.isNotEmpty() }?.let(LocalTime::parse)
    } catch (e: DateTimeParseException) {
        null
    }

    /** Spaces, tabs and line breaks joined to one space, as the server's `' '.join(text.split())`; no regex (E20). */
    fun joined(text: String): String = buildString {
        var gap = false
        for (c in text) {
            if (c.isWhitespace()) gap = true
            else {
                if (gap && isNotEmpty()) append(' ')
                gap = false
                append(c)
            }
        }
    }

    /** F1: the plan, or null when nothing is recorded. */
    fun plan(user: String?, contract: String?, settings: AppSettings, sites: List<CheckInSite>?, offsetS: Long?, applies: Boolean): Plan? {
        if (user.isNullOrEmpty() || !server(contract) || !settings.fenceTimes || !applies) return null
        val usable = sites.orEmpty().mapNotNull { site ->
            val lat = site.fence.latitude ?: return@mapNotNull null
            val lon = site.fence.longitude ?: return@mapNotNull null
            val radius = site.fence.radiusM?.takeIf { it > 0 } ?: return@mapNotNull null
            val shifts = site.shifts.mapNotNull { s -> time(s.start)?.let { a -> time(s.end)?.let { b -> a to b } } }
            if (shifts.isEmpty() || lat !in -90.0..90.0 || lon !in -180.0..180.0) null else Site(site.name, site.label, lat, lon, radius, shifts)
        }
        return if (usable.isEmpty()) null else Plan(user, usable, settings.fenceShiftMarginMinutes, offsetS ?: 0, settings.fenceKeepDays)
    }

    /** F2: as the server's `fence_rules.in_shift_window`. */
    fun inShift(at: LocalDateTime, shifts: List<Pair<LocalTime, LocalTime>>, marginMinutes: Int): Boolean {
        val margin = marginMinutes.coerceAtLeast(0).toLong()
        for ((start, end) in shifts) {
            for (day in listOf(at.toLocalDate().minusDays(1), at.toLocalDate(), at.toLocalDate().plusDays(1))) {
                val begins = day.atTime(start)
                val ends = (if (end > start) day else day.plusDays(1)).atTime(end)
                if (!at.isBefore(begins.minusMinutes(margin)) && !at.isAfter(ends.plusMinutes(margin))) return true
            }
        }
        return false
    }

    /**
     * F3: the event to keep, or null (not a site of the plan, outside its shift window, or [mock]: the phone said the
     * location was made up). [atMs]: when the phone saw it.
     */
    fun event(plan: Plan, site: String, entered: Boolean, atMs: Long, zone: ZoneId, accuracyM: Float?, id: String, nowMs: Long, mock: Boolean = false): Event? {
        if (mock) return null
        val watched = plan.sites.firstOrNull { it.name == site } ?: return null
        val serverTime = LocalDateTime.ofInstant(Instant.ofEpochMilli(atMs + plan.offsetS * 1000), zone)
        if (!inShift(serverTime, watched.shifts, plan.marginMinutes)) return null
        val at = java.time.format.DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(Instant.ofEpochMilli(atMs).atZone(zone).truncatedTo(java.time.temporal.ChronoUnit.SECONDS))
        val accuracy = accuracyM?.toDouble()?.takeIf { it.isFinite() && it >= 0 }
        return Event(id, plan.user, site, entered, at, plan.offsetS, accuracy, nowMs)
    }

    /** F4: exactly what is sent; no position. */
    fun args(event: Event): Map<String, String?> = mapOf(
        "site" to event.site,
        "kind" to if (event.entered) "entered" else "left",
        "at" to event.at,
        "clock_offset_s" to event.offsetS.toString(),
        "accuracy_m" to event.accuracyM?.let { "%.1f".format(java.util.Locale.ROOT, it) },
        "request_id" to event.id,
        // A made-up location never becomes an event (F3); the server refuses a 1 as well.
        "mock" to "0",
    )

    /** F5: what one answer means for the kept event. */
    enum class Step { DONE, KEEP, TOKEN_ENDED }

    private val TOKEN_ENDED = setOf("send_token_invalid", "phone_only", "key_suspended")
    private val LATER = setOf("in_progress", "key_check_unavailable")

    fun step(reply: Reply): Step = when (reply) {
        is Reply.NoConnection, is Reply.Unsafe -> Step.KEEP
        is Reply.Answer -> {
            val code = reply.fields["code"]
            when {
                reply.status in 200..299 -> Step.DONE
                reply.status == 401 || code in TOKEN_ENDED -> Step.TOKEN_ENDED
                code in LATER || reply.status == 429 || reply.status >= 500 -> Step.KEEP
                // A refusal with the server's code: it will be refused again (outside the shift, switched off, not one's site).
                !code.isNullOrEmpty() -> Step.DONE
                // A gateway's page without a code (a deploy): kept, F6 ends it.
                else -> Step.KEEP
            }
        }
    }

    /** F6: past `late_save_max_days` the server refuses it; it goes unsent. */
    fun tooOld(event: Event, nowMs: Long, lateDays: Int): Boolean = nowMs - event.madeMs > lateDays * 86_400_000L

    /** F7: the list after adding [event]: once per ID, at most [MOST_KEPT], the oldest dropped first. */
    fun add(kept: List<Event>, event: Event): List<Event> = if (kept.any { it.id == event.id }) kept else (kept + event).takeLast(MOST_KEPT)

    /** F8: what This phone says. Only drawn for a person with a plan (the feature applies to them). */
    enum class State(val word: String, val line: String, val tone: Tone) {
        ON("On", "Your phone notes only when it enters or leaves your own site, during your shift. Used only if you forget to check in.", Tone.GOOD),
        NOT_ALLOWED("Off", "Off: location is not allowed all the time on this phone, so nothing is noted.", Tone.CARE),
        CANNOT_KEEP("Off", "Off: this phone cannot keep them safely for sending, so nothing is noted.", Tone.CARE),
        NO_PLAY_SERVICES("Off", "Off: this phone has no Google Play services, so nothing is noted.", Tone.PLAIN),
    }

    fun state(allowed: Boolean, canKeep: Boolean, playServices: Boolean): State = when {
        !playServices -> State.NO_PLAY_SERVICES
        !canKeep -> State.CANNOT_KEEP
        !allowed -> State.NOT_ALLOWED
        else -> State.ON
    }

    /** The plain-words page before Android's question (F8), with the margin and the keep days as set. */
    fun explanation(marginMinutes: Int, keepDays: Int): List<String> = listOf(
        "If you forget to check in, your approver can see when your phone entered and left your site that day.",
        "What is noted: only the time your phone enters or leaves your own site, during your shift and $marginMinutes minutes before and after it.",
        "What is never noted: your route, where you go outside the site, or anything outside your shift.",
        "Your approver sees the times only for a day you claim. They are kept for $keepDays days, then deleted.",
        "For this, Android needs location \"Allow all the time\" for this app. Without it nothing is noted, and you can still check in as before.",
    )

    /** F9: the days a missed check-in may be claimed, newest first. */
    fun claimDays(today: LocalDate, entries: List<OwnEntry>?, keepDays: Int): List<LocalDate> {
        val checkedIn = entries.orEmpty().filter { it.state != "Rejected" }.map { it.attendanceDate }.toSet()
        val count = minOf(CLAIM_DAYS, keepDays + 1).coerceAtLeast(1)
        return (0 until count).map { today.minusDays(it.toLong()) }.filter { it !in checkedIn }
    }

    /** F10: why the reason cannot be sent, or null. */
    fun reasonProblem(text: String): String? {
        val joined = joined(text)
        return when {
            joined.length < REASON_MIN -> "Write why you missed the check-in (at least $REASON_MIN letters)."
            joined.length > REASON_MAX -> "The reason is too long (at most 1,000 letters)."
            else -> null
        }
    }

    fun claimArgs(day: LocalDate, reason: String, requestId: String): Map<String, String?> =
        mapOf("day" to day.toString(), "reason" to joined(reason), "request_id" to requestId)

    /** One recorded time, as the claim's answer lists it. */
    data class Seen(val siteLabel: String, val entered: Boolean, val at: LocalDateTime)

    /** F11: the answer's `events`; null when it cannot be read. */
    fun seen(events: Any?): List<Seen>? {
        val rows = events as? List<*> ?: return null
        return rows.map { row ->
            val map = row as? Map<*, *> ?: return null
            val at = Attendance.time(map["at"] as? String) ?: return null
            val kind = map["kind"] as? String
            if (kind != "Entered" && kind != "Left") return null
            Seen((map["site_label"] as? String) ?: (map["site"] as? String) ?: return null, kind == "Entered", at)
        }
    }

    const val SENT = "Sent. Your approver decides."

    /** F11: what the person reads about that day's times. */
    fun seenLines(seen: List<Seen>): List<String> =
        if (seen.isEmpty()) listOf("Your phone noted no entry or exit at your site on that day.")
        else listOf("Your phone noted on that day:") + seen.map { "${if (it.entered) "Entered" else "Left"} ${it.siteLabel} at ${Format.time(it.at)}." }

    /** F11: the app's own sentence for a refusal of the claim; null: the server's sentence. */
    fun refusal(code: String?): String? = when (code) {
        "checked_in_that_day" -> "You checked in on that day. Ask your approver to correct it instead."
        "duplicate" -> "A request for that day already exists."
        "day_too_old" -> "That day is too long ago to claim here. Ask HR."
        "day_invalid" -> "Choose the day you missed the check-in."
        "fence_times_off" -> "The company has switched this off."
        "reason_needed" -> "Write why you missed the check-in (at least $REASON_MIN letters)."
        "reason_too_long" -> "The reason is too long (at most 1,000 letters)."
        "not_allowed" -> "Only people who check themselves in can claim a missed check-in here."
        else -> null
    }
}
