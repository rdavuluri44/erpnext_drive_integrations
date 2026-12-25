package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.example.erp.core.Palette
import com.example.erp.core.Palettes

private val LocalPalette = staticCompositionLocalOf { Palettes.LIGHT }

internal val Long.color: Color get() = Color(0xFF000000L or this)

/**
 * The colours of the look in use. Screens name a colour only by its job, so they follow the phone's day or night
 * mode and Outdoor mode without knowing about them. The values and their contrast are tested in the rules module.
 * Status is always a mark and a word as well as a colour (see [Status]).
 */
object Look {
    val Ground: Color @Composable get() = LocalPalette.current.ground.color

    /** The screen as a lamp for a selfie in the dark: the brightest the screen can show, in every look. */
    val ScreenLight: Color = Color.White
    val Surface: Color @Composable get() = LocalPalette.current.surface.color
    /** The look in use (b144: the fence map draws its lines from it). */
    val Palette: com.example.erp.core.Palette @Composable get() = LocalPalette.current
    val Ink: Color @Composable get() = LocalPalette.current.text.color
    val Muted: Color @Composable get() = LocalPalette.current.muted.color
    val Accent: Color @Composable get() = LocalPalette.current.accent.color
    val Line: Color @Composable get() = LocalPalette.current.line.color
    val Soft: Color @Composable get() = LocalPalette.current.soft.color
    val Ok: Color @Composable get() = LocalPalette.current.ok.color
    val Warn: Color @Composable get() = LocalPalette.current.warn.color
    val Bad: Color @Composable get() = LocalPalette.current.bad.color
    val OkSoft: Color @Composable get() = LocalPalette.current.okSoft.color
    val WarnSoft: Color @Composable get() = LocalPalette.current.warnSoft.color
    val BadSoft: Color @Composable get() = LocalPalette.current.badSoft.color

    /** The bar of places, and a track or neutral chip a step off the card. */
    val Nav: Color @Composable get() = LocalPalette.current.navSurface.color
    val Track: Color @Composable get() = LocalPalette.current.track.color

    /** The vault card: its gradient, its words, its chip and its one button (contrast-tested as pairs in the rules module). */
    val VaultTop: Color @Composable get() = LocalPalette.current.vaultTop.color
    val VaultBottom: Color @Composable get() = LocalPalette.current.vaultBottom.color
    val OnVault: Color @Composable get() = LocalPalette.current.onVault.color
    val OnVaultMuted: Color @Composable get() = LocalPalette.current.onVaultMuted.color
    val VaultChip: Color @Composable get() = LocalPalette.current.vaultChip.color
    val OnVaultChip: Color @Composable get() = LocalPalette.current.onVaultChip.color
    val VaultAction: Color @Composable get() = LocalPalette.current.vaultAction.color
    val OnVaultAction: Color @Composable get() = LocalPalette.current.onVaultAction.color
    val VaultLine: Color @Composable get() = LocalPalette.current.vaultLine.color

    /** Thin lines; heavy ones in Outdoor mode. */
    val LineWidth: Dp @Composable get() = if (LocalPalette.current == Palettes.OUTDOOR) 2.dp else 1.dp

    /** Cards lift off the page by a soft shadow in the day look only; night and Outdoor rely on the line. */
    val Shadow: Dp @Composable get() = if (LocalPalette.current == Palettes.LIGHT) 2.dp else 0.dp

    /** The corner of a card (the design delta of 5 Dec: 20 for the cards of the page, 22 for the vault, 28 for a dialog). */
    val Corner = 20.dp
    val Sheet = 28.dp

    /** The corner of a small control inside a card (an icon tile), and of a status chip. */
    val Control = 12.dp
    val Chip = 10.dp

    /** The corner of the vault card. */
    val Vault = 22.dp

    /** Touch targets are at least this tall (gloves, one hand); the design's capsules and chips take [Tap], the rule's 48. */
    val Touch = 56.dp
    val Tap = 48.dp
    val Gap = 16.dp

    /** Between the sections of a page (the design: 20 to 24); cards of one section stay 12 apart. */
    val Section = 20.dp
}

/**
 * Sizes in sp, so every text also follows the font size the person set on the phone. Outdoor is a step larger and heavier.
 * The phone's own sans-serif, nothing bundled; digits of one width, so amounts and counts line up.
 * The design's tokens of 6 Dec (MD, 6 Dec: "follow designer"): headline 24, title 17, normal text 16, button words 15;
 * never below 15. Buttons stay 56 dp tall ([Look.Touch]).
 */
