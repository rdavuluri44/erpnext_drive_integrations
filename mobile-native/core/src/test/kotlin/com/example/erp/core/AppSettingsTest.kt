package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in AppSettings.kt (P rows, then one per setting). */
class AppSettingsTest {
    private val d = AppSettings.DEFAULTS

    private fun parse(vararg pairs: Pair<String, Any?>) = AppSettings.parse(mapOf(*pairs))

    /** The setting's value and whether a problem was noted, for one raw value. */
    private fun <T : Any> one(setting: Setting<T>, raw: Any?): Pair<T, Boolean> = parse(setting.key to raw).let { it.settings[setting] to it.problems.isNotEmpty() }

    /** Missing, a valid value, the edges, out of range, wrong type: the five ways of every S row. */
    private fun <T : Any> fiveWays(setting: Setting<T>, valid: Pair<Any, T>, edges: List<Pair<Any, T>>, outOfRange: List<Any>, wrongType: Any) {
        assertEquals("${setting.key} missing", setting.default to false, one(setting, null))
        assertEquals(SettingSource.DEFAULT, AppSettings.parse(emptyMap()).settings.source(setting))
        assertEquals("${setting.key} valid", valid.second to false, one(setting, valid.first))
        assertEquals(SettingSource.SERVER, parse(setting.key to valid.first).settings.source(setting))
        for ((raw, used) in edges) assertEquals("${setting.key} edge $raw", used to false, one(setting, raw))
        for (raw in outOfRange) assertEquals("${setting.key} out of range $raw", setting.default to true, one(setting, raw))
        assertEquals("${setting.key} wrong type", setting.default to true, one(setting, wrongType))
        assertEquals(SettingSource.DEFAULT, parse(setting.key to wrongType).settings.source(setting))
    }

    private fun yesNo(setting: YesNo) {
        val other = !setting.default
        fiveWays(setting, other to other, listOf((if (other) 1 else 0) to other, (if (other) 0 else 1) to setting.default), listOf(2, -1), "nein")
        // The server's own words (app_settings.py at 1dd261c8).
        assertEquals("${setting.key} as the server sends it", other to false, one(setting, if (other) "yes" else "no"))
    }

    private fun whole(setting: Whole, valid: Int) =
        fiveWays(setting, valid to valid, listOf(setting.min to setting.min, setting.max to setting.max), listOf(setting.min - 1, setting.max + 1), "${setting.default}")

    /** A lock number: like [whole], but one past a limit is that limit (and a problem), never the default. */
    private fun lock(setting: Whole, valid: Int) {
        fiveWays(setting, valid to valid, listOf(setting.min to setting.min, setting.max to setting.max), emptyList(), "${setting.default}")
        assertEquals(setting.min to true, one(setting, setting.min - 1))
        assertEquals(setting.max to true, one(setting, setting.max + 1))
        assertEquals(SettingSource.SERVER, parse(setting.key to setting.max + 1).settings.source(setting))
    }

    @Test
    fun p01EmptyIsDefaults() {
        val parsed = AppSettings.parse(emptyMap())
        assertEquals(emptyList<String>(), parsed.problems)
        for (setting in AppSettings.ALL) assertEquals(setting.key, setting.default, parsed.settings[setting])
    }

    @Test
    fun p02MissingKey() {
        val parsed = parse(AppSettings.REMIND_HOURS.key to 4)
        assertEquals(3, parsed.settings.lockAwayMinutes)
        assertEquals(SettingSource.DEFAULT, parsed.settings.source(AppSettings.LOCK_AWAY_MINUTES))
        assertEquals(emptyList<String>(), parsed.problems)
    }

    @Test
    fun p03NullIsMissing() {
        val parsed = parse(AppSettings.LOCK_MISSES.key to null)
        assertEquals(5, parsed.settings.lockMisses)
        assertEquals(emptyList<String>(), parsed.problems)
    }

    @Test
    fun p04UnknownKeyIgnored() {
        val parsed = parse("face_match_line" to 0.45, "something_new" to listOf(1, 2))
        assertEquals(emptyList<String>(), parsed.problems)
        for (setting in AppSettings.ALL) assertEquals(setting.default, parsed.settings[setting])
    }

    @Test
    fun p05WholeValid() = assertEquals(12 to false, one(AppSettings.REMIND_HOURS, 12))

