package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PaletteTest {
    @Test
    fun contrastFormulaMatchesTheStandard() {
        assertEquals(21.0, Contrast.ratio(0x000000, 0xFFFFFF), 0.01)
        assertEquals(1.0, Contrast.ratio(0x777777, 0x777777), 0.001)
        assertEquals(4.54, Contrast.ratio(0x767676, 0xFFFFFF), 0.01) // the well-known "just passes AA" grey
        assertEquals(Contrast.ratio(0x0D3B2E, 0xFFFFFF), Contrast.ratio(0xFFFFFF, 0x0D3B2E), 0.0)
    }

    /** Every text and status colour against every background it can sit on, in every look. */
    @Test
    fun everyLookIsReadable() {
        for (look in Palettes.all) {
            val strong = if (look == Palettes.OUTDOOR) 10.0 else 7.0
            for ((name, ink) in look.inks) {
                assertTrue("${look.name}: $name on the page", Contrast.ratio(ink, look.ground) >= strong)
                assertTrue("${look.name}: $name on a card", Contrast.ratio(ink, look.surface) >= strong)
                assertTrue("${look.name}: $name on a highlight", Contrast.ratio(ink, look.soft) >= strong)
                assertTrue("${look.name}: $name on the bar of places", Contrast.ratio(ink, look.navSurface) >= strong)
                assertTrue("${look.name}: $name on a track", Contrast.ratio(ink, look.track) >= strong)
            }
            // A status on its own tint (pills and notices) stays as readable as on the page.
            for ((ink, tint) in listOf(look.ok to look.okSoft, look.warn to look.warnSoft, look.bad to look.badSoft)) {
                assertTrue("${look.name}: a status on its tint", Contrast.ratio(ink, tint) >= strong)
                assertTrue("${look.name}: text on a status tint", Contrast.ratio(look.text, tint) >= strong)
            }
            assertTrue("${look.name}: button text", Contrast.ratio(look.onAccent, look.accent) >= 7.0)
            // The bar's selected label (the theme's secondary is the accent) on the bar (walk F15).
            assertTrue("${look.name}: the selected bar label", Contrast.ratio(look.accent, look.surface) >= strong)
            assertTrue("${look.name}: lines on the page", Contrast.ratio(look.line, look.ground) >= 3.0)
            assertTrue("${look.name}: lines on a card", Contrast.ratio(look.line, look.surface) >= 3.0)
            assertTrue("${look.name}: lines on the bar of places", Contrast.ratio(look.line, look.navSurface) >= 3.0)
            assertTrue("${look.name}: lines on a track", Contrast.ratio(look.line, look.track) >= 3.0)
            // The vault is a gradient: its words must be readable at both ends of it.
            for (vault in listOf(look.vaultTop, look.vaultBottom)) {
                assertTrue("${look.name}: text on the vault", Contrast.ratio(look.onVault, vault) >= strong)
                assertTrue("${look.name}: the second line on the vault", Contrast.ratio(look.onVaultMuted, vault) >= strong)
            }
            assertTrue("${look.name}: the chip on the vault", Contrast.ratio(look.onVaultChip, look.vaultChip) >= strong)
            assertTrue("${look.name}: the vault's button", Contrast.ratio(look.onVaultAction, look.vaultAction) >= strong)
            // The second pill on the vault: white words and a white line on the gradient.
            for (vault in listOf(look.vaultTop, look.vaultBottom)) {
                assertTrue("${look.name}: the second pill's words on the vault", Contrast.ratio(look.onVault, vault) >= strong)
                assertTrue("${look.name}: the second pill's line on the vault", Contrast.ratio(look.onVault, vault) >= 3.0)
            }
            // Cockpit's round account button: the person's letters in the vault's white on its dark green, and its
            // edge on the page; the button beside it: the ink on a card.
            assertTrue("${look.name}: the letters on the account button", Contrast.ratio(look.onVault, look.vaultTop) >= strong)
            assertTrue("${look.name}: the account button's edge on the page", Contrast.ratio(look.line, look.ground) >= 3.0)
            assertTrue("${look.name}: the glyph on the round button", Contrast.ratio(look.text, look.surface) >= strong)
            assertTrue("${look.name}: the small line over Cockpit's title", Contrast.ratio(look.muted, look.ground) >= strong)
            assertTrue("${look.name}: the vault's button stands off the vault", Contrast.ratio(look.vaultAction, look.vaultTop) >= 3.0)
            // Design stage 2, the pairs the bar and Cockpit draw. The vault's line on the page (the night look's vault
            // and page are both dark); its chip's line; the number on a place's badge; the bar's selected icon on its
            // pill; the progress bar's fill on its track; a capsule's words on its tint.
            assertTrue("${look.name}: the vault's line on the page", Contrast.ratio(look.line, look.ground) >= 3.0)
            for (vault in listOf(look.vaultTop, look.vaultBottom)) assertTrue("${look.name}: the chip's line on the vault", Contrast.ratio(look.onVaultChip, vault) >= 3.0)
            assertTrue("${look.name}: the number on a badge", Contrast.ratio(look.ground, look.bad) >= strong)
            assertTrue("${look.name}: a badge on the bar", Contrast.ratio(look.bad, look.navSurface) >= 3.0)
            assertTrue("${look.name}: the selected icon on its pill", Contrast.ratio(look.accent, look.soft) >= strong)
            assertTrue("${look.name}: the progress bar on its track", Contrast.ratio(look.accent, look.track) >= 3.0)
            assertTrue("${look.name}: the muted place names on the bar", Contrast.ratio(look.muted, look.navSurface) >= strong)
            // b144, the fence map (spec 13): the line and the corner discs on their casing (white; at night the page),
            // the problem line on the same casing, the picked corner's ring on its core, the "Map data" words on a panel.
            val casing = if (look.name == "dark") look.ground else 0xFFFFFF
            assertTrue("${look.name}: the fence line on its casing", Contrast.ratio(look.accent, casing) >= 3.0)
            assertTrue("${look.name}: the problem line on its casing", Contrast.ratio(look.bad, casing) >= 3.0)
            assertTrue("${look.name}: the picked corner's ring", Contrast.ratio(if (look.name == "outdoor") 0x000000 else look.accent, look.warnSoft) >= 3.0)
            assertTrue("${look.name}: Map data on a map panel", Contrast.ratio(look.accent, look.surface) >= strong)
            // Tasks: the open card's line (the accent) on the page.
            assertTrue("${look.name}: the open card's line on the page", Contrast.ratio(look.accent, look.ground) >= 3.0)
            // The design delta of 5 Dec, the pairs it draws. A line on a highlight (a selected card, the own chat bubble).
            assertTrue("${look.name}: lines on a highlight", Contrast.ratio(look.line, look.soft) >= 3.0)
            // The vault stands off the page by its rim; and at each end of its gradient its edge is told either by the
            // rim against the green (the night look) or by the green against the page (day and Outdoor).
            assertTrue("${look.name}: the vault's rim on the page", Contrast.ratio(look.vaultLine, look.ground) >= 3.0)
            for (vault in listOf(look.vaultTop, look.vaultBottom)) {
                assertTrue("${look.name}: the vault's edge", Contrast.ratio(look.vaultLine, vault) >= 3.0 || Contrast.ratio(vault, look.ground) >= 3.0)
            }
            // The crew card's bar: the track is told from the card by its line, the filled part from the track by the accent.
            assertTrue("${look.name}: the track's line on a card", Contrast.ratio(look.line, look.surface) >= 3.0)
            assertTrue("${look.name}: the track's line on the track", Contrast.ratio(look.line, look.track) >= 3.0)
            assertTrue("${look.name}: the filled part on the track", Contrast.ratio(look.accent, look.track) >= 3.0)
            // The notice's card over the page behind its 64% black scrim: told by its fill (day, Outdoor) or its line (night).
            val scrim = listOf(16, 8, 0).fold(0L) { mixed, shift -> mixed or (((look.ground shr shift and 0xFF) * 36 / 100) shl shift) }
            assertTrue("${look.name}: the notice on the scrim", Contrast.ratio(look.surface, scrim) >= 3.0 || Contrast.ratio(look.line, scrim) >= 3.0)
            // An Inbox row's tile in the warning colours (what came back): the glyph on the tile.
            assertTrue("${look.name}: the warning glyph on its tile", Contrast.ratio(look.warn, look.warnSoft) >= strong)
        }
    }

    /**
     * The values the design's own colours failed with, replaced by ones that pass; a change back fails here by name. The
     * borders are the design delta's of 5 Dec (#7E7A6F light, #687385 dark), which pass 3:1 on the page, a card, the bar,
     * a track and a highlight (the night highlight was darkened to #0B2A21 for that).
     */
    @Test
    fun theReplacedDesignColoursStay() {
        assertEquals(0x7E7A6F, Palettes.LIGHT.line)
        assertEquals(0x687385, Palettes.DARK.line)
        assertEquals(listOf<Long>(0x0D372B, 0x472400, 0x5A0E0E), listOf(Palettes.DARK.okSoft, Palettes.DARK.warnSoft, Palettes.DARK.badSoft))
        assertEquals(0xFCE0E0, Palettes.OUTDOOR.badSoft)
    }

    /** The admin's start page and settings (22 Dec 2026): each pair they draw. No new colour. */
    @Test
    fun theAdminConsolesPairsAreReadable() {
        for (look in Palettes.all) {
            val strong = if (look == Palettes.OUTDOOR) 10.0 else 7.0
            for ((what, ink, ground) in listOf(
                Triple("the padlock's words on their quiet chip", look.muted, look.track),
                Triple("the value now on its box", look.text, look.track),
                Triple("the value after, and its mark, on its box", look.accent, look.soft),
                Triple("the chosen group's words", look.text, look.soft),
                Triple("the chosen group's second line", look.muted, look.soft),
                Triple("a row's words on its card", look.text, look.surface),
                Triple("a row's second line on its card", look.muted, look.surface),
                Triple("what waits, on its pill", look.warn, look.warnSoft),
                Triple("what could not be read, on its pill", look.bad, look.badSoft),
            )) assertTrue("${look.name}: $what", Contrast.ratio(ink, ground) >= strong)
            for ((what, edge, ground) in listOf(
                Triple("the locked card's edge", look.line, look.track),
                Triple("the box of the value after", look.accent, look.surface),
                Triple("the bar beside the chosen group", look.accent, look.soft),
                Triple("the foot's line", look.line, look.surface),
            )) assertTrue("${look.name}: $what", Contrast.ratio(edge, ground) >= 3.0)
        }
    }

    /** Ok and failed must differ in lightness too, so they are told apart without seeing red and green. */
    @Test
    fun okAndFailedDifferWithoutColour() {
        for (look in Palettes.all) {
            assertTrue(look.name, look.ok != look.bad && look.ok != look.warn && look.warn != look.bad)
        }
        // The real protection is that a status is always a mark and a word as well (app building blocks).
    }

    @Test
    fun outdoorWinsOverDayAndNight() {
        assertEquals(Palettes.LIGHT, Palettes.pick(phoneIsDark = false, outdoor = false))
        assertEquals(Palettes.DARK, Palettes.pick(phoneIsDark = true, outdoor = false))
        assertEquals(Palettes.OUTDOOR, Palettes.pick(phoneIsDark = true, outdoor = true))
        assertEquals(Palettes.OUTDOOR, Palettes.pick(phoneIsDark = false, outdoor = true))
    }

    @Test
    fun outdoorSwitchDoesNotFlickerAndObeysThePerson() {
        val switch = OutdoorSwitch()
        assertFalse(switch.reading(300f)) // indoors
        assertFalse(switch.reading(5000f)) // bright shade: not yet
        assertTrue(switch.reading(30000f)) // direct sun
        assertTrue(switch.reading(5000f)) // a cloud or a hand: stays
        assertFalse(switch.reading(800f)) // back inside
        switch.reading(30000f)
        assertTrue(switch.outdoor(automatic = true, forced = false))
        assertFalse(switch.outdoor(automatic = false, forced = false)) // switched off by the person
        switch.reading(100f)
        assertTrue(switch.outdoor(automatic = false, forced = true)) // switched on by hand
    }
}