private fun type(outdoor: Boolean): Typography {
    val more = if (outdoor) OUTDOOR_STEP_SP else 0
    val body = if (outdoor) FontWeight.Medium else FontWeight.Normal
    val base = TextStyle(fontFamily = FontFamily.SansSerif, fontFeatureSettings = "tnum")
    return Typography(
        headlineMedium = base.copy(fontSize = (24 + more).sp, lineHeight = (30 + more).sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.02).em),
        titleMedium = base.copy(fontSize = (17 + more).sp, lineHeight = (23 + more).sp, fontWeight = FontWeight.Bold, letterSpacing = (-0.01).em),
        bodyLarge = base.copy(fontSize = (16 + more).sp, lineHeight = (24 + more).sp, fontWeight = body),
        bodyMedium = base.copy(fontSize = (15 + more).sp, lineHeight = (22 + more).sp, fontWeight = body),
        labelLarge = base.copy(fontSize = (15 + more).sp, lineHeight = (20 + more).sp, fontWeight = FontWeight.Bold, letterSpacing = 0.01.em),
        labelMedium = base.copy(fontSize = (15 + more).sp, lineHeight = (20 + more).sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.01.em),
        // Material's own parts (a dialog's title, small print, the number on the bar) use these: never below 15. Every
        // style is set here, so no Material default (some are 11 to 14) can appear. Display sizes are Material's own.
        titleSmall = base.copy(fontSize = (15 + more).sp, lineHeight = (20 + more).sp, fontWeight = FontWeight.SemiBold),
        headlineLarge = base.copy(fontSize = (32 + more).sp, lineHeight = (40 + more).sp, fontWeight = FontWeight.Bold),
        displayLarge = base.copy(fontSize = (57 + more).sp, lineHeight = (64 + more).sp, fontWeight = body),
        displayMedium = base.copy(fontSize = (45 + more).sp, lineHeight = (52 + more).sp, fontWeight = body),
        displaySmall = base.copy(fontSize = (36 + more).sp, lineHeight = (44 + more).sp, fontWeight = body),
        headlineSmall = base.copy(fontSize = (24 + more).sp, lineHeight = (32 + more).sp, fontWeight = body),
        titleLarge = base.copy(fontSize = (22 + more).sp, lineHeight = (28 + more).sp, fontWeight = body),
        bodySmall = base.copy(fontSize = (15 + more).sp, lineHeight = (22 + more).sp, fontWeight = body),
        labelSmall = base.copy(fontSize = (15 + more).sp, lineHeight = (20 + more).sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.01.em),
    )
}

/** Outdoor's own step up, in sp, on every text style; the smallest style is [SMALLEST_SP]. */
private const val OUTDOOR_STEP_SP = 2
private const val SMALLEST_SP = 15

/** P317: the most the text grows in total, choice and Outdoor's step together; the screens are tested up to this. */
const val MOST_TEXT_SCALE = 2.0f

/** P317, Display: the person's text size, kept on this phone (`display`, key `text-size`). [scale] null = the phone's own. */
enum class TextSize(val label: String, val scale: Float?) {
    PHONE("Follow the phone", null), NORMAL("Normal", 1.0f), LARGE("Large", 1.3f), LARGER("Larger", 1.6f);

    companion object {
        /** What is kept; anything unknown (or nothing yet) follows the phone. */
        fun from(kept: String?): TextSize = entries.firstOrNull { it.name == kept } ?: PHONE
    }
}

/**
 * The font scale the app draws with: the choice, or the phone's own, never so large that the smallest text (with
 * Outdoor's step on top) grows past [MOST_TEXT_SCALE].
 */
fun textScale(choice: TextSize, phone: Float, outdoor: Boolean): Float =
    minOf(choice.scale ?: phone, if (outdoor) MOST_TEXT_SCALE * SMALLEST_SP / (SMALLEST_SP + OUTDOOR_STEP_SP) else MOST_TEXT_SCALE)

/** P317: the density the app draws with (the chosen text size), for the dialogs and sheets below. */
private val LocalAppDensity = staticCompositionLocalOf<Density?> { null }

/**
 * P317: a dialog or sheet draws in a window of its own, which takes the phone's own density again; this gives its
 * content the app's text size back. Outside [ErpTheme] it changes nothing.
 */
@Composable
fun KeepTextSize(content: @Composable () -> Unit) {
    val app = LocalAppDensity.current ?: return content()
    CompositionLocalProvider(LocalDensity provides app, content = content)
}