    @Test
    fun p06WholeEdges() {
        assertEquals(1 to false, one(AppSettings.LOCK_AWAY_MINUTES, 1))
        assertEquals(30 to false, one(AppSettings.LOCK_AWAY_MINUTES, 30))
        assertEquals(30 to false, one(AppSettings.LOCK_AWAY_MINUTES, 30L))
    }

    @Test
    fun p07WholeOutOfRange() {
        assertEquals(2 to true, one(AppSettings.REMIND_HOURS, 0))
        assertEquals(2 to true, one(AppSettings.REMIND_HOURS, 25))
        assertEquals(2 to true, one(AppSettings.REMIND_HOURS, -5))
    }

    @Test
    fun p08WholeAsDecimal() {
        assertEquals(6 to false, one(AppSettings.LOCK_AWAY_MINUTES, 6.0))
        assertEquals(3 to true, one(AppSettings.LOCK_AWAY_MINUTES, 5.5))
    }

    @Test
    fun p09WholeWrongType() {
        for (raw in listOf<Any>("10", true, listOf(10), mapOf("value" to 10))) assertEquals("$raw", 72 to true, one(AppSettings.CHAT_ARCHIVE_HOURS, raw))
    }

    @Test
    fun p10HugeNumber() {
        for (raw in listOf<Any>(Long.MAX_VALUE, Long.MIN_VALUE, 1e300, Double.NaN, Double.POSITIVE_INFINITY, 4_294_967_301L)) {
            assertEquals("$raw", 2 to true, one(AppSettings.REMIND_HOURS, raw))
        }
    }

    @Test
    fun p11YesNo() {
        assertEquals(true to false, one(AppSettings.CHAT_ONE_TO_ONE, true))
        assertEquals(false to false, one(AppSettings.CHAT_ONE_TO_ONE, false))
    }

    @Test
    fun p12YesNoAsCheck() {
        assertEquals(true to false, one(AppSettings.CHAT_ONE_TO_ONE, 1))
        assertEquals(false to false, one(AppSettings.PAYSLIPS, 0L))
        assertEquals(false to true, one(AppSettings.CHAT_ONE_TO_ONE, 2))
        assertEquals(false to true, one(AppSettings.CHAT_ONE_TO_ONE, 1.0))
    }

    @Test
    fun p13YesNoAsTheServersWordsOnly() {
        assertEquals(true to false, one(AppSettings.OWN_REQUEST_FINGERPRINT, "yes"))
        assertEquals(false to false, one(AppSettings.PAYSLIPS, "no"))
        for (raw in listOf<Any>("Yes", " yes", "true", "1", "", listOf(true))) assertEquals("$raw", false to true, one(AppSettings.OWN_REQUEST_FINGERPRINT, raw))
    }

    @Test
    fun p14OneOfValid() = assertEquals("nobody" to false, one(AppSettings.CHAT_MAKE_TASK, "  nobody "))

    @Test
    fun p15OneOfUnknown() {
        // "everyone" is not a choice: the server lets only managers make a task from a message (#169).
        for (raw in listOf<Any>("Managers", "everyone", "admins", "", 2)) assertEquals("$raw", "managers" to true, one(AppSettings.CHAT_MAKE_TASK, raw))
    }

    @Test
    fun p16ListValid() {
        assertEquals(listOf("chat", "mail") to false, one(AppSettings.MODULES, listOf("chat", " mail", "chat")))
        assertEquals(listOf("example.com", "site.example.in") to false, one(AppSettings.MAIL_COMPANY_DOMAINS, listOf("Example.COM", "site.example.in")))
    }

    @Test
    fun p17EmptyList() = assertEquals(emptyList<String>() to false, one(AppSettings.MODULES, emptyList<String>()))

    @Test
    fun p18ListBadItem() {
        val all = AppSettings.MODULES.default
        for (raw in listOf<Any>(listOf("chat", "games"), listOf("chat", " "), listOf("chat", 5), listOf("chat", null))) assertEquals("$raw", all to true, one(AppSettings.MODULES, raw))
        for (bad in listOf("example", "exa mple.com", "-x.com", "x..com", "exämple.com", "x.com.", "a@x.com")) {
            assertEquals(bad, emptyList<String>() to true, one(AppSettings.MAIL_COMPANY_DOMAINS, listOf("example.com", bad)))
        }
    }