class FormatTest {
    private val now = LocalDateTime.of(2026, 11, 26, 18, 7)

    @Test
    fun datesAreNeverAmbiguous() {
        assertEquals("26-Nov-26", Format.date(LocalDate.of(2026, 11, 26)))
        assertEquals("05-Jan-27", Format.date(LocalDate.of(2027, 1, 5)))
        assertEquals("Today, 08:57", Format.dateTime(LocalDateTime.of(2026, 11, 26, 8, 57), now))
        assertEquals("Yesterday, 17:02", Format.dateTime(LocalDateTime.of(2026, 11, 25, 17, 2), now))
        assertEquals("03-Nov, 09:00", Format.dateTime(LocalDateTime.of(2026, 11, 3, 9, 0), now))
        assertEquals("30-Dec-25, 23:59", Format.dateTime(LocalDateTime.of(2025, 12, 30, 23, 59), now))
    }

    @Test
    fun waitingCountsFromWhenItStartedWaiting() {
        // The fault found in the old app: a 16:09 check-in showed "18 h" at 18:07 because it counted from midnight.
        assertEquals("1 h", Format.waiting(LocalDateTime.of(2026, 11, 26, 16, 9), now))
        assertEquals("just now", Format.waiting(now.minusSeconds(40), now))
        assertEquals("12 min", Format.waiting(now.minusMinutes(12), now))
        assertEquals("59 min", Format.waiting(now.minusMinutes(59), now))
        assertEquals("23 h", Format.waiting(now.minusMinutes(23 * 60 + 59), now))
        assertEquals("1 day", Format.waiting(now.minusHours(30), now))
        assertEquals("2 days", Format.waiting(now.minusHours(49), now))
        assertEquals("just now", Format.waiting(now.plusMinutes(5), now)) // a wrong phone clock
    }

    @Test
    fun longTextIsCutAtAWordAndSaysSo() {
        assertEquals("Short name", Format.short("  Short name ", 20))
        assertEquals("Reinforcement steel…", Format.short("Reinforcement steel bars for block two", 22))
        assertEquals("Supercalifragilis…", Format.short("Supercalifragilisticexpialidocious", 18))
        assertTrue(Format.short("Reinforcement steel bars for block two", 22).length <= 22)
    }
}
