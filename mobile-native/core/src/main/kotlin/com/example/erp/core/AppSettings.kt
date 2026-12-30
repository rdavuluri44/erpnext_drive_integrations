package com.example.erp.core

/*
 * The settings the app reads (settings register of 30 November 2026, Part B): every operational choice that an
 * admin may set for the company, a site or a role. The server decides them and sends them in `bootstrap` →
 * `settings`; until it does, and for every value it does not send or sends wrongly, the app uses the default here.
 * This file is the one place where the defaults live: no screen keeps a copy.
 *
 * A value is used only when it has the right type and is within its limits; anything else is the default plus one
 * line in the list of problems. Nothing here ever throws. The lock's settings (B44-B46) have hard limits that are
 * logic, not settings (`LockRules`): a server can make the lock stricter, never looser than those limits.
 *
 * Path table, every way a value reaches the app (one test per row in AppSettingsTest, named by its number):
 *
 * | #   | What the server sent                                          | Result                                               |
 * |-----|---------------------------------------------------------------|------------------------------------------------------|
 * | P1  | no settings at all (an empty object)                          | every default; no problem                            |
 * | P2  | a setting is missing                                          | its default, from "default"; no problem              |
 * | P3  | a setting is null (an empty field on the desk)                | as missing                                           |
 * | P4  | a name the app does not know (a newer or a server-only one)   | ignored; no problem                                  |
 * | P5  | a whole number within its limits                              | used, from "server"                                  |
 * | P6  | a whole number at either limit                                | used                                                 |
 * | P7  | a whole number one past either limit                          | the default and a problem                            |
 * | P8  | a whole number written as a decimal (5.0); a fraction (5.5)   | 5 is used; a fraction is the default and a problem   |
 * | P9  | a text, a yes/no or a list where a number belongs             | the default and a problem                            |
 * | P10 | a number too big for the phone, or not a number (NaN, 1e300)  | the default and a problem, never a crash             |
 * | P11 | yes or no                                                     | used                                                 |
 * | P12 | yes or no as 1 or 0 (a tick box on the desk); 2               | 1 and 0 used; 2 is the default and a problem         |
 * | P13 | "yes" or "no", as the server sends them (app_settings.py at  | used; any other text ("Yes", "true", "1") is the     |
 * |     | 1dd261c8 normalises every yes/no setting to these words)      | default and a problem                                |
 * | P14 | one of the allowed words, with spaces around it               | used, without the spaces                             |
 * | P15 | a word that is not allowed, or in other capitals              | the default and a problem                            |
 * | P16 | a list of allowed items, one twice, a domain in capitals      | used, each once, a domain in small letters           |
 * | P17 | an empty list                                                 | used (nothing)                                       |
 * | P18 | a list with one bad item (unknown, blank, not a text)         | the whole list is the default and a problem          |
 * | P19 | a text where a list belongs                                   | the default and a problem                            |
 * | P20 | a list longer than 50 items                                   | the default and a problem                            |
 * | P21 | a lock number (B44-B46) outside its hard limits               | the nearest limit and a problem: below the lowest is |
 * |     |                                                               | the lowest, above the highest is the highest; a      |
 * |     |                                                               | wrong type is the default; never past a hard limit   |
 * | P22 | the lock's limits                                             | are LockRules' own (Part A), not written twice       |
 * | P23 | the defaults                                                  | each within its own limits; every name once          |
 * | P24 | one bad value among good ones                                 | only that one is the default; the others are used    |
 * | P25 | a test build changes one on the phone                         | an allowed value is used, from "this phone"; any     |
 * |     |                                                               | other value changes nothing                          |
 * | P26 | a list as an array, or a JSON object, not converted to plain   | the default and a problem (see `settingsMap`)        |
 * |     | values                                                        |                                                      |
 *
 * And every setting on its own (S rows, one test each): missing, a valid value, the edge, out of range, wrong type.
 *
 * | #   | Setting (server name)            | Default            | Valid       | Edge            | Out of range  | Wrong type |
 * |-----|----------------------------------|--------------------|-------------|-----------------|---------------|------------|
 * | B30 | attendance_unapproved_shown_as   | waiting            | present     | " waiting "     | approved      | 1          |
 * | B32 | leave_apply                      | no (R2, P145)      | yes         | 1               | 2             | "nein"     |
 * | B33 | own_request_fingerprint          | no                 | yes         | 1               | 2             | "nein"     |
 * | B35 | payslips                         | yes                | no          | 0               | 2             | "nein"     |
 * | B36 | chat_one_to_one                  | no                 | yes         | 1               | 2             | "nein"     |
 * | B37 | chat_announcement_posters        | HR User, Management| [HR User]   | []              | [""]          | "HR User"  |
 * | B38 | chat_pin_announcements           | yes                | no          | 0               | 2             | "nein"     |
 * | B38 | chat_pinned_rooms                | none               | [room-1]    | []              | [""]          | "room-1"   |
 * | B38 | chat_own_site_first              | yes                | no          | 0               | 2             | "nein"     |
 * | B39 | chat_archive_hours               | 72                 | 24          | 1, 720          | 0, 721        | "72"       |
 * | B39 | chat_keep_days                   | 7                  | 3           | 1, 30           | 0, 31         | "7"        |
 * | B40 | chat_make_task                   | managers           | nobody      | " managers "    | everyone      | true       |
 * | B41 | mail_save_attachments            | no                 | yes         | 1               | 2             | "nein"     |
 * | B42 | mail_company_domains             | none (all outside) | [example.com]| []             | [not a domain]| "x.com"    |
 * | B43 | modules                          | the six built ones | [chat]      | []              | [games]       | "chat"     |
 * | B44 | lock_away_minutes                | 3                  | 2           | 1, 30           | 0 → 1, 31 → 30 | "3"       |
 * | B45 | lock_misses                      | 5                  | 4           | 3, 10           | 2 → 3, 11 → 10 | "5"       |
 * | B46 | offline_lock_hours               | 12                 | 4           | 1, 24           | 0 → 1, 25 → 24 | "12"      |
 * | B47 | remind_hours                     | 2                  | 4           | 1, 24           | 0, 25         | "2"        |
 * | B49 | language                         | en                 | en          | " en "          | hi            | 1          |
 * | B50 | tasks_small_step_fingerprint     | no                 | yes         | 1               | 2             | "nein"     |
 * | B51 | tasks_count                      | overdue, today, to_confirm | [overdue] | []        | [late]        | "overdue"  |
 * | B53 | picks_before_block               | 5                  | 3           | 1, 20           | 0, 21         | "5"        |
 * | B55 | days_without_sync_stop           | 2                  | 1           | 1, 3            | 0, 4          | "2"        |
 * | B23 | failed_checks_mark_by_hand       | 5                  | 3           | 1, 5            | 0, 6          | "5"        |
 * | B57 | hand_marks_before_reregistration | 3                  | 4           | 3, 5            | 2, 6          | "3"        |
 * | B54 | hand_mark_review_percent         | 10                 | 12          | 5, 15           | 4, 16         | "10"       |
 * | B58 | location_max_age_minutes         | 5                  | 3           | 1, 30           | 0, 31         | "5"        |
 * | B59 | photo_max_side_px                | 1280               | 1024        | 640, 1920       | 639, 1921     | "1280"     |
 * | B60 | key_unused_days                  | 7                  | 14          | 1, 90           | 0 → 1, 91 → 90 | "7"       |
 * | B61 | auto_check_out_hours             | 12                 | 10          | 1, 24           | 0, 25         | "12"       |
 * | B62 | trace_visible_to                 | admin              | all         | " all "         | everyone      | 1          |
 * | B63 | date_format                      | dd-MMM-yy          | dd/MM/yyyy  | yyyy-MM-dd      | MM/dd/yyyy    | 1          |
 * | B64 | time_format                      | 24h                | 12h         | " 12h "         | 12             | 24        |
 * | B65 | same_network_rule                | no                 | yes         | 1               | 2             | "nein"     |
 * | B66 | same_network_check_minutes       | 15                 | 20          | 15, 30          | 14, 31        | "15"       |
 * | B67 | check_in_offline_allowed         | yes                | no          | 0               | 2             | "nein"     |
 * | B68 | late_save_max_days               | 7                  | 3           | 1, 30           | 0, 31         | "7"        |
 * | B69 | face_approve_on_phone            | no                 | yes         | 1               | 2             | "nein"     |
 * | B70 | signout_on_unauthorized_client   | no                 | yes         | 1               | 2             | "nein"     |
 * | B71 | private_network                  | no                 | yes         | 1               | 2             | "nein"     |
 * | B72 | decision_resend_hours            | 24                 | 12          | 1, 72           | 0, 73         | "24"       |
 * | B73 | private_network_fallback         | yes                | no          | 0               | 2             | "nein"     |
 * | B74 | private_network_pins             | none               | [two pins]  | []              | [not a pin]   | a pin      |
 * | B75 | hr_attendance_on_phone           | no                 | yes         | 1               | 2             | "nein"     |
 * | B76 | fence_times                      | no                 | yes         | 1               | 2             | "nein"     |
 * | B77 | fence_shift_margin_minutes       | 30                 | 60          | 0, 180          | -1, 181       | "30"       |
 * | B78 | fence_keep_days                  | 45                 | 30          | 1, 90           | 0, 91         | "45"       |
 * | B83 | tasks_soon_days                  | 7                  | 14          | 1, 30           | 0, 31         | "7"        |
 * | B84 | face_count_window_days           | 7                  | 14          | 7, 30           | 6, 31         | "7"        |
 * | B85 | speed_record                     | no                 | yes         | 1               | 2             | "nein"     |
 * | B79 | boundary_corner_points           | yes                | no          | 0               | 2             | "nein"     |
 * | B80 | boundary_corner_offset_max_m     | 50                 | 30          | 5, 100          | 4, 101        | "50"       |
 * | B81 | boundary_corner_offset_manual_max_m | 15              | 10          | 5, 30           | 4, 31         | "15"       |
 * | B82 | boundary_corner_min_stood        | 3                  | 5           | 3, 20           | 2, 21         | "3"        |
 *
 * S1 (API.md at 3da0443, "Each value of `settings` and its type"): whole numbers are JSON integers, yes/no the words
 * "yes"/"no", choices exact texts, lists arrays of texts; every key is always sent and never null, except
 * `mail_company_domains`, left out while empty. The server-only numbers are not read here (P4). B83, B84 (P310,
 * proposal 9 phase 1): values the phone and the server each held before, now read from the server's one setting.
 * `location_max_age_minutes`: a fresh place before every capture;
 * `photo_max_side_px`: every photo's long side; `key_unused_days`: sign in again after that long unused (owner-only;
 * a number outside 1 to 90 is the nearest limit); `date_format`, `time_format`: `Format`; `auto_check_out_hours` and
 * `trace_visible_to` are the server's, shown only. `same_network_rule` and `same_network_check_minutes` (round 8): while
 * the rule is on, the key phone sends `phone_heartbeat` that often (`Heartbeat`).
 *
 * The face rows (B23, B53 to B57, B84) are the server's own names (P155; the owner, #225, 1 December 2026; API.md
 * "What every answer to a phone carries"): the server sends them in `bootstrap.settings` (with the other face numbers,
 * under their own names) and in the face download's `limits`; this `parse` reads them from `bootstrap.settings`. The
 * face engine's match line, margin, floor and re-registration numbers are not read here but from the stored face
 * download (core `FaceNumbers`, P310), never looser than before P310.
 * `days_without_sync_stop` stops ALL team marking, at every site, by face and by hand (a sync is
 * `face_sync` with `complete: true`). `failed_checks_mark_by_hand` counts per capture session, with no minutes
 * window. `hand_mark_review_percent` is counted by the server (a week's marks are not on the phone). The older keys
 * `face_pick_limit`, `face_watch_percent`, `face_stop_days` and `face_wipe_days` are gone; the face check of one's
 * own check-in is per site (`check_in_sites[].own_face_required`), not a setting.
 *
 * Not settings, because the server decides them and refuses anything else: a new task always has a due date, today
 * or later (owner, 30 November 2026; #169 `check_due_for_new`), and only managers make a task from a chat message
 * (#169 `chat_source`), so B40 can only switch that off.
 */