    @Test
    fun p19ListWrongType() {
        for (raw in listOf<Any>("chat,mail", 1, mapOf("chat" to true))) assertEquals("$raw", AppSettings.MODULES.default to true, one(AppSettings.MODULES, raw))
    }

    @Test
    fun p20ListTooLong() {
        val many = (1..51).map { "room-$it" }
        assertEquals(emptyList<String>() to true, one(AppSettings.CHAT_PINNED_ROOMS, many))
        assertEquals(many.take(50) to false, one(AppSettings.CHAT_PINNED_ROOMS, many.take(50)))
    }

    @Test
    fun p21SecurityLimits() {
        // Asking for looser than allowed gets the loosest allowed, never beyond; stricter than allowed, the strictest.
        val looser = parse(AppSettings.LOCK_AWAY_MINUTES.key to 60, AppSettings.LOCK_MISSES.key to 50, AppSettings.OFFLINE_LOCK_HOURS.key to 72)
        assertEquals(30, looser.settings.lockAwayMinutes)
        assertEquals(10, looser.settings.lockMisses)
        assertEquals(24, looser.settings.offlineLockHours)
        assertEquals(3, looser.problems.size)
        assertTrue(looser.problems[0], looser.problems[0].startsWith("lock_away_minutes: 60 is outside 1 to 30; the nearest limit (30 minutes) is used."))
        assertEquals(3 to true, one(AppSettings.LOCK_MISSES, 2))
        assertEquals(1 to true, one(AppSettings.LOCK_AWAY_MINUTES, 0))
        assertEquals(10 to true, one(AppSettings.LOCK_MISSES, Long.MAX_VALUE))
        // Within the limits it is used as sent; a wrong type is the default.
        assertEquals(3 to false, one(AppSettings.LOCK_MISSES, 3))
        assertEquals(1 to false, one(AppSettings.OFFLINE_LOCK_HOURS, 1))
        assertEquals(5 to true, one(AppSettings.LOCK_MISSES, "50"))
        assertEquals(3 to true, one(AppSettings.LOCK_AWAY_MINUTES, 60.5))
        // Only the lock does this: other numbers out of range are the default.
        assertEquals(72 to true, one(AppSettings.CHAT_ARCHIVE_HOURS, 9999))
        // The test-build preview cannot go past the limits either.
        assertNull(d.with(AppSettings.LOCK_AWAY_MINUTES, 31))
        // And the lock's own rules hold the limits for any caller.
        assertEquals(30 * 60_000L, LockRules.awayMs(600))
        assertEquals(60_000L, LockRules.awayMs(0))
        assertTrue(LockRules.erases(10, 99))
        assertTrue(LockRules.erases(3, 1))
        assertEquals(false, LockRules.erases(2, 1))
        assertEquals(10, LockRules.triesLeft(0, 99))
        assertEquals("Not signed. 2 tries left. After 3 misses in a row the key is erased.", LockRules.missWords(1, 0))
        assertTrue(LockRules.mustLock(0, 30 * 60_000L, awayMs = Long.MAX_VALUE))
        assertEquals(false, LockRules.mustLock(0, 59_999L, awayMs = 0))
    }

    @Test
    fun p22LimitsAreLockRules() {
        assertEquals(LockRules.MOST_AWAY_MINUTES, AppSettings.LOCK_AWAY_MINUTES.max)
        assertEquals(LockRules.FEWEST_MISSES, AppSettings.LOCK_MISSES.min)
        assertEquals(LockRules.MOST_MISSES, AppSettings.LOCK_MISSES.max)
        assertEquals(LockRules.MOST_OFFLINE_HOURS, AppSettings.OFFLINE_LOCK_HOURS.max)
        // The lock's rules use the setting's default.
        assertEquals("Not signed. 1 try left. After 5 misses in a row the key is erased.", LockRules.missWords(4))
        assertEquals("Not signed. 1 try left. After 3 misses in a row the key is erased.", LockRules.missWords(2, 3))
        assertTrue(LockRules.erases(3, 3))
        assertEquals(3 * 60_000L, LockRules.awayMs())
        // The owner's numbers of 27 November 2026: 3 minutes away, 5 misses, 12 hours (one site shift) without a connection.
        assertEquals(listOf(3, 5, 12), listOf(d.lockAwayMinutes, d.lockMisses, d.offlineLockHours))
    }