/** A full dialog at the app's text size ([KeepTextSize]); everything else as Compose's own `Dialog`. */
@Composable
fun AppDialog(onDismissRequest: () -> Unit, properties: DialogProperties = DialogProperties(), content: @Composable () -> Unit) =
    Dialog(onDismissRequest, properties) { KeepTextSize(content) }

/**
 * A question dialog at the app's text size ([KeepTextSize]); everything else as Material's own `AlertDialog`. P320: a
 * question longer than the window scrolls here, and its buttons stay on the screen; a line under the text says that more
 * follows, until its end is reached. A text that scrolls by itself needs a height with an end, or it stops the app;
 * so no `fillMaxHeight` in a question.
 */
@Composable
fun AppAlertDialog(onDismissRequest: () -> Unit, confirmButton: @Composable () -> Unit, dismissButton: @Composable () -> Unit, text: @Composable () -> Unit) =
    AlertDialog(onDismissRequest, { KeepTextSize(confirmButton) }, dismissButton = { KeepTextSize(dismissButton) }, text = {
        KeepTextSize {
            val scroll = rememberScrollState()
            Box {
                Box(Modifier.verticalScroll(scroll).heightIn(max = 10_000.dp)) { text() }
                if (scroll.canScrollForward) Box(Modifier.matchParentSize().testTag(MORE_BELOW), Alignment.BottomCenter) { HorizontalDivider(color = Look.Line, thickness = 2.dp) }
            }
        }
    })

/** The line under a question that goes on below ([AppAlertDialog]). */
internal const val MORE_BELOW = "more-below"

/** Every screen now takes the design's 24 and 17 from the theme itself; this wrapper does nothing (its 6 uses go in S9). */
@Composable
fun CockpitType(content: @Composable () -> Unit) = content()

/** Material's own parts (dialogs, fields, menus) take their corners from here: chip, control, card, vault, sheet. */
private val shapes = Shapes(
    extraSmall = RoundedCornerShape(Look.Chip),
    small = RoundedCornerShape(Look.Control),
    medium = RoundedCornerShape(Look.Corner),
    large = RoundedCornerShape(Look.Vault),
    extraLarge = RoundedCornerShape(Look.Sheet),
)

/** Wallpaper colours are deliberately not used: a status colour must mean the same, with the same contrast, on every phone. */
@Composable
fun ErpTheme(palette: Palette, textSize: TextSize = TextSize.PHONE, content: @Composable () -> Unit) {
    val scheme = (if (palette == Palettes.DARK) darkColorScheme() else lightColorScheme()).copy(
        primary = palette.accent.color,
        onPrimary = palette.onAccent.color,
        primaryContainer = palette.soft.color,
        onPrimaryContainer = palette.text.color,
        // The bar's selected label is drawn in "secondary": the accent, which LookTest holds to 7:1 (10:1 outdoors) on a
        // card; Material's own purple-grey failed outdoors (walk F15).
        secondary = palette.accent.color,
        onSecondary = palette.onAccent.color,
        secondaryContainer = palette.soft.color,
        onSecondaryContainer = palette.text.color,
        background = palette.ground.color,
        onBackground = palette.text.color,
        surface = palette.ground.color,
        onSurface = palette.text.color,
        surfaceVariant = palette.surface.color,
        onSurfaceVariant = palette.muted.color,
        surfaceContainerLow = palette.navSurface.color,
        surfaceContainer = palette.surface.color,
        surfaceContainerHigh = palette.track.color,
        outline = palette.line.color,
        // Material's hairlines too: the design's own pale hairline fails 3:1, so they take the tested line.
        outlineVariant = palette.line.color,
        error = palette.bad.color,
        onError = palette.ground.color,
        errorContainer = palette.badSoft.color,
        onErrorContainer = palette.text.color,
    )
    // P317: the phone's own density is kept (with its gentler growth of large text on newer phones) unless the choice
    // or the cap changes the scale; the bar's cap and the screens' layout switches read this same value.
    val phone = LocalDensity.current
    val scale = textScale(textSize, phone.fontScale, outdoor = palette == Palettes.OUTDOOR)
    val density = if (scale == phone.fontScale) phone else Density(phone.density, scale)
    CompositionLocalProvider(LocalPalette provides palette, LocalDensity provides density, LocalAppDensity provides density) {
        MaterialTheme(colorScheme = scheme, typography = type(palette == Palettes.OUTDOOR), shapes = shapes, content = content)
    }
}