/** One setting: its server name, its number in the register, what it is in words, its default and its limits. */
sealed class Setting<T : Any>(val key: String, val register: String, val title: String, val default: T) {
    /** The value as the app uses it, or null when [raw] has the wrong type or is outside the limits. */
    abstract fun read(raw: Any): T?

    /** The allowed values, in words. */
    abstract val limits: String

    /** A value as a person reads it. */
    open fun show(value: Any): String = value.toString()
}

/**
 * A whole number from [min] to [max]. A whole number written as a decimal (5.0) counts; a fraction does not. With
 * [toNearestLimit] (the lock's numbers, B44-B46) a whole number outside the limits becomes the nearest limit rather
 * than the default, so a server never gets a lock looser than it asked for, nor beyond the hard limits.
 */
class Whole(key: String, register: String, title: String, default: Int, val min: Int, val max: Int, val unit: String, val toNearestLimit: Boolean = false) : Setting<Int>(key, register, title, default) {
    init {
        require(default in min..max) { "$key: the default is outside its own limits" }
    }

    override fun read(raw: Any): Int? = whole(raw)?.takeIf { it in min..max }?.toInt()

    /** The nearest limit for a whole number outside them; null for one within them or not a whole number. */
    fun nearest(raw: Any): Int? = whole(raw)?.takeIf { toNearestLimit && it !in min..max }?.coerceIn(min.toLong(), max.toLong())?.toInt()

