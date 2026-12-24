package com.example.erp.core

import java.math.BigDecimal
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class MoneyTest {
    @Test
    fun indianGrouping() {
        assertEquals("0.00", Money.indian(BigDecimal("0")))
        assertEquals("999.00", Money.indian(BigDecimal("999")))
        assertEquals("1,000.00", Money.indian(BigDecimal("1000")))
        assertEquals("1,50,000.00", Money.indian(BigDecimal("150000")))
        assertEquals("₹1,50,000.00", Money.rupees(BigDecimal("150000")))
        assertEquals("-₹1,000.00", Money.rupees(BigDecimal("-1000")))
        assertEquals("12,34,56,789.50", Money.indian(BigDecimal("123456789.5")))
        assertEquals("-1,50,000.25", Money.indian(BigDecimal("-150000.25")))
        assertEquals("1,00,000", Money.indian(BigDecimal("100000"), decimals = 0))
    }

    @Test
    fun roundsOnlyForDisplayAndNeverShowsMinusZero() {
        assertEquals("0.13", Money.indian(BigDecimal("0.125")))
        assertEquals("1,00,000.00", Money.indian(BigDecimal("99999.995")))
        assertEquals("0.00", Money.indian(BigDecimal("-0.001")))
    }

    @Test
    fun totalsAreExactWhereFloatingPointIsNot() {
        assertEquals(BigDecimal("0.3"), Money.total(listOf(BigDecimal("0.1"), BigDecimal("0.2"))))
        assertFalse(0.1 + 0.2 == 0.3) // the fault this rule exists to avoid
    }

    /** R14: every form the server can send, shown exactly: any decimals, negative, zero, rupees or another currency. */
    @Test
    fun shownExactlyInEveryFormTheServerSends() {
        fun shown(text: String, currency: String) = Money.shown(Money.parse(text), currency)
        assertEquals("₹1,50,000.00", shown("150000.00", "INR"))
        assertEquals("₹1,50,000.00", Money.rupeesExact(Money.parse("150000")))
        assertEquals("₹100.125", Money.rupeesExact(Money.parse("100.125")))
        assertEquals("₹0.00", shown("0.00", "INR"))
        assertEquals("₹0.00", shown("-0.00", "INR"))
        assertEquals("-₹1,250.50", shown("-1250.50", "INR"))
        assertEquals("₹100.125", shown("100.125", "INR")) // never rounded
        assertEquals("₹0.123456789", shown("0.123456789", "INR"))
        assertEquals("USD 1,250.50", shown("1250.50", "USD"))
        assertEquals("JPY 1,500", shown("1500", "JPY"))
        assertEquals("KWD 12.125", shown("12.125", "KWD"))
        assertEquals("USD -3.10", shown("-3.10", "usd"))
        assertEquals("EUR 12,34,567.00", shown("1234567.00", "EUR"))
        // The currency is someone else's text: a turning character never reaches the screen.
        assertEquals("US D 1.00", shown("1.00", "US‮D"))
    }

    @Test
    fun refusesWhatIsNotAnAmount() {
        assertEquals(BigDecimal("150000.50"), Money.parse(" 150000.50 "))
        for (bad in listOf("", "1,50,000", "1e5", "NaN", "12.", ".5", "abc")) {
            assertThrows(bad, IllegalArgumentException::class.java) { Money.parse(bad) }
        }
    }
}

class TraceTest {
    private val id = "req_0123456789abcdef"

    @Test
    fun aTraceNamesTheFirstPointThatFailed() {
        var now = 1000L
        val tracer = Tracer(clock = { now++ })
        tracer.start(id, "Check-out")
        tracer.mark(id, Point.SCREEN, true)
        tracer.mark(id, Point.PHONE_STORE, true)
        tracer.mark(id, Point.NETWORK, true, tookMs = 420)
        tracer.mark(id, Point.GATEWAY, true)
        val trace = tracer.mark(id, Point.SERVER, false, "Refused: outside the site", detail = "distance_m=180")!!
        assertEquals(Point.SERVER, trace.fault?.point)
        assertFalse(trace.complete)
        assertEquals(5, trace.marks.size)
    }

    @Test
    fun completeOnlyWhenSavedAndReadBackTheSame() {
        val tracer = Tracer()
        tracer.start(id, "Check-in")
        tracer.mark(id, Point.SERVER, true)
        assertFalse(tracer.find(id)!!.complete)
        tracer.mark(id, Point.READ_BACK, true, "matches")
        assertTrue(tracer.find(id)!!.complete)
        tracer.mark(id, Point.DISPLAY, false, "differs in check_in_time")
        assertFalse(tracer.find(id)!!.complete)
    }

