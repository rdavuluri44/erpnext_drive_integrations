package com.example.erp.core

/**
 * The rules of the fingerprint lock. Decided by the owner (26 November 2026: fingerprint only, 5 misses erase)
 * and, on 27 November 2026 (P50, "Phase 1 plan and owner decisions"): asked again after 3 minutes away, and
 * without a connection the app opens for 12 hours (one site shift). Since the
 * settings register (30 November 2026) those numbers are settings ([AppSettings] B44-B46) with these defaults;
 * the hard limits below are logic, so no setting can make the lock looser than them.
 */
object LockRules {
    /** The fewest and most misses in a row that may erase the key (B45 chooses within them). */
    const val FEWEST_MISSES = 3
    const val MOST_MISSES = 10

    /** Away from the app at most this long before the fingerprint is asked again (B44). */
    const val FEWEST_AWAY_MINUTES = 1
    const val MOST_AWAY_MINUTES = 30

    /** Without a connection the app opens for at most this long (B46; used from the sign-in part on). */
    const val FEWEST_OFFLINE_HOURS = 1
    const val MOST_OFFLINE_HOURS = 24

    /** Whatever a caller passes, the lock never goes past its hard limits. */
    private fun missLimit(max: Int) = max.coerceIn(FEWEST_MISSES, MOST_MISSES)

    fun triesLeft(misses: Int, max: Int = AppSettings.DEFAULTS.lockMisses): Int = missLimit(max).let { (it - misses).coerceIn(0, it) }

    /** What a miss says where a decision is signed; null before any miss. */
    fun missWords(misses: Int, max: Int = AppSettings.DEFAULTS.lockMisses): String? {
        if (misses <= 0) return null
        val left = triesLeft(misses, max)
        return "Not signed. " + (if (left == 1) "1 try left" else "$left tries left") + ". After ${missLimit(max)} misses in a row the key is erased."
    }

    /** [max] misses in a row erase the key; a match sets the count back to zero. */
    fun erases(misses: Int, max: Int = AppSettings.DEFAULTS.lockMisses): Boolean = misses >= missLimit(max)

    /** Away from the app this long (another app, screen off), and the fingerprint is asked again. */
    fun awayMs(minutes: Int = AppSettings.DEFAULTS.lockAwayMinutes): Long = minutes.coerceIn(FEWEST_AWAY_MINUTES, MOST_AWAY_MINUTES) * 60_000L

    /** Without a connection the app opens for this long after the last start answer (B46). */
    fun offlineMs(hours: Int = AppSettings.DEFAULTS.offlineLockHours): Long = hours.coerceIn(FEWEST_OFFLINE_HOURS, MOST_OFFLINE_HOURS) * 3_600_000L

    /**
     * B46: past the offline hours, nothing kept is shown until a new start answer (second review of 77597a1b, S1).
     * [answer] is the last start answer the server gave (null: none kept). Within one start of the phone the time since
     * boot decides. After a restart the phone's clock is believed only with automatic time on, not earlier than the last
     * use ([lastUseWall]) and within the hours of the server's own time at that answer; any doubt counts as due.
     */
    fun offlineDue(answer: UseMark?, now: UseMark, lastUseWall: Long?, autoTime: Boolean, hours: Int = AppSettings.DEFAULTS.offlineLockHours): Boolean {
        val limit = offlineMs(hours)
        if (answer == null) return true
        if (SignIn.sameStart(answer, now)) return now.sinceBootMs - answer.sinceBootMs > limit
        val server = answer.serverMs ?: return true
        return !autoTime || (lastUseWall != null && now.wallMs < lastUseWall) || now.wallMs - server > limit
    }

    /**
     * [leftAt] and [now] come from a clock that only runs forward and cannot be set by the person (time since the
     * phone started). A clock that went backwards means the phone restarted: locked.
     */
    fun mustLock(leftAt: Long?, now: Long, awayMs: Long = awayMs()): Boolean =
        leftAt != null && (now < leftAt || now - leftAt >= awayMs.coerceIn(FEWEST_AWAY_MINUTES * 60_000L, MOST_AWAY_MINUTES * 60_000L))
}