    private fun whole(raw: Any): Long? {
        return when (raw) {
            is Int, is Long, is Short, is Byte -> (raw as Number).toLong()
            is Double, is Float -> {
                val d = (raw as Number).toDouble()
                if (!d.isFinite() || d != Math.floor(d) || Math.abs(d) > 1e9) return null
                d.toLong()
            }
            else -> null
        }
    }

    override val limits: String get() = "a whole number from $min to $max"

    override fun show(value: Any): String = "$value $unit"
}

/**
 * Yes or no. The server sends the words "yes" and "no" (`app_settings.check` at 1dd261c8); a yes/no value and a tick
 * box's 1 or 0 count too.
 */
class YesNo(key: String, register: String, title: String, default: Boolean) : Setting<Boolean>(key, register, title, default) {
    override fun read(raw: Any): Boolean? = when (raw) {
        is Boolean -> raw
        "yes" -> true
        "no" -> false
        is Int, is Long -> when ((raw as Number).toLong()) {
            1L -> true
            0L -> false
            else -> null
        }
        else -> null
    }

    override val limits: String get() = "yes or no"

    override fun show(value: Any): String = if (value == true) "yes" else "no"
}

/** One of a few fixed words, exactly as written here (spaces around it are left out). */
class OneOf(key: String, register: String, title: String, default: String, val options: List<String>) : Setting<String>(key, register, title, default) {
    init {
        require(default in options) { "$key: the default is not one of its words" }
    }

