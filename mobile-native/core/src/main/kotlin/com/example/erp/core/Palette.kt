package com.example.erp.core

import kotlin.math.pow

/**
 * Every colour the app uses, by its job, once per look. Colours are 0xRRGGBB numbers so this file has no Android
 * in it and the contrast of every pair is checked by a unit test (PaletteTest): a colour changed badly fails the build.
 */
data class Palette(
    val name: String,
    /** The page. */
    val ground: Long,
    /** Cards and panels on the page. */
    val surface: Long,
    val text: Long,
    /** Secondary text. Still fully readable. */
    val muted: Long,
    /** The one accent: main buttons, the selected place. */
    val accent: Long,
    /** Text on the accent. */
    val onAccent: Long,
    /** Borders and dividers. */
    val line: Long,
    /** A quiet highlight behind selected or grouped content. */
    val soft: Long,
    val ok: Long,
    val warn: Long,
    val bad: Long,
    /** Quiet tints behind a status pill or notice of that kind. */
    val okSoft: Long,
    val warnSoft: Long,
    val badSoft: Long,
    /** The bar of places. */
    val navSurface: Long,
    /** A track or a neutral chip: a step off the card. */
    val track: Long,
    /** The "vault" card: a gradient from top to bottom, its text, its quieter second line. */
    val vaultTop: Long,
    val vaultBottom: Long,
    val onVault: Long,
    val onVaultMuted: Long,
    /** The chip on the vault, and the vault's one button. */
    val vaultChip: Long,
    val onVaultChip: Long,
    val vaultAction: Long,
    val onVaultAction: Long,
    /** The vault's own rim on the page (the design of 5 Dec: a green rim in the night look, black outdoors). */
    val vaultLine: Long,
) {
    /** The colours that carry text or a status mark. */
    val inks: Map<String, Long> get() = mapOf("text" to text, "muted" to muted, "accent" to accent, "ok" to ok, "warn" to warn, "bad" to bad)
}

object Palettes {
    /** Follows the phone in day mode: a warm paper page with white cards and a pine accent. Sunlight-first: text contrast of 7:1 or more. */
    val LIGHT = Palette(
        "light", ground = 0xF6F5F0, surface = 0xFFFFFF, text = 0x11161E, muted = 0x3E4652, accent = 0x0D3B2E, onAccent = 0xFFFFFF,
        line = 0x7E7A6F, soft = 0xE3F1EC, ok = 0x0D3B2E, warn = 0x683400, bad = 0x821313,
        okSoft = 0xE8F3EE, warnSoft = 0xFAE6CF, badSoft = 0xFEE2E2, navSurface = 0xFFFFFF, track = 0xECEAE2,
        vaultTop = 0x0E4032, vaultBottom = 0x08291F, onVault = 0xFFFFFF, onVaultMuted = 0xB8DFD2,
        vaultChip = 0x062018, onVaultChip = 0xFFE1B6, vaultAction = 0xFFFFFF, onVaultAction = 0x08291F, vaultLine = 0x0A2E23,
    )

    /** Follows the phone in night mode: a near-black ground and softened colours, so it does not glare. */
    val DARK = Palette(
        "dark", ground = 0x0E1117, surface = 0x161B24, text = 0xF4F6FA, muted = 0xC3CCD9, accent = 0x7EE2C3, onAccent = 0x04261C,
        line = 0x687385, soft = 0x0B2A21, ok = 0x7EE2C3, warn = 0xFFB978, bad = 0xFFB4AB,
        okSoft = 0x0D372B, warnSoft = 0x472400, badSoft = 0x5A0E0E, navSurface = 0x131720, track = 0x202736,
        vaultTop = 0x114536, vaultBottom = 0x0A2E23, onVault = 0xF4FBF8, onVaultMuted = 0xC8EFE3,
        vaultChip = 0x072019, onVaultChip = 0xFFE2B8, vaultAction = 0x7EE2C3, onVaultAction = 0x04261C, vaultLine = 0x4EA88B,
    )

    /** Outdoor mode, for direct sun: always light, the strongest contrast (10:1 or more), heavy black lines, pale tints. */
    val OUTDOOR = Palette(
        "outdoor", ground = 0xFFFFFF, surface = 0xFFFFFF, text = 0x000000, muted = 0x14181F, accent = 0x003B2B, onAccent = 0xFFFFFF,
        line = 0x000000, soft = 0xD5F2E8, ok = 0x003B2B, warn = 0x4D2200, bad = 0x640606,
        okSoft = 0xD2F0E5, warnSoft = 0xFFE3C4, badSoft = 0xFCE0E0, navSurface = 0xF2F2EE, track = 0xE6E6E0,
        vaultTop = 0x003B2B, vaultBottom = 0x002B1F, onVault = 0xFFFFFF, onVaultMuted = 0xFFFFFF,
        vaultChip = 0x000000, onVaultChip = 0xFFFFFF, vaultAction = 0xFFFFFF, onVaultAction = 0x000000, vaultLine = 0x000000,
    )

    val all = listOf(LIGHT, DARK, OUTDOOR)

    /** Outdoor wins over the phone's day or night mode. */
    fun pick(phoneIsDark: Boolean, outdoor: Boolean): Palette = if (outdoor) OUTDOOR else if (phoneIsDark) DARK else LIGHT
}

object Contrast {
    private fun channel(value: Long): Double {
        val c = value / 255.0
        return if (c <= 0.03928) c / 12.92 else ((c + 0.055) / 1.055).pow(2.4)
    }

    private fun luminance(rgb: Long): Double =
        0.2126 * channel(rgb shr 16 and 0xFF) + 0.7152 * channel(rgb shr 8 and 0xFF) + 0.0722 * channel(rgb and 0xFF)

    /** The WCAG contrast ratio of two colours, from 1 (the same) to 21 (black on white). */
    fun ratio(a: Long, b: Long): Double {
        val (light, dark) = listOf(luminance(a), luminance(b)).sortedDescending()
        return (light + 0.05) / (dark + 0.05)
    }
}

/**
 * Decides Outdoor mode from the phone's light sensor. Two thresholds, so a cloud or a hand over the sensor does
 * not make the screen flicker between looks: on above [on] lux, off again only below [off] lux.
 * The person's own switch always wins: with [automatic] off, only [forced] counts.
 */
class OutdoorSwitch(private val on: Float = 8000f, private val off: Float = 2000f) {
    init {
        require(off < on)
    }

    var bright: Boolean = false
        private set

    /** Feeds one sensor reading; returns whether it is bright now. */
    fun reading(lux: Float): Boolean {
        if (lux >= on) bright = true else if (lux <= off) bright = false
        return bright
    }

    fun outdoor(automatic: Boolean, forced: Boolean): Boolean = forced || (automatic && bright)
}
