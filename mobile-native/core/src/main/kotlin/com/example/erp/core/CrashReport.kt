package com.example.erp.core

import java.time.Instant
import java.time.temporal.ChronoUnit

/*
 * Crash reports (P150; owner, 1 December 2026: sent only to our own server): `phone_app.api.report_crash`, for a
 * signed-in person only, one report per crash, sent at the next start after the app died. The report says that the
 * app failed, where in its own code and on which screen (a fixed code name such as `COCKPIT`, never what was on it),
 * never who used it or what they entered or saw: the fields are exactly the server's list (phone_app README at #218
 * 1dd261c8), and the stack holds only the exception's class (never its message, which can carry a name, a number or
 * an address) and the frames of this app's own code (a freeze of the platform's own code: its main thread's frames).
 *
 * Path table (one test per row in CrashReportTest; the phone's side in AccountTest):
 *
 * | #   | Way in                                                        | What is sent or kept                                     |
 * |-----|---------------------------------------------------------------|----------------------------------------------------------|
 * | C1  | an uncaught exception with a message holding personal data   | the class only; no message, no other text                |
 * | C2  | frames of other code (the platform, libraries)                | left out; only `com.example.erp.` frames, at most 20     |
 * | C3  | a cause ("Caused by:"), a cycle of causes                     | each cause's class and own frames, at most 4, once each  |
 * | C4  | the fields                                                    | exactly report_id, kind, app_version, app_build,         |
 * |     |                                                               | android_sdk, device, occurred_at, stack; numbers as      |
 * |     |                                                               | numbers; the time in UTC to the second                   |
 * | C5  | the phone's maker and model                                   | "Maker Model"; a value the server would refuse (another  |
 * |     |                                                               | character, too long) is left out, never changed          |
 * | C6  | the answer: accepted, or a repeat (`repeated: true`)          | the kept report goes                                     |
 * | C7  | no answer, signed out, the server failed, `in_progress`,      | kept for the next start                                  |
 * |     | `crash_rate_limited`, `not_available`, `not_signed_in`        |                                                          |
 * | C8  | any other refusal (`crash_invalid`, `crash_too_large`,        | the kept report goes: it would be refused again          |
 * |     | `crash_field_not_allowed`, `request_id_mismatch`, `not_allowed`) |                                                       |
 * | C9  | a second crash before the first was sent                      | one report kept: the newest                              |
 * | C10 | nobody signed in                                              | nothing is sent; the report waits for a sign-in          |
 * | C11 | the screen on show (`screen`)                                 | its fixed code name; one the server would refuse (another |
 * |     |                                                               | character, three digits in a row, too long) is left out  |
 * | C12 | a freeze (ANR, kind `anr`), with the phone's trace file       | [ANR] and the main thread's own frames (at most 20; none |
 * |     |                                                               | of the app's: its first 40), as names and file:line; no  |
 * |     |                                                               | other thread, lock, address, native line or other text   |
 * | C13 | a native crash (kind `native`)                                | [NATIVE] only: the phone's tombstone is not read         |
 *
 * C14 to C17 (the phone's own record of how the app ended, Android 11 and later: kinds, once each, a sign-out, below
 * Android 11) are the phone's side, in CrashesTest.
 */
object CrashReport {
    const val METHOD = "erpnext_drive_integrations.phone_app.api.report_crash"

    /** This app's own code: only these frames are sent. */
    const val OWN = "com.example.erp."
    const val MOST_FRAMES = 20
    const val MOST_CAUSES = 4
    const val MOST_ANR_FRAMES = 40

    /** C12, C13: the first line of a freeze and of a native crash: the phone's own name for how the app ended. */
    const val ANR = "android.app.ApplicationExitInfo.REASON_ANR"
    const val NATIVE = "android.app.ApplicationExitInfo.REASON_CRASH_NATIVE"

    /** The server's `screen` (crash_rules.py): 1 to 60 of letters, digits and `. _ -`, never three digits in a row. */
    private val SCREEN = Regex("[A-Za-z0-9_.-]{1,60}")
    private val DIGITS = Regex("""\d{3}""")

    /** C11: a screen's code name, or null (left out) when the server would refuse it. */
    fun screen(code: String?): String? = code?.takeIf { SCREEN.matches(it) && !DIGITS.containsMatchIn(it) }

    /** The server's `device` (crash_rules.py): 1 to 60 of letters, digits, spaces and `. _ ( ) + -`. */
    private fun deviceChar(c: Char) = c in 'A'..'Z' || c in 'a'..'z' || c in '0'..'9' || c in " ._()+-"

    /** C5: `Build.MANUFACTURER + " " + Build.MODEL`, or null (left out) when the server would refuse it. */
    fun device(manufacturer: String?, model: String?): String? =
        listOfNotNull(manufacturer?.trim()?.takeIf { it.isNotEmpty() }, model?.trim()?.takeIf { it.isNotEmpty() }).joinToString(" ")
            .takeIf { it.length in 1..60 && it.all(::deviceChar) }