    @Test
    fun p23DefaultsValid() {
        assertEquals(AppSettings.ALL.size, AppSettings.ALL.map { it.key }.toSet().size)
        for (setting in AppSettings.ALL) {
            assertEquals(setting.key, setting.default, setting.read(setting.default))
            assertTrue(setting.key, setting.register.startsWith("B") && setting.title.isNotEmpty() && setting.limits.isNotEmpty())
        }
    }

    @Test
    fun p24OneBadOthersKept() {
        val parsed = parse(AppSettings.REMIND_HOURS.key to "two", AppSettings.CHAT_ONE_TO_ONE.key to true, AppSettings.LOCK_MISSES.key to 4)
        assertEquals(2, parsed.settings.remindHours)
        assertEquals(true, parsed.settings.chatOneToOne)
        assertEquals(4, parsed.settings.lockMisses)
        assertEquals(1, parsed.problems.size)
        assertTrue(parsed.problems[0], parsed.problems[0].startsWith("remind_hours: two is not allowed"))
    }

    @Test
    fun p25ChangeHere() {
        val changed = d.with(AppSettings.CHAT_ONE_TO_ONE, true)!!
        assertEquals(true, changed.chatOneToOne)
        assertEquals(SettingSource.THIS_PHONE, changed.source(AppSettings.CHAT_ONE_TO_ONE))
        assertEquals(false, d.chatOneToOne)
        assertNull(d.with(AppSettings.MODULES, listOf("games")))
        assertNull(d.with(AppSettings.CHAT_MAKE_TASK, "admins"))
    }

    @Test
    fun b30AttendanceUnapprovedShownAs() = fiveWays(AppSettings.ATTENDANCE_UNAPPROVED, "present" to "present", listOf(" waiting " to "waiting"), listOf("approved", "Present"), 1)

    @Test
    fun b32LeaveApply() = yesNo(AppSettings.LEAVE_APPLY)

    @Test
    fun b33OwnRequestFingerprint() = yesNo(AppSettings.OWN_REQUEST_FINGERPRINT)

    @Test
    fun b35Payslips() = yesNo(AppSettings.PAYSLIPS)

    @Test
    fun b36ChatOneToOne() = yesNo(AppSettings.CHAT_ONE_TO_ONE)

    @Test
    fun b37ChatAnnouncementPosters() = fiveWays(AppSettings.CHAT_ANNOUNCEMENT_POSTERS, listOf("HR User") to listOf("HR User"), listOf(emptyList<String>() to emptyList()), listOf(listOf(""), listOf("x".repeat(141))), "HR User")

    @Test
    fun b38ChatPinAnnouncements() = yesNo(AppSettings.CHAT_PIN_ANNOUNCEMENTS)

    @Test
    fun b38ChatPinnedRooms() = fiveWays(AppSettings.CHAT_PINNED_ROOMS, listOf("room-1") to listOf("room-1"), listOf(emptyList<String>() to emptyList()), listOf(listOf(""), listOf("a\nb")), "room-1")

    @Test
    fun b38ChatOwnSiteFirst() = yesNo(AppSettings.CHAT_OWN_SITE_FIRST)

    @Test
    fun b39ChatArchiveHours() = whole(AppSettings.CHAT_ARCHIVE_HOURS, 24)

    @Test
    fun b39ChatKeepDays() = whole(AppSettings.CHAT_KEEP_DAYS, 3)

    @Test
    fun b40ChatMakeTask() = fiveWays(AppSettings.CHAT_MAKE_TASK, "nobody" to "nobody", listOf(" managers " to "managers"), listOf("everyone", "admins"), true)

    @Test
    fun b41MailSaveAttachments() = yesNo(AppSettings.MAIL_SAVE_ATTACHMENTS)

    @Test
    fun b42MailCompanyDomains() = fiveWays(AppSettings.MAIL_COMPANY_DOMAINS, listOf("example.com") to listOf("example.com"), listOf(emptyList<String>() to emptyList()), listOf(listOf("not a domain")), "example.com")

    @Test
    fun b43Modules() = fiveWays(AppSettings.MODULES, listOf("chat") to listOf("chat"), listOf(emptyList<String>() to emptyList(), AppSettings.MODULE_NAMES to AppSettings.MODULE_NAMES), listOf(listOf("games")), "chat")

    @Test
    fun b44LockAwayMinutes() = lock(AppSettings.LOCK_AWAY_MINUTES, 2)

