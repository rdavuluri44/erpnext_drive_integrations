package com.example.erp.core

import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeFormatterBuilder
import java.time.temporal.ChronoField
import java.util.Locale

/**
 * The app's fixed ways of writing dates and waiting times, the same on every phone whatever its language or
 * region setting, so the app and the web always read the same and a date is never ambiguous (no 11/12).
 */
object Format {
    /** The ways in use: the server's `date_format` and `time_format` (S2 on #225), else the defaults. */
    private class Ways(val pattern: String, val day: DateTimeFormatter, val dayShort: DateTimeFormatter, val time: DateTimeFormatter, val twelve: Boolean)

    /** Each allowed `date_format` and its form without the year (AppSettings.DATE_FORMATS). */
    // The ISO date keeps its year: "12-03" alone reads as 12 March (second review of 19c7660).
    private val SHORT = mapOf("dd-MMM-yy" to "dd-MMM", "d MMM yyyy" to "d MMM", "dd-MM-yyyy" to "dd-MM", "dd/MM/yyyy" to "dd/MM", "yyyy-MM-dd" to "yyyy-MM-dd")

    /** P363: the month's three letters, fixed: language data may say "Sept" (British English) or "Dez.". */
    private val MONTHS = listOf("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec").withIndex().associate { (i, name) -> i + 1L to name }
    private val DEFAULT = ways("dd-MMM-yy", "24h")!!

    /** P363: [TWO_DIGITS] is 2000 to 2099 only; another year is written whole, so 1926 or 2126 never reads as 2026. */
    private const val TWO_DIGITS = "dd-MMM-yy"
    private val WHOLE_YEAR = pattern("dd-MMM-yyyy")

    internal fun pattern(text: String, locale: Locale = Locale.ENGLISH): DateTimeFormatter = DateTimeFormatterBuilder().apply {
        text.split("MMM").forEachIndexed { i, part ->
            if (i > 0) appendText(ChronoField.MONTH_OF_YEAR, MONTHS)
            appendPattern(part)
        }
    }.toFormatter(locale)

    private fun ways(date: String, time: String): Ways? {
        val short = SHORT[date] ?: return null
        val twelve = when (time) {
            "24h" -> false
            "12h" -> true
            else -> return null
        }
        return try {
            Ways(date, pattern(date), pattern(short), DateTimeFormatter.ofPattern(if (twelve) "h:mm a" else "HH:mm", Locale.ENGLISH), twelve)
        } catch (e: IllegalArgumentException) {
            null // a pattern the formatter does not take: the defaults (S2: a safe fallback)
        }
    }

    @Volatile
    private var ways: Ways = DEFAULT

    /** The server's `date_format` and `time_format`; anything that is not one of theirs: the defaults. */
    fun use(date: String, time: String) {
        ways = ways(date, time) ?: DEFAULT
    }

    /** 26-Nov-26 (or the server's `date_format`) */
    fun date(day: LocalDate): String = ways.let { if (it.pattern == TWO_DIGITS && day.year !in 2000..2099) WHOLE_YEAR else it.day }.format(day)

    /** "12-Dec": the short date (or the server's `date_format` without the year), inside a sentence (P325). */
    fun dayShort(day: LocalDate): String = ways.dayShort.format(day)

    /** "03-Dec 18:04": the short date and the time, for lists (the face pages). */
    fun dayTime(moment: LocalDateTime): String = "${ways.dayShort.format(moment)} ${time(moment)}"

    /** 18:04, or 6:04 pm with `time_format` 12h. */
    fun time(moment: java.time.temporal.TemporalAccessor): String = ways.let { w -> w.time.format(moment).let { if (w.twelve) it.lowercase(Locale.ENGLISH) else it } }

    /** [dateTime] inside a sentence: "as of today, 20:30" (walk F9). */
    fun inSentence(moment: LocalDateTime, now: LocalDateTime): String = dateTime(moment, now).replaceFirstChar { it.lowercaseChar() }

    /** "Today, 08:57", "Yesterday, 17:02", "26-Nov, 08:57", and with the year when it is not this year. */
    fun dateTime(moment: LocalDateTime, now: LocalDateTime): String {
        val day = moment.toLocalDate()
        val prefix = when {
            day == now.toLocalDate() -> "Today"
            day == now.toLocalDate().minusDays(1) -> "Yesterday"
            day.year == now.year -> ways.dayShort.format(day)
            else -> date(day)
        }
        return "$prefix, ${time(moment)}"
    }

    /**
     * How long something has waited, counted from when it started waiting: "just now", "12 min", "3 h", "2 days".
     * A start in the future (a phone clock that is wrong) reads "just now" rather than a negative time.
     */
    fun waiting(since: LocalDateTime, now: LocalDateTime): String {
        val minutes = Duration.between(since, now).toMinutes()
        return when {
            minutes < 1 -> "just now"
            minutes < 60 -> "$minutes min"
            minutes < 24 * 60 -> "${minutes / 60} h"
            minutes < 48 * 60 -> "1 day"
            else -> "${minutes / (24 * 60)} days"
        }
    }

    /** Cuts long text at a word where it can, and always shows that it was cut. */
    fun short(text: String, max: Int): String {
        require(max >= 2)
        val clean = text.trim()
        if (clean.length <= max) return clean
        val cut = clean.take(max - 1)
        val atWord = cut.substringBeforeLast(' ', cut)
        return (if (atWord.length >= max / 2) atWord else cut).trimEnd() + "…"
    }

    /**
     * S4 (NM-1): another person as "Meena (HR Exec)": the server's `<field>_name` with its `<field>_role_word`; the
     * name alone when no word is sent; null without a name, so the caller keeps its own words. Never a user ID: a
     * "name" holding "@" (a mail address) is no name. The word is only shown, never acted on.
     */
    fun person(name: String?, roleWord: String?): String? {
        val shown = name?.trim()?.takeIf { it.isNotEmpty() && '@' !in it } ?: return null
        return roleWord?.trim()?.takeIf { it.isNotEmpty() }?.let { "$shown ($it)" } ?: shown
    }

    /**
     * [person] from a row's `<field>_name` and `<field>_role_word`. Either present but not text: the row is damaged
     * ([damaged] is called), as the strict readers of Exceptions and AdminLists treat it; never silently absent.
     */
    inline fun person(row: Map<*, *>, field: String, damaged: () -> Nothing): String? {
        val name = row["${field}_name"]
        val word = row["${field}_role_word"]
        if ((name != null && name !is String) || (word != null && word !is String)) damaged()
        return person(name as String?, word as String?)
    }
}
