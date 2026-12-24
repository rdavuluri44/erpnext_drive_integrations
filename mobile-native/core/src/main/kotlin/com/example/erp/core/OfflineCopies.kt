package com.example.erp.core

import java.security.MessageDigest
import java.time.LocalDateTime

/*
 * Offline copies for reading (b34; MD, 6 Dec 2026: "on the Samsung without internet every screen says No connection and
 * shows nothing"; CLAUDE.md goal 3 and rule 7). One mechanism for every covered screen: after a good, complete server
 * read, the answer is kept as received with the server's time of that answer, sealed in the app's safe under the data
 * key (app `KeptCopies`, core `Seal`); without a connection the kept copy is shown read-only with the time it is of, and
 * nothing that changes anything is sent. Past the offline hours (`LockRules.offlineDue`, B46: the same rule and clocks as
 * the lock) no copy is shown anywhere until the server answers again. Wiped with everything else the app wipes.
 *
 * Path table (one test per row in OfflineCopiesTest, named by its number):
 *
 * | #    | Part                     | Valid row                                                  | Invalid row / edge                                   |
 * |------|--------------------------|------------------------------------------------------------|------------------------------------------------------|
 * | OC1  | kept after a good read   | a 2xx answer of a listed call, the screen's read whole:    | not a listed call: never kept                        |
 * |      |                          | kept with the server's time                                |                                                      |
 * | OC2  | not kept                 |                                                            | a refusal (4xx), a failure (5xx), no connection, an  |
 * |      |                          |                                                            | answer the screen could not read, part of a read     |
 * | OC3  | shown on no connection   | no connection and a kept copy: the copy, its time, and the |                                                      |
 * |      |                          | line "No connection. Shown as of today, 10:42."            |                                                      |
 * | OC4  | not shown on a refusal   |                                                            | 401, 403 `not_allowed`, a 5xx: the answer itself,    |
 * |      |                          |                                                            | never the copy                                       |
 * | OC5  | hidden past the hours    |                                                            | offline hours due: no copy, the no-connection answer |
 * | OC6  | shown again              | only after a fresh start answer (the hours count again)    | the phone's clock alone never shows it again         |
 * | OC7  | wiped                    | sign-out, another person, the server's ending, key erase   | (app `KeptCopies.wipe`, with `Safe.wipe`)            |
 * | OC8  | another user's copy      | each copy is named by the user (case ignored) and the call |                                                      |
 * |      |                          | with its arguments; the name is a hash, never the text     | another user, another argument: another name         |
 * | OC9  | size caps                | one copy up to [COPY_MAX] characters, all up to            | a larger copy: not kept (and the older one goes);    |
 * |      |                          | [TOTAL_MAX]: the oldest go first                           | the newest is never dropped for the cap              |
 * | OC10 | never kept               | payslips (`frappe.client.get_list` of Salary Slip), pay    | photos and faces, request IDs' states, sign-up and   |
 * |      |                          | details (`my_pay_details`)                                 | number checks, a field named like a token or secret  |
 * | OC11 | a copy's server clock    | the server's time fields of a kept answer are not handed   |                                                      |
 * |      |                          | on: a copy is never the server's clock now                 |                                                      |
 * | OC12 | a read past its time     | (b55) the line says "No answer in time." (the phone may    | with a copy: "No answer in time. Shown as of today,  |
 * |      |                          | have signal), never "No connection."                       | 10:42."                                              |
 * | OC13 | no amounts (P141, owner  | a Cockpit figure whose card counts (`function` "Count" in  | any other figure (a sum, an average, a function that |
 * |      | 1 Dec 2026)              | the `doc` it is asked with): kept, shown offline           | is missing, unknown or unreadable): never kept; its  |
 * |      |                          |                                                            | row says "Not read" and why; the figures kept before |
 * |      |                          |                                                            | this rule go once (app `KeptCopies.dropOldFigures`)  |
 */
object OfflineCopies {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."

    /**
     * OC1, OC10: the only calls whose answers are kept, each one a screen's read of what the person already sees there:
     * Cockpit's cards and figures, Tasks (mine, the board, the people, one task), Inbox (waiting, HR's confirmations, team
     * requests, what one attendance entry), My attendance and My team (start answer, days, team sheets, records), HR
     * (balances, leave requests, holidays), and the other sign-ins. Never payslips or pay, never photos or faces, never
     * request states, sign-up or number checks: none of them is here.
     */
    val KEPT: Set<String> = setOf(
        SignIn.BOOTSTRAP,
        Cockpit.CARDS, Cockpit.GET_RESULT,
        Tasks.MINE, Tasks.BOARD, Tasks.PEOPLE, Tasks.TASK,
        Approvals.WAITING, Approvals.HR_CONFIRMATIONS, Approvals.ENTRY, TeamDecisions.LIST,
        HR + "my_attendance", HR + "team", HR + "my_records",
        HrRead.BALANCES, HrRead.REQUESTS, LeaveSend.MINE, HrRead.HOLIDAYS,
        Sessions.LIST,
    )