    @Test
    fun theReportLeavesValuesOutUnlessAsked() {
        val tracer = Tracer()
        tracer.start(id, "Check-out")
        tracer.mark(id, Point.NETWORK, true, tookMs = 420)
        tracer.mark(id, Point.SERVER, false, "Refused: outside the site", detail = "distance_m=180")
        val safe = tracer.find(id)!!.report()
        assertTrue(safe.contains("3. Network: ok (420 ms)"))
        assertTrue(safe.contains("5. Company system: FAILED - Refused: outside the site"))
        assertTrue(safe.contains("6. Read-back: not reached"))
        assertFalse(safe.contains("distance_m"))
        assertTrue(tracer.find(id)!!.report(withValues = true).contains("distance_m=180"))
    }

    @Test
    fun keepsOnlyTheNewestAndWipesOnSignOut() {
        val tracer = Tracer(limit = 2)
        val ids = listOf("a", "b", "c").map { it.repeat(16) }
        ids.forEach { tracer.start(it, "Action") }
        assertEquals(listOf(ids[2], ids[1]), tracer.all().map { it.id })
        assertNull(tracer.mark(ids[0], Point.SCREEN, true)) // pushed out: the mark is dropped, nothing crashes
        tracer.clear()
        assertTrue(tracer.all().isEmpty())
    }

    @Test
    fun refusesATrackingNumberTheServerWouldRefuse() {
        val tracer = Tracer()
        for (bad in listOf("short", "has space 0123456789", "x".repeat(81))) {
            assertThrows(IllegalArgumentException::class.java) { tracer.start(bad, "Action") }
        }
    }

    @Test
    fun marksFromManyThreadsAreAllKept() {
        val tracer = Tracer()
        tracer.start(id, "Busy")
        val threads = List(8) { Thread { repeat(100) { tracer.mark(id, Point.NETWORK, true) } } }
        threads.forEach(Thread::start)
        threads.forEach(Thread::join)
        assertEquals(800, tracer.find(id)!!.marks.size)
    }
}

class ReadBackTest {
    private val kinds = mapOf(
        "site" to ReadBack.Kind.TEXT,
        "amount" to ReadBack.Kind.DECIMAL,
        "check_in_time" to ReadBack.Kind.DATETIME,
        "revision" to ReadBack.Kind.WHOLE,
        "captured_offline" to ReadBack.Kind.YES_NO,
    )
    private val sent = mapOf("site" to "SITE-0001", "amount" to "150000.5", "check_in_time" to "2026-11-26 08:57:00", "revision" to "1", "captured_offline" to "0")

    @Test
    fun sameValuesInDifferentWritingMatch() {
        val stored = mapOf("site" to "SITE-0001", "amount" to "150000.500000", "check_in_time" to "2026-11-26 08:57:00.000000", "revision" to "1", "captured_offline" to "false", "owner" to "added by the server")
        assertTrue(ReadBack.differences(sent, stored, kinds).isEmpty())
        assertEquals("matches", ReadBack.note(emptyList()))
    }

    @Test
    fun aTimeZoneShiftIsNamedAsOne() {
        val stored = sent + ("check_in_time" to "2026-11-26 03:27:00")
        val found = ReadBack.differences(sent, stored, kinds).single()
        assertEquals("check_in_time", found.field)
        assertEquals("time shifted by -5.5 hours: a time zone fault", found.why)
    }

    @Test
    fun wrongMissingAndUnreadableValuesAreAllCaught() {
        val stored = mapOf("site" to "SITE-0002", "amount" to "150000.49", "check_in_time" to "yesterday", "captured_offline" to "0")
        val found = ReadBack.differences(sent, stored, kinds).associateBy { it.field }
        assertEquals(setOf("site", "amount", "check_in_time", "revision"), found.keys)
        assertEquals("missing in the company system", found.getValue("revision").why)
        assertEquals("cannot be read as datetime", found.getValue("check_in_time").why)
    }

    @Test
    fun theNoteNamesFieldsButNeverValues() {
        val note = ReadBack.note(ReadBack.differences(sent, sent + ("site" to "SITE-0002"), kinds))
        assertEquals("differs in site (different value)", note)
        assertFalse(note.contains("SITE-0002"))
    }

    /** S2: `date_format` and `time_format` set how the app writes dates and times; anything else is the default. */
    @Test
    fun formatFollowsTheServersDateAndTimeFormats() {
        val day = java.time.LocalDate.of(2026, 12, 3)
        val evening = java.time.LocalDateTime.of(2026, 12, 3, 18, 4)
        val now = java.time.LocalDateTime.of(2026, 12, 20, 9, 0)
        try {
            assertEquals("03-Dec-26", Format.date(day))
            assertEquals("18:04", Format.time(evening))
            Format.use("dd/MM/yyyy", "12h")
            assertEquals("03/12/2026", Format.date(day))
            assertEquals("6:04 pm", Format.time(evening))
            assertEquals("03/12, 6:04 pm", Format.dateTime(evening, now))
            assertEquals("03/12 6:04 pm", Format.dayTime(evening))
            assertEquals("6:04 pm", Attendance.clock(evening))
            Format.use("yyyy-MM-dd", "24h")
            assertEquals("2026-12-03", Format.date(day))
            // An ISO date keeps its year in the short form: "12-03" would read as 12 March.
            assertEquals("2026-12-03, 18:04", Format.dateTime(evening, now))
            assertEquals("2026-12-03 18:04", Format.dayTime(evening))
            Format.use("dd-MM-yyyy", "24h")
            assertEquals("03-12-2026", Format.date(day))
            // Not one of the server's: the defaults, never a crash.
            Format.use("MM/dd/yyyy", "12h")
            assertEquals("03-Dec-26", Format.date(day))
            assertEquals("18:04", Format.time(evening))
            Format.use("d MMM yyyy", "13h")
            assertEquals("18:04", Format.time(evening))
            Format.use("d MMM yyyy", "24h")
            assertEquals("the look before P363 is still a choice", "3 Dec 2026", Format.date(day))
            assertEquals("3 Dec, 18:04", Format.dateTime(evening, now))
        } finally {
            Format.use("dd-MMM-yy", "24h")
        }
    }