    /** One frame as the server keeps it: `\tat class.method(File.kt:12)`. */
    private fun frame(e: StackTraceElement): String {
        val where = when {
            e.isNativeMethod -> "Native Method"
            e.fileName == null -> "Unknown Source"
            e.lineNumber >= 0 -> "${e.fileName}:${e.lineNumber}"
            else -> e.fileName
        }
        return "\tat ${e.className}.${e.methodName}($where)"
    }

    /** C1 to C3: the exception's class and each cause's, with this app's own frames only. Never a message. */
    fun stack(error: Throwable, own: String = OWN): String {
        val lines = mutableListOf<String>()
        val seen = mutableSetOf<Throwable>()
        var current: Throwable? = error
        var depth = 0
        while (current != null && depth <= MOST_CAUSES && seen.add(current)) {
            lines += (if (depth == 0) "" else "Caused by: ") + current.javaClass.name
            current.stackTrace.filter { it.className.startsWith(own) }.take(MOST_FRAMES).mapTo(lines, ::frame)
            current = current.cause
            depth++
        }
        return lines.joinToString("\n")
    }

    /** A frame line of the phone's trace file: the same names the server keeps (crash_rules.py `FRAME`). */
    private val TRACE_FRAME = Regex("""\s*at (-?[A-Za-z_$][\w$-]*(?:\.-?[A-Za-z_$][\w$-]*)+(?:\.<init>|\.<clinit>)?)\((.*)\)\s*""")
    private val TRACE_PLACE = Regex("""[\w$-]+\.(?:kt|java):\d{1,6}""")

    /** How far into the trace file the main thread is looked for: it is the first thread Android writes. */
    private const val TRACE_LINES = 2000

    /** At most this much of the trace file is read (the app's side caps the bytes; this caps the lines). */
    const val TRACE_BYTES = 64 * 1024

    /**
     * C12: of the phone's trace file of a freeze, the main thread's frames only (from its `"main"` line to the next
     * blank line or thread), each as `at class.method(File.kt:12)`; any other line (locks, addresses, native lines,
     * the other threads) is never read into the report. The file is read only that far. As for a crash (C2), only
     * this app's own frames (at most 20); a freeze without any (the platform's own code blocked) keeps the first 40.
     */
    fun anrStack(trace: Sequence<String>): String {
        val frames = mutableListOf<String>()
        var main = false
        for (line in trace.take(TRACE_LINES)) {
            if (!main) {
                main = line.startsWith("\"main\" ")
                continue
            }
            if (line.isBlank() || line.startsWith("\"")) break
            val frame = TRACE_FRAME.matchEntire(line) ?: continue
            val where = frame.groupValues[2].let {
                when {
                    TRACE_PLACE.matches(it) -> it
                    it.equals("Native method", ignoreCase = true) -> "Native Method"
                    else -> "Unknown Source"
                }
            }
            frames += "\tat ${frame.groupValues[1]}($where)"
        }
        val own = frames.filter { it.startsWith("\tat $OWN") }
        return (listOf(ANR) + if (own.isEmpty()) frames.take(MOST_ANR_FRAMES) else own.take(MOST_FRAMES)).joinToString("\n")
    }

    /** C4: the report as the one JSON object `report_crash` takes. */
    fun report(reportId: String, error: Throwable, appVersion: String, appBuild: Int, androidSdk: Int, device: String?, at: Instant, screen: String? = null): String =
        report(reportId, "crash", stack(error), appVersion, appBuild, androidSdk, device, at, screen)

    /** C4, C11 to C13: the report of [kind] (`crash`, `anr`, `native`) with its [stack]. */
    fun report(reportId: String, kind: String, stack: String, appVersion: String, appBuild: Int, androidSdk: Int, device: String?, at: Instant, screen: String?): String =
        Attendance.json(
            linkedMapOf<String, Any?>(
                "report_id" to reportId, "kind" to kind, "app_version" to appVersion, "app_build" to appBuild,
                "android_sdk" to androidSdk, "device" to device, "occurred_at" to at.truncatedTo(ChronoUnit.SECONDS).toString(),
                "screen" to screen(screen), "stack" to stack,
            ).filterValues { it != null },
        )

    /** `report_crash`'s one argument. */
    fun args(report: String): Map<String, String?> = mapOf("report" to report)

    private val KEEP = setOf("in_progress", "crash_rate_limited", "not_available", "not_signed_in")

    /** C6 to C8: whether the report stays on the phone for the next start after this answer. */
    fun keepAfter(outcome: Outcome, code: String?): Boolean = when (outcome) {
        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> false
        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED, Outcome.NOT_SIGNED_IN -> true
        Outcome.REFUSED, Outcome.NOT_ALLOWED -> code in KEEP
    }
}