    @Test
    fun b45LockMisses() = lock(AppSettings.LOCK_MISSES, 4)

    @Test
    fun b46OfflineLockHours() = lock(AppSettings.OFFLINE_LOCK_HOURS, 4)

    @Test
    fun b47RemindHours() {
        whole(AppSettings.REMIND_HOURS, 4)
        assertEquals("Remind me in 2 hours", Alerts.remindLabel())
        assertEquals("Remind me in 1 hour", Alerts.remindLabel(1))
        assertEquals("You will be reminded in 1 hour, and again every hour while it waits.", Alerts.remindNote(1))
        assertEquals("You will be reminded in 4 hours, and again every 4 hours while it waits.", Alerts.remindNote(4))
    }

    @Test
    fun b49Language() = fiveWays(AppSettings.LANGUAGE, "en" to "en", listOf(" en " to "en"), listOf("hi"), 1)

    @Test
    fun b50TasksSmallStepFingerprint() = yesNo(AppSettings.TASKS_SMALL_STEP_FINGERPRINT)

    @Test
    fun b51TasksCount() = fiveWays(AppSettings.TASKS_COUNT, listOf("overdue") to listOf("overdue"), listOf(emptyList<String>() to emptyList()), listOf(listOf("late")), "overdue")

    @Test
    fun b53PicksBeforeBlock() = whole(AppSettings.PICKS_BEFORE_BLOCK, 3)

    @Test
    fun b55DaysWithoutSyncStop() {
        whole(AppSettings.DAYS_WITHOUT_SYNC_STOP, 1)
        assertEquals(2, AppSettings.DAYS_WITHOUT_SYNC_STOP.default)
        // The app's older face keys are gone: the server's names only (P155).
        assertEquals(emptyList<String>(), AppSettings.ALL.map { it.key }.filter { it in setOf("face_pick_limit", "face_watch_percent", "face_stop_days", "face_wipe_days") })
    }

    @Test
    fun b23FailedChecksMarkByHand() = whole(AppSettings.FAILED_CHECKS_MARK_BY_HAND, 3)

    @Test
    fun b57HandMarksBeforeReregistration() = whole(AppSettings.HAND_MARKS_BEFORE_REREGISTRATION, 4)

    @Test
    fun b54HandMarkReviewPercent() {
        whole(AppSettings.HAND_MARK_REVIEW_PERCENT, 12)
        // The owner's numbers of 1 December 2026 (P155): 5 picks, 2 days without a sync, 5 failed checks, 3 hand marks, 10 %.
        assertEquals(listOf(5, 2, 5, 3, 10), listOf(d.picksBeforeBlock, d.daysWithoutSyncStop, d.failedChecksMarkByHand, d.handMarksBeforeReregistration, d.handMarkReviewPercent))
    }

    /** A new task's due date is the server's rule, not a setting (B52 was removed). */
    @Test
    fun theDueDateOfANewTaskIsNotASetting() = assertEquals(emptyList<String>(), AppSettings.ALL.map { it.key }.filter { "due" in it })

    @Test
    fun p26ValuesNotConvertedFromJson() {
        // An array (not a List) and a nested object are the wrong type: the default and a problem, never a crash.
        val parsed = parse(AppSettings.MODULES.key to arrayOf("chat"), AppSettings.CHAT_PINNED_ROOMS.key to mapOf("a" to 1), AppSettings.REMIND_HOURS.key to Any())
        assertEquals(AppSettings.MODULES.default, parsed.settings.modules)
        assertEquals(emptyList<String>(), parsed.settings.chatPinnedRooms)
        assertEquals(2, parsed.settings.remindHours)
        assertEquals(3, parsed.problems.size)
    }

    /** Each setting by its server name: B38 has three, and each needs its own test. */
    @Test
    fun everySettingHasItsOwnTest() {
        val tested = AppSettingsTest::class.java.declaredMethods.map { it.name }.toSet()
        for (setting in AppSettings.ALL) {
            val name = setting.register.lowercase() + setting.key.split('_').joinToString("") { part -> part.replaceFirstChar { it.uppercaseChar() } }
            assertTrue("no test $name", name in tested)
        }
    }

    /** S1 (3da0443): the server's table, each setting with its five ways. */
    @Test
    fun b58LocationMaxAgeMinutes() = whole(AppSettings.LOCATION_MAX_AGE_MINUTES, 3)