    override fun read(raw: Any): String? = (raw as? String)?.trim()?.takeIf { it in options }

    override val limits: String get() = "one of: " + options.joinToString(", ")
}

/**
 * A list of texts, each once. With [options], every item must be one of them; otherwise [valid] decides each item.
 * One bad item makes the whole list wrong, so a half-read list is never used.
 */
class Texts(
    key: String,
    register: String,
    title: String,
    default: List<String>,
    val options: List<String>? = null,
    private val lower: Boolean = false,
    private val valid: (String) -> Boolean = { item -> item.length <= 140 && item.all { it >= ' ' } },
    private val what: String = "texts",
) : Setting<List<String>>(key, register, title, default) {
    init {
        require(default.all(::ok)) { "$key: a default item is not allowed" }
    }

    private fun ok(item: String) = item.isNotEmpty() && (options?.contains(item) ?: valid(item))

    override fun read(raw: Any): List<String>? {
        if (raw !is List<*> || raw.size > MAX_ITEMS) return null
        val items = raw.map { item -> (item as? String)?.trim()?.let { if (lower) it.lowercase() else it } ?: return null }
        return if (items.all(::ok)) items.distinct() else null
    }

    override val limits: String get() = options?.let { "a list of: " + it.joinToString(", ") } ?: "a list of $what"

    override fun show(value: Any): String = (value as? List<*>)?.takeIf { it.isNotEmpty() }?.joinToString(", ") ?: "none"

    companion object {
        const val MAX_ITEMS = 50
    }
}

/** Where a setting's value came from. */
enum class SettingSource(val words: String) { DEFAULT("default"), SERVER("company system"), THIS_PHONE("changed on this phone (test build)") }

/** The settings and the lines that say what the server sent wrongly (each was replaced by its default). */
class ParsedSettings(val settings: AppSettings, val problems: List<String>)

/** Every setting the app reads, each with its value; immutable. Read one with its typed name, or with [get]. */
class AppSettings private constructor(private val values: Map<String, Any>, private val sources: Map<String, SettingSource>) {
    @Suppress("UNCHECKED_CAST")
    operator fun <T : Any> get(setting: Setting<T>): T = values[setting.key] as T

    fun source(setting: Setting<*>): SettingSource = sources[setting.key] ?: SettingSource.DEFAULT

    /** Test builds: one setting changed on this phone. Null when [value] is not allowed: nothing changes then. */
    fun <T : Any> with(setting: Setting<T>, value: T): AppSettings? =
        setting.read(value)?.let { AppSettings(values + (setting.key to it), sources + (setting.key to SettingSource.THIS_PHONE)) }