    /** P363: "22-Dec-26" is the default, with fixed English three-letter months whatever the phone's language. */
    @Test
    fun p363_theDefaultDateIs22Dec26OnEveryPhone() {
        assertEquals("dd-MMM-yy", AppSettings.DEFAULTS.dateFormat)
        val before = java.util.Locale.getDefault()
        try {
            for (tag in listOf("en-IN", "en-GB", "hi-IN", "te-IN", "de-DE", "ar-EG")) {
                java.util.Locale.setDefault(java.util.Locale.forLanguageTag(tag))
                Format.use("no such format", "24h") // an unknown value: the default
                assertEquals(tag, "22-Dec-26", Format.date(java.time.LocalDate.of(2026, 12, 22)))
                Format.use("dd-MMM-yy", "24h")
                assertEquals(tag, "22-Dec-26", Format.date(java.time.LocalDate.of(2026, 12, 22)))
                assertEquals(tag, "01-Sep-26", Format.date(java.time.LocalDate.of(2026, 9, 1)))
                assertEquals("without the year", "01-Sep 08:57", Format.dayTime(java.time.LocalDateTime.of(2026, 9, 1, 8, 57)))
                Format.use("d MMM yyyy", "24h")
                assertEquals(tag, "1 Sep 2026", Format.date(java.time.LocalDate.of(2026, 9, 1)))
            }
        } finally {
            java.util.Locale.setDefault(before)
            Format.use("dd-MMM-yy", "24h")
        }
    }

    /** P363: the month names are the app's own list: British data says "Sept", German "Dez.". Fails without the list. */
    @Test
    fun p363_theMonthNamesNeverComeFromLanguageData() {
        val sept = java.time.LocalDate.of(2026, 9, 1)
        val dec = java.time.LocalDate.of(2026, 12, 22)
        for (locale in listOf(java.util.Locale.UK, java.util.Locale.GERMANY)) {
            assertEquals("$locale", "01-Sep-26", Format.pattern("dd-MMM-yy", locale).format(sept))
            assertEquals("$locale", "22-Dec-26", Format.pattern("dd-MMM-yy", locale).format(dec))
        }
        // Another year is written whole in a time too ("30 Dec 2025" kind of line).
        assertEquals("22-Dec-1926, 08:57", Format.dateTime(java.time.LocalDateTime.of(1926, 12, 22, 8, 57), java.time.LocalDateTime.of(2026, 12, 22, 9, 0)))
    }

    /** S4 (NM-1): another person as "Name (Role)"; the name alone without a word; never a user ID. */
    @Test
    fun s4_aPersonWithTheRoleWord() {
        assertEquals("Meena (HR Exec)", Format.person("Meena", "HR Exec"))
        assertEquals("Meena (HR Exec)", Format.person(" Meena ", " HR Exec "))
        assertEquals("no role word: the name only", "Meena", Format.person("Meena", null))
        assertEquals("Meena", Format.person("Meena", "  "))
        assertEquals("no name: the caller keeps its words", null, Format.person(null, "HR Exec"))
        assertEquals(null, Format.person("  ", "HR Exec"))
        assertEquals("a mail address is no name", null, Format.person("meena@example.com", "HR Exec"))
        assertEquals("Ravi (Project Manager)", Format.person(mapOf("decided_by_name" to "Ravi", "decided_by_role_word" to "Project Manager"), "decided_by") { error("damaged") })
        assertEquals("absent: the name alone", "Ravi", Format.person(mapOf("decided_by_name" to "Ravi"), "decided_by") { error("damaged") })
        // Present but not text: damaged, as the strict readers treat it; never silently absent.
        assertThrows(IllegalStateException::class.java) { Format.person(mapOf("decided_by_name" to "Ravi", "decided_by_role_word" to 7), "decided_by") { error("damaged") } }
        assertThrows(IllegalStateException::class.java) { Format.person(mapOf("decided_by_name" to 7), "decided_by") { error("damaged") } }
    }
}