    /** OC9: the most characters one kept copy may have, and all of them together. */
    const val COPY_MAX = 256 * 1024
    const val TOTAL_MAX = 2 * 1024 * 1024

    /** OC11: the server's clock in an answer; a copy hands neither on (a clock from the past is not the server's now). */
    val CLOCK_FIELDS = setOf("server_now", "server_now_utc")

    /** OC10: an answer with a field named like one of these is never kept (belt and braces: no listed call sends one). */
    private val SECRET_WORDS = listOf("token", "secret", "password", "otp")

    /** OC3: why a screen shows a copy: no connection, or (an Inbox row) HR's part of the live list could not be read. */
    enum class Why { NO_CONNECTION, HR_NOT_READ, LATE }

    /** OC3: the one line at the top of a screen shown from a copy; [at] the server's time of the kept answer. */
    fun line(at: LocalDateTime, now: LocalDateTime, why: Why = Why.NO_CONNECTION): String {
        val words = when (why) {
            Why.NO_CONNECTION -> "No connection."
            Why.HR_NOT_READ -> "Check-ins waiting for HR could not be read."
            Why.LATE -> LATE
        }
        return "$words Shown as of ${Format.inSentence(at, now)}."
    }

    /** OC12: a screen's read that did not end in time (app `OfflineReads`), with or without a copy. */
    const val LATE = "No answer in time."

    /** OC5: past the offline hours, said where a copy was on screen. */
    const val HIDDEN = "No connection for too long. What this phone kept is hidden until the company system answers again."

    /**
     * OC1, OC10, OC13: whether this call's answer may be kept at all. [function]: for a Cockpit figure, the function in the
     * `doc` it is asked with, which is the one ERPNext runs; only a count is certainly no amount.
     */
    fun keeps(method: String, args: Map<String, String?>, function: String? = null): Boolean =
        method in KEPT && (method != Cockpit.GET_RESULT || function == Cockpit.COUNT) && args["doctype"]?.trim()?.equals("Salary Slip", ignoreCase = true) != true

    /**
     * OC8: the copy's name in the safe: the user (case ignored), the call and its arguments in a fixed order, hashed, so
     * the file names nobody and no argument, and one user's copy is never another's.
     */
    fun name(user: String, method: String, args: Map<String, String?>): String {
        val text = buildString {
            append(user.trim().lowercase()).append('\n').append(method)
            for ((key, value) in args.toSortedMap()) append('\n').append(key).append('=').append(value ?: "\u0000")
        }
        return "copy-" + MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }
    }

    /** OC1, OC2, OC10: the fields to keep from [reply]: a 2xx answer without a secret-like field; else null. */
    fun keepable(reply: Reply): Map<String, String?>? {
        val answer = reply as? Reply.Answer ?: return null
        if (answer.status !in 200..299) return null
        if (answer.fields.keys.any { key -> SECRET_WORDS.any { key.contains(it, ignoreCase = true) } }) return null
        return answer.fields
    }

    /** OC9: a written copy of [chars] characters fits on its own. */
    fun fits(chars: Int): Boolean = chars in 1..COPY_MAX

    /**
     * OC3 to OC5, OC11: what the screen gets for [live]: on no connection, the kept [copy] (its fields without the server's
     * clock) and its time, unless the offline hours are due ([hidden]); anything else, the live answer itself and no time.
     */
    fun answer(live: Reply, copy: Copy?, hidden: Boolean): Pair<Reply, Long?> =
        if (live is Reply.NoConnection && copy != null && !hidden) Reply.Answer(200, fields = copy.fields - CLOCK_FIELDS) to copy.at
        else live to null

    /**
     * OC9: which copies go so that all of them fit in [max]: the oldest first, never [keep] (the one just written).
     * [kept]: each copy's name with its time and size.
     */
    fun drop(kept: Map<String, Pair<Long, Int>>, keep: String, max: Int = TOTAL_MAX): List<String> {
        var total = kept.values.sumOf { it.second.toLong() }
        val gone = mutableListOf<String>()
        for ((name, entry) in kept.entries.filter { it.key != keep }.sortedBy { it.value.first }) {
            if (total <= max) break
            total -= entry.second
            gone += name
        }
        return gone
    }
}

/** One kept answer: its fields as the connection read them, and the server's time of that answer (ms since 1970). */
data class Copy(val at: Long, val fields: Map<String, String?>)