    val attendanceUnapprovedWaiting: Boolean get() = this[ATTENDANCE_UNAPPROVED] == "waiting"
    val leaveApply: Boolean get() = this[LEAVE_APPLY]
    val ownRequestFingerprint: Boolean get() = this[OWN_REQUEST_FINGERPRINT]
    val payslips: Boolean get() = this[PAYSLIPS]
    val chatOneToOne: Boolean get() = this[CHAT_ONE_TO_ONE]
    val chatPinAnnouncements: Boolean get() = this[CHAT_PIN_ANNOUNCEMENTS]
    val chatPinnedRooms: List<String> get() = this[CHAT_PINNED_ROOMS]
    val chatOwnSiteFirst: Boolean get() = this[CHAT_OWN_SITE_FIRST]
    val chatArchiveHours: Int get() = this[CHAT_ARCHIVE_HOURS]
    val chatKeepDays: Int get() = this[CHAT_KEEP_DAYS]
    val chatMakeTask: String get() = this[CHAT_MAKE_TASK]
    val mailSaveAttachments: Boolean get() = this[MAIL_SAVE_ATTACHMENTS]
    val mailCompanyDomains: List<String> get() = this[MAIL_COMPANY_DOMAINS]
    val modules: List<String> get() = this[MODULES]
    val lockAwayMinutes: Int get() = this[LOCK_AWAY_MINUTES]
    val lockMisses: Int get() = this[LOCK_MISSES]
    val offlineLockHours: Int get() = this[OFFLINE_LOCK_HOURS]
    val remindHours: Int get() = this[REMIND_HOURS]
    val language: String get() = this[LANGUAGE]
    val tasksSmallStepFingerprint: Boolean get() = this[TASKS_SMALL_STEP_FINGERPRINT]
    val tasksCount: List<String> get() = this[TASKS_COUNT]
    val picksBeforeBlock: Int get() = this[PICKS_BEFORE_BLOCK]
    val daysWithoutSyncStop: Int get() = this[DAYS_WITHOUT_SYNC_STOP]
    val failedChecksMarkByHand: Int get() = this[FAILED_CHECKS_MARK_BY_HAND]
    val handMarksBeforeReregistration: Int get() = this[HAND_MARKS_BEFORE_REREGISTRATION]
    val handMarkReviewPercent: Int get() = this[HAND_MARK_REVIEW_PERCENT]
    val locationMaxAgeMinutes: Int get() = this[LOCATION_MAX_AGE_MINUTES]
    val photoMaxSidePx: Int get() = this[PHOTO_MAX_SIDE_PX]
    val keyUnusedDays: Int get() = this[KEY_UNUSED_DAYS]
    val autoCheckOutHours: Int get() = this[AUTO_CHECK_OUT_HOURS]
    val traceVisibleTo: String get() = this[TRACE_VISIBLE_TO]
    val dateFormat: String get() = this[DATE_FORMAT]
    val timeFormat: String get() = this[TIME_FORMAT]
    val checkInOfflineAllowed: Boolean get() = this[CHECK_IN_OFFLINE_ALLOWED]
    val lateSaveMaxDays: Int get() = this[LATE_SAVE_MAX_DAYS]
    val sameNetworkRule: Boolean get() = this[SAME_NETWORK_RULE]
    val sameNetworkCheckMinutes: Int get() = this[SAME_NETWORK_CHECK_MINUTES]
    val faceApproveOnPhone: Boolean get() = this[FACE_APPROVE_ON_PHONE]
    val signoutOnUnauthorizedClient: Boolean get() = this[SIGNOUT_ON_UNAUTHORIZED_CLIENT]
    val privateNetwork: Boolean get() = this[PRIVATE_NETWORK]
    val decisionResendHours: Int get() = this[DECISION_RESEND_HOURS]
    val privateNetworkFallback: Boolean get() = this[PRIVATE_NETWORK_FALLBACK]
    val privateNetworkPins: List<String> get() = this[PRIVATE_NETWORK_PINS]
    val hrAttendanceOnPhone: Boolean get() = this[HR_ATTENDANCE_ON_PHONE]
    val fenceTimes: Boolean get() = this[FENCE_TIMES]
    val fenceShiftMarginMinutes: Int get() = this[FENCE_SHIFT_MARGIN_MINUTES]
    val fenceKeepDays: Int get() = this[FENCE_KEEP_DAYS]
    val tasksSoonDays: Int get() = this[TASKS_SOON_DAYS]
    val faceCountWindowDays: Int get() = this[FACE_COUNT_WINDOW_DAYS]
    val speedRecord: Boolean get() = this[SPEED_RECORD]
    val boundaryCornerPoints: Boolean get() = this[BOUNDARY_CORNER_POINTS]
    val boundaryCornerOffsetMaxM: Int get() = this[BOUNDARY_CORNER_OFFSET_MAX_M]
    val boundaryCornerOffsetManualMaxM: Int get() = this[BOUNDARY_CORNER_OFFSET_MANUAL_MAX_M]
    val boundaryCornerMinStood: Int get() = this[BOUNDARY_CORNER_MIN_STOOD]