    @Test
    fun b59PhotoMaxSidePx() = whole(AppSettings.PHOTO_MAX_SIDE_PX, 1024)

    @Test
    fun b60KeyUnusedDays() = lock(AppSettings.KEY_UNUSED_DAYS, 14)

    @Test
    fun b61AutoCheckOutHours() = whole(AppSettings.AUTO_CHECK_OUT_HOURS, 10)

    @Test
    fun b62TraceVisibleTo() = fiveWays(AppSettings.TRACE_VISIBLE_TO, "all" to "all", listOf(" all " to "all"), listOf("everyone", "All"), 1)

    @Test
    fun b63DateFormat() = fiveWays(AppSettings.DATE_FORMAT, "dd/MM/yyyy" to "dd/MM/yyyy", listOf("yyyy-MM-dd" to "yyyy-MM-dd", "d MMM yyyy" to "d MMM yyyy"), listOf("MM/dd/yyyy", "d MMMM yyyy"), 1)

    @Test
    fun b65SameNetworkRule() = yesNo(AppSettings.SAME_NETWORK_RULE)

    @Test
    fun b66SameNetworkCheckMinutes() = whole(AppSettings.SAME_NETWORK_CHECK_MINUTES, 20)

    @Test
    fun b67CheckInOfflineAllowed() = yesNo(AppSettings.CHECK_IN_OFFLINE_ALLOWED)

    @Test
    fun b68LateSaveMaxDays() = whole(AppSettings.LATE_SAVE_MAX_DAYS, 3)

    @Test
    fun b69FaceApproveOnPhone() = yesNo(AppSettings.FACE_APPROVE_ON_PHONE)

    @Test
    fun b70SignoutOnUnauthorizedClient() = yesNo(AppSettings.SIGNOUT_ON_UNAUTHORIZED_CLIENT)

    @Test
    fun b71PrivateNetwork() = yesNo(AppSettings.PRIVATE_NETWORK)

    /** S10: the resend window of a signed decision, from the start answer (never hard-coded once the server sends it). */
    @Test
    fun b72DecisionResendHours() = whole(AppSettings.DECISION_RESEND_HOURS, 12)

    @Test
    fun b73PrivateNetworkFallback() = yesNo(AppSettings.PRIVATE_NETWORK_FALLBACK)

    /** b108: the tunnel's pins, current and next; any item that is not a base64 SHA-256 refuses the whole list. */
    @Test
    fun b74PrivateNetworkPins() {
        val current = "C5+lpZ7tcVwmwQIMcRtPbsQtWLABXhQzejna0wHFr8M="
        val next = "A".repeat(43) + "="
        fiveWays(
            AppSettings.PRIVATE_NETWORK_PINS, listOf(current, next) to listOf(current, next), listOf(emptyList<String>() to emptyList()),
            listOf(listOf(current, "not-a-pin"), listOf(current.dropLast(1)), listOf("A".repeat(44)), listOf("AAAA" + "=".repeat(40))), current,
        )
    }

    /** Q4 on #383: off by default, so "Mark a day" is hidden until the owner turns it on. */
    @Test
    fun b75HrAttendanceOnPhone() {
        yesNo(AppSettings.HR_ATTENDANCE_ON_PHONE)
        assertFalse(AppSettings.DEFAULTS.hrAttendanceOnPhone)
        assertTrue(AppSettings.parse(mapOf("hr_attendance_on_phone" to "yes")).settings.hrAttendanceOnPhone)
    }

    /** P288: off until the owner switches it on; the margin and the keep days as the server's table. */
    @Test
    fun b76FenceTimes() {
        yesNo(AppSettings.FENCE_TIMES)
        assertFalse(AppSettings.DEFAULTS.fenceTimes)
        assertTrue(AppSettings.parse(mapOf("fence_times" to "yes")).settings.fenceTimes)
    }

    @Test
    fun b77FenceShiftMarginMinutes() = whole(AppSettings.FENCE_SHIFT_MARGIN_MINUTES, 60)

    @Test
    fun b78FenceKeepDays() = whole(AppSettings.FENCE_KEEP_DAYS, 30)

    // P310 (proposal 9, phase 1): each value the phone held a copy of is read from the server's one setting; today's
    // value stays the fallback for a server that does not send it, or sends it wrongly.
    @Test
    fun b83TasksSoonDays() {
        whole(AppSettings.TASKS_SOON_DAYS, 14)
        assertEquals(Tasks.SOON_DAYS, AppSettings.DEFAULTS.tasksSoonDays.toLong())
    }

