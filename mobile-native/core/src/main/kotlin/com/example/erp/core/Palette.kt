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

/**
 * The fence map's own colours for the drawn view (the site's buildings as blocks on a plain ground; the designer's spec 13,
 * section 1): [block] is drawn over the ground at [blockAlpha], [blockEdge] is the line around each block's foot. A road
 * is the card colour between two edges; water and green areas (our own colours, the designer gave none) have an edge too.
 * [here] is the phone's own place, a blue dot in a ring (ours too). Tilted, the blocks take one of three close [shades]
 * each ([block] is the middle one), so that two buildings wall to wall do not look like one.
 */
data class MapLook(
    val ground: Long, val shades: List<Long>, val blockAlpha: Double, val blockEdge: Long,
    val road: Long, val roadEdge: Long, val water: Long, val waterEdge: Long, val green: Long, val greenEdge: Long, val here: Long,
) {
    val block: Long get() = shades[1]

    companion object {
        fun of(look: Palette): MapLook = when (look) {
            Palettes.DARK -> MapLook(
                look.ground, shades = listOf(0x2A3140, 0x394252, 0x4A566A), blockAlpha = 0.80, blockEdge = look.muted, road = look.surface, roadEdge = look.line,
                water = 0x12293B, waterEdge = 0x5C8FB5, green = 0x18261A, greenEdge = 0x6E9468, here = 0x8AB4F8,
            )
            Palettes.OUTDOOR -> MapLook(
                look.ground, shades = listOf(0x545A64, 0x69707B, 0x838B98), blockAlpha = 0.75, blockEdge = look.line, road = look.surface, roadEdge = 0x69707B,
                water = 0xD3E8F7, waterEdge = 0x00497A, green = 0xE0EED2, greenEdge = 0x2F5A14, here = 0x003C9E,
            )
            else -> MapLook(
                look.ground, shades = listOf(0x7B828C, 0x8D949E, 0xA3AAB4), blockAlpha = 0.75, blockEdge = look.muted, road = look.surface, roadEdge = look.line,
                water = 0xCFE3F2, waterEdge = 0x3F6F96, green = 0xDCE8CF, greenEdge = 0x4F6E32, here = 0x0846AA,
            )
        }
    }
}

/**
 * The face capture screen's own colours. They follow the camera, not the look: the rear camera gets a dark, calm ground,
 * the front camera a light one that also lights the face, and in the dark the screen itself is the lamp (white). So the
 * same pairs show in the day, night and Outdoor looks, and each is held to Outdoor's 10:1 in LookTest.
 */
object CameraLook {
    /** The rear camera's ground, and its panel under the round window. */
    const val DARK_GROUND = 0x0E1512L
    const val INK_ON_DARK = 0xFFFFFFL
    const val MUTED_ON_DARK = 0xDDDDDDL

    /** The front camera's ground; the panel on it, and the lamp, are white. */
    const val LIGHT_GROUND = 0xF4F7F5L
    const val LIGHT_PANEL = 0xFFFFFFL
    const val INK_ON_LIGHT = 0x000000L

    /** Was Android's DarkGray (#444444, 9.7:1 on white): under Outdoor's 10:1. */
    const val MUTED_ON_LIGHT = 0x3A3A3AL

    /** The guide's hint mark (sun, hand, cross) on the dark ground, and on the light ground and the lamp. */
    const val HINT_ON_DARK = 0xD97706L
    const val HINT_ON_LIGHT = 0x4D2200L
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