    companion object {
        /** A plain web domain: small letters, digits, dots and dashes, with a dot, no empty part. No regex (E20). */
        private fun domain(text: String): Boolean =
            text.length <= 253 && '.' in text && text.all { it in 'a'..'z' || it in '0'..'9' || it == '.' || it == '-' } &&
                text.split('.').all { part -> part.isNotEmpty() && !part.startsWith('-') && !part.endsWith('-') }

        val ATTENDANCE_UNAPPROVED = OneOf("attendance_unapproved_shown_as", "B30", "A check-in not yet approved is shown as", "waiting", listOf("waiting", "present"))
        // Off until Release 2 (P145, walk R14): applying goes through HRMS's own Leave Application, not built yet.
        val LEAVE_APPLY = YesNo("leave_apply", "B32", "Apply for leave from the app", false)
        val OWN_REQUEST_FINGERPRINT = YesNo("own_request_fingerprint", "B33", "Fingerprint to send or cancel one's own request", false)
        val PAYSLIPS = YesNo("payslips", "B35", "Payslips in the app", true)
        val CHAT_ONE_TO_ONE = YesNo("chat_one_to_one", "B36", "One-to-one chats", false)

        /** The server says per room who may post (`Room.mayPost`); the app keeps only the default, to show it. */
        val CHAT_ANNOUNCEMENT_POSTERS = Texts("chat_announcement_posters", "B37", "Who may post in the announcements room (the company system decides per room: every member, unless it says otherwise)", listOf("HR User", "Management"), what = "roles")
        val CHAT_PIN_ANNOUNCEMENTS = YesNo("chat_pin_announcements", "B38", "The announcements room is pinned", true)
        val CHAT_PINNED_ROOMS = Texts("chat_pinned_rooms", "B38", "Other pinned rooms", emptyList(), what = "room IDs")
        val CHAT_OWN_SITE_FIRST = YesNo("chat_own_site_first", "B38", "The person's own site first", true)
        val CHAT_ARCHIVE_HOURS = Whole("chat_archive_hours", "B39", "Conversations archived after", 72, 1, 720, "hours")
        val CHAT_KEEP_DAYS = Whole("chat_keep_days", "B39", "Chat kept on the phone", 7, 1, 30, "days")
        val CHAT_MAKE_TASK = OneOf("chat_make_task", "B40", "\"Make a task\" from a message", "managers", listOf("nobody", "managers"))
        val MAIL_SAVE_ATTACHMENTS = YesNo("mail_save_attachments", "B41", "Save mail attachments to the phone", false)

        /** Empty until the server says: then every mail is "Outside", the careful way round. */
        val MAIL_COMPANY_DOMAINS = Texts("mail_company_domains", "B42", "Company mail domains", emptyList(), lower = true, valid = ::domain, what = "domains")

        /** The modules a phone may show (A12: More and its own screens always stay). Drive is not built yet. */
        val MODULE_NAMES = listOf("cockpit", "tasks", "inbox", "chat", "mail", "hr", "drive")
        val MODULES = Texts("modules", "B43", "Modules on", listOf("cockpit", "tasks", "inbox", "chat", "mail", "hr"), options = MODULE_NAMES)
        val LOCK_AWAY_MINUTES = Whole("lock_away_minutes", "B44", "Fingerprint asked again after away", 3, LockRules.FEWEST_AWAY_MINUTES, LockRules.MOST_AWAY_MINUTES, "minutes", toNearestLimit = true)
        val LOCK_MISSES = Whole("lock_misses", "B45", "Misses before the key is erased", 5, LockRules.FEWEST_MISSES, LockRules.MOST_MISSES, "misses", toNearestLimit = true)
        val OFFLINE_LOCK_HOURS = Whole("offline_lock_hours", "B46", "Without a connection the app locks after", 12, LockRules.FEWEST_OFFLINE_HOURS, LockRules.MOST_OFFLINE_HOURS, "hours", toNearestLimit = true)
        val REMIND_HOURS = Whole("remind_hours", "B47", "\"Remind me later\" for approvals", 2, 1, 24, "hours")
        val LANGUAGE = OneOf("language", "B49", "Language", "en", listOf("en"))
        val TASKS_SMALL_STEP_FINGERPRINT = YesNo("tasks_small_step_fingerprint", "B50", "Tasks: fingerprint on small steps (start, waiting, a task for oneself)", false)
        val TASK_COUNT_PARTS = listOf("overdue", "today", "to_confirm")
        val TASKS_COUNT = Texts("tasks_count", "B51", "Tasks: what the number on the bar counts", TASK_COUNT_PARTS, options = TASK_COUNT_PARTS)

        // Team marking by face (P155, the owner, #225, 1 Dec 2026): the server's names, from the face download's `limits`.
        val PICKS_BEFORE_BLOCK = Whole("picks_before_block", "B53", "Faces: picks of one worker's name before picking is blocked", 5, 1, 20, "picks")
        val DAYS_WITHOUT_SYNC_STOP = Whole("days_without_sync_stop", "B55", "A phone that has not been online for this long marks nobody, by face or by hand", 2, 1, 3, "days")
        val FAILED_CHECKS_MARK_BY_HAND = Whole("failed_checks_mark_by_hand", "B23", "Marking by hand (or picking a name) only after this many failed face checks in one capture session", 5, 1, 5, "failed checks")
        val HAND_MARKS_BEFORE_REREGISTRATION = Whole("hand_marks_before_reregistration", "B57", "Hand marks of one worker in a rolling 7 days that open re-registration", 3, 3, 5, "hand marks")
        val HAND_MARK_REVIEW_PERCENT = Whole("hand_mark_review_percent", "B54", "A supervisor whose hand marks pass this share of a week's marks goes on review (counted by the company system)", 10, 5, 15, "percent")

        // S1 (3da0443): the server's own table, names and ranges as it sends them.
        val LOCATION_MAX_AGE_MINUTES = Whole("location_max_age_minutes", "B58", "A place may be this old at a check-in, check-out or mark", 5, 1, 30, "minutes")
        val PHOTO_MAX_SIDE_PX = Whole("photo_max_side_px", "B59", "The longest side of a photo sent", 1280, 640, 1920, "px")
        val KEY_UNUSED_DAYS = Whole("key_unused_days", "B60", "Sign in again after the app was not opened for", 7, 1, 90, "days", toNearestLimit = true)
        val AUTO_CHECK_OUT_HOURS = Whole("auto_check_out_hours", "B61", "Automatic check-out after a check-in (the company system's)", 12, 1, 24, "hours")
        val TRACE_VISIBLE_TO = OneOf("trace_visible_to", "B62", "Who sees a task's history (the company system's)", "admin", listOf("admin", "all"))
        val DATE_FORMATS = listOf("dd-MMM-yy", "d MMM yyyy", "dd-MM-yyyy", "dd/MM/yyyy", "yyyy-MM-dd")
        val DATE_FORMAT = OneOf("date_format", "B63", "How dates are written", "dd-MMM-yy", DATE_FORMATS)
        val TIME_FORMAT = OneOf("time_format", "B64", "How times are written", "24h", listOf("24h", "12h"))
        /** The owner's switch (round 8): an own check-in without signal is kept on the phone and sent later (core `Outbox`). */
        val CHECK_IN_OFFLINE_ALLOWED = YesNo("check_in_offline_allowed", "B67", "Own check-in without signal, kept on the phone and sent later", true)

        /** A late save (contract cc5065183fe5, API.md "A late save"): kept on the phone and sent within this many days of being made. */
        val LATE_SAVE_MAX_DAYS = Whole("late_save_max_days", "B68", "A save without signal is sent within", 7, 1, 30, "days")

        // Round 8: second devices only on the key phone's network; this phone's heartbeat (`Heartbeat`).
        val SAME_NETWORK_RULE = YesNo("same_network_rule", "B65", "Second devices only on the key phone's network", false)
        val SAME_NETWORK_CHECK_MINUTES = Whole("same_network_check_minutes", "B66", "The key phone checks in with the company system every", 15, 15, 30, "minutes")

        /**
         * The MD's switches (b65, 9 Dec 2026; not in the contract yet: until the server sends them, the defaults hold).
         * B69: "Yes, it is <name>" for a team photo on the phone (`FaceQueue`); the server still decides each approval.
         * B70: a token answer `unauthorized_client` ends the sign-in (`SignIn.tokens`, S35); no: kept, as no answer.
         */
        val FACE_APPROVE_ON_PHONE = YesNo("face_approve_on_phone", "B69", "Project managers approve team photos on the phone", false)
        val SIGNOUT_ON_UNAUTHORIZED_CLIENT = YesNo("signout_on_unauthorized_client", "B70", "Sign people out when the login service stops accepting this app", false)

        /** B71 (b94, stage 1; our proposal, not in the owner's contract yet): the app joins the private network (core `PrivateNetwork`); no: exactly as before. */
        val PRIVATE_NETWORK = YesNo("private_network", "B71", "Phones connect through the company's private network", false)

        /**
         * B73, B74 (b108, private network stage 3; our proposal, not in the owner's contract yet: the defaults hold until
         * the server sends them). B73: while the node is not joined, the app uses the normal route (yes, as before) or
         * holds its calls to the server (no). B74: the pins of the tunnel's certificate, current and next (core
         * `PrivateNetwork.pins`, read from the company system only).
         * OWNER-AGENT: B73's name and default (yes until the public address is switched off, #225 3f); B74's name and
         * which certificate's key is pinned (#225 3e).
         * OWNER-AGENT: with B73 no and the phone not joined for longer than B72 (`decision_resend_hours`, 24 h), kept signed
         * approvals run out exactly as without signal (#225 3f): is that what the owner wants?
         */
        val PRIVATE_NETWORK_FALLBACK = YesNo("private_network_fallback", "B73", "Use the normal connection while the company network is not joined", true)
        val PRIVATE_NETWORK_PINS = Texts("private_network_pins", "B74", "Certificate pins of the company network (current and next)", emptyList(), valid = PrivateNetwork::pinOk, what = "SHA-256 pins in base64")

        /** B72 (S10, owner only): how long a signed decision kept on the phone is sent again by itself (core `SignedDecision` SD7). */
        val DECISION_RESEND_HOURS = Whole("decision_resend_hours", "B72", "Approvals kept on the phone are sent again by themselves for", 24, 1, 72, "hours")

        /**
         * B75 (owner-only on the server, Q4 on #383): HR marks and corrects an employee's day on the key phone; no: People
         * in HR offers neither "Mark a day" nor "Correct this day" (core HrWrites HW13). The server refuses either way.
         */
        val HR_ATTENDANCE_ON_PHONE = YesNo("hr_attendance_on_phone", "B75", "HR marks and corrects days on the phone", false)

        /**
         * B76-B78 (P288, owner, 17 Dec 2026; core `FenceTimes`): the owner's switch for site entry and exit times, the
         * minutes around a shift in which they are recorded, and the days they are kept (a missed check-in can be claimed
         * only within them). The server applies all three again.
         */
        val FENCE_TIMES = YesNo("fence_times", "B76", "Site entry and exit times for a missed check-in", false)
        val FENCE_SHIFT_MARGIN_MINUTES = Whole("fence_shift_margin_minutes", "B77", "Site entry and exit times are recorded before and after a shift for", 30, 0, 180, "minutes")
        val FENCE_KEEP_DAYS = Whole("fence_keep_days", "B78", "Site entry and exit times are kept for", 45, 1, 90, "days")
        // P310 (proposal 9, phase 1): one setting on the server for each value the phone held a copy of; ranges as the server's.
        val TASKS_SOON_DAYS = Whole("tasks_soon_days", "B83", "Tasks: days that count as \"due soon\" and \"this week\"", 7, 1, 30, "days")
        val FACE_COUNT_WINDOW_DAYS = Whole("face_count_window_days", "B84", "Faces: days hand marks are counted over", 7, 7, 30, "days")

        /** B85 (P336, owner only; the server's default is yes): this person's phone records its own call times. A server that does not send it takes none: no. */
        val SPEED_RECORD = YesNo("speed_record", "B85", "This phone records how fast the app works", false)

        /**
         * B79, B80 (P302, owner and MD, 19 Dec 2026): a site's edge recorded by tapping its corners (core BoundaryWalk
         * W27), and the longest typed distance to a corner nobody can reach (W29). The server refuses either way.
         */
        val BOUNDARY_CORNER_POINTS = YesNo("boundary_corner_points", "B79", "Site edges may be recorded by tapping the corners", true)
        val BOUNDARY_CORNER_OFFSET_MAX_M = Whole("boundary_corner_offset_max_m", "B80", "Longest typed distance from where one stands to a corner", 50, 5, 100, "m")

        /** B81 (P302, the owner's agent): with a direction picked by hand (about 22 degrees either way), only this far. */
        val BOUNDARY_CORNER_OFFSET_MANUAL_MAX_M = Whole("boundary_corner_offset_manual_max_m", "B81", "Longest typed distance to a corner without the compass", 15, 5, 30, "m")

        /** B82 (P302, #430): a corner walk needs this many corners stood on; typed ones do not count (the server refuses too). */
        val BOUNDARY_CORNER_MIN_STOOD = Whole("boundary_corner_min_stood", "B82", "Fewest corners stood on in a corner walk", 3, 3, 20, "corners")

        val ALL: List<Setting<*>> = listOf(
            ATTENDANCE_UNAPPROVED, LEAVE_APPLY, OWN_REQUEST_FINGERPRINT, PAYSLIPS,
            CHAT_ONE_TO_ONE, CHAT_ANNOUNCEMENT_POSTERS, CHAT_PIN_ANNOUNCEMENTS, CHAT_PINNED_ROOMS, CHAT_OWN_SITE_FIRST, CHAT_ARCHIVE_HOURS, CHAT_KEEP_DAYS, CHAT_MAKE_TASK,
            MAIL_SAVE_ATTACHMENTS, MAIL_COMPANY_DOMAINS,
            MODULES, LOCK_AWAY_MINUTES, LOCK_MISSES, OFFLINE_LOCK_HOURS, REMIND_HOURS, LANGUAGE,
            TASKS_SMALL_STEP_FINGERPRINT, TASKS_COUNT,
            PICKS_BEFORE_BLOCK, DAYS_WITHOUT_SYNC_STOP, FAILED_CHECKS_MARK_BY_HAND, HAND_MARKS_BEFORE_REREGISTRATION, HAND_MARK_REVIEW_PERCENT,
            LOCATION_MAX_AGE_MINUTES, PHOTO_MAX_SIDE_PX, KEY_UNUSED_DAYS, AUTO_CHECK_OUT_HOURS, TRACE_VISIBLE_TO, DATE_FORMAT, TIME_FORMAT,
            SAME_NETWORK_RULE, SAME_NETWORK_CHECK_MINUTES,
            CHECK_IN_OFFLINE_ALLOWED,
            LATE_SAVE_MAX_DAYS,
            FACE_APPROVE_ON_PHONE, SIGNOUT_ON_UNAUTHORIZED_CLIENT, PRIVATE_NETWORK, DECISION_RESEND_HOURS,
            PRIVATE_NETWORK_FALLBACK, PRIVATE_NETWORK_PINS, HR_ATTENDANCE_ON_PHONE,
            FENCE_TIMES, FENCE_SHIFT_MARGIN_MINUTES, FENCE_KEEP_DAYS,
            TASKS_SOON_DAYS, FACE_COUNT_WINDOW_DAYS, SPEED_RECORD,
            BOUNDARY_CORNER_POINTS, BOUNDARY_CORNER_OFFSET_MAX_M, BOUNDARY_CORNER_OFFSET_MANUAL_MAX_M, BOUNDARY_CORNER_MIN_STOOD,
        )

        val DEFAULTS: AppSettings = AppSettings(ALL.associate { it.key to it.default }, emptyMap())

        /**
         * The server's `bootstrap` → `settings` object, as plain values (a JSON array as a [List]). A missing or empty
         * value is the default; a wrong one is the default and a line in [ParsedSettings.problems]; never a crash.
         * A lock number outside its hard limits is the nearest limit, with a line in the problems.
         *
         * Read from org.json, `JSONObject.NULL` must become null and a `JSONArray` a [List] first, or every such value
         * reads as the wrong type: the app's `settingsMap` does that.
         */
        fun parse(map: Map<String, Any?>): ParsedSettings {
            val values = DEFAULTS.values.toMutableMap()
            val sources = mutableMapOf<String, SettingSource>()
            val problems = mutableListOf<String>()
            for (setting in ALL) {
                val raw = map[setting.key] ?: continue
                val value = setting.read(raw)
                val nearest = (setting as? Whole)?.nearest(raw)
                if (value == null && nearest != null) {
                    problems += "${setting.key}: $raw is outside ${setting.min} to ${setting.max}; the nearest limit (${setting.show(nearest)}) is used."
                    values[setting.key] = nearest
                    sources[setting.key] = SettingSource.SERVER
                } else if (value == null) {
                    problems += "${setting.key}: ${Format.short(raw.toString(), 60)} is not allowed (${setting.limits}); the default (${setting.show(setting.default)}) is used."
                } else {
                    values[setting.key] = value
                    sources[setting.key] = SettingSource.SERVER
                }
            }
            return ParsedSettings(AppSettings(values, sources), problems)
        }
    }
}