    @Test
    fun b84FaceCountWindowDays() {
        whole(AppSettings.FACE_COUNT_WINDOW_DAYS, 14)
        assertEquals(FacePicks.WATCH_DAYS, AppSettings.DEFAULTS.faceCountWindowDays)
    }

    @Test
    fun b85SpeedRecord() = yesNo(AppSettings.SPEED_RECORD)

    /** P302: the corner way is on by default; the longest typed distance 50 m. */
    @Test
    fun b79BoundaryCornerPoints() {
        yesNo(AppSettings.BOUNDARY_CORNER_POINTS)
        assertTrue(AppSettings.DEFAULTS.boundaryCornerPoints)
    }

    @Test
    fun b80BoundaryCornerOffsetMaxM() = whole(AppSettings.BOUNDARY_CORNER_OFFSET_MAX_M, 30)

    /** P302: a direction picked by hand only up to 15 m by default. */
    @Test
    fun b81BoundaryCornerOffsetManualMaxM() = whole(AppSettings.BOUNDARY_CORNER_OFFSET_MANUAL_MAX_M, 10)

    /** P302 (#430): at least 3 corners stood on by default. */
    @Test
    fun b82BoundaryCornerMinStood() = whole(AppSettings.BOUNDARY_CORNER_MIN_STOOD, 5)

    @Test
    fun b64TimeFormat() = fiveWays(AppSettings.TIME_FORMAT, "12h" to "12h", listOf(" 12h " to "12h"), listOf("12", "am/pm"), 24)

    /** S1: every key as API.md's table sends it (the defaults, by their types): read without a single problem. */
    @Test
    fun s1_theServersWholeTableIsReadWithoutAProblem() {
        val parsed = AppSettings.parse(mapOf(
            "modules" to listOf("cockpit", "tasks", "inbox", "chat", "mail", "hr"), "lock_away_minutes" to 3, "lock_misses" to 5, "offline_lock_hours" to 12,
            "remind_hours" to 2, "language" to "en", "attendance_unapproved_shown_as" to "waiting", "own_request_fingerprint" to "no", "leave_apply" to "yes",
            "payslips" to "yes", "tasks_small_step_fingerprint" to "no", "tasks_count" to listOf("overdue", "today", "to_confirm"), "chat_one_to_one" to "no",
            "chat_announcement_posters" to listOf("HR User"), "chat_pin_announcements" to "yes", "chat_pinned_rooms" to emptyList<String>(), "chat_own_site_first" to "yes",
            "chat_archive_hours" to 72, "chat_keep_days" to 7, "chat_make_task" to "managers", "mail_save_attachments" to "no", "auto_check_out_hours" to 12,
            "location_max_age_minutes" to 5, "photo_max_side_px" to 1280, "key_unused_days" to 7, "trace_visible_to" to "admin", "date_format" to "d MMM yyyy",
            "time_format" to "24h", "check_in_offline_allowed" to "yes", "late_save_max_days" to 7, "match_line" to 0.45, "match_margin" to 0.05, "resembles_floor" to 0.3, "reregistration_attempts" to 3, "reregistration_days" to 7,
            "reregistration_min_hours" to 1, "attempt_window_minutes" to 10, "picks_before_block" to 5, "failed_checks_mark_by_hand" to 5,
            "hand_marks_before_reregistration" to 3, "hand_mark_review_percent" to 10, "days_without_sync_stop" to 2, "days_without_contact_wipe" to 7,
            "attestation_list_max_days" to 3, "adaptive_templates" to 3, "identify_per_hour" to 120, "capture_per_hour" to 120, "enrol_per_hour" to 40,
            "request_keep_days" to 90, "recheck_tries" to 3, "recheck_stale_minutes" to 5, "same_network_rule" to "no", "same_network_check_minutes" to 15, "speed_record" to "yes",
        ))
        assertEquals(emptyList<String>(), parsed.problems)
        assertEquals(5, parsed.settings.locationMaxAgeMinutes)
        assertEquals(1280, parsed.settings.photoMaxSidePx)
        assertEquals(7, parsed.settings.keyUnusedDays)
        assertEquals("d MMM yyyy", parsed.settings.dateFormat)
    }
}
