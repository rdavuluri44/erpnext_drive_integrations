package com.example.erp.app

import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.TextButton
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import android.content.Context
import android.media.AudioManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import android.os.Build
import android.view.HapticFeedbackConstants
import android.view.View
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.job

/** The shared building blocks. Screens are made only from these, so every screen keeps the same rules. */

enum class StatusKind(val mark: String, val word: String) {
    OK("✓", "OK"),
    WARN("!", "Check"),
    BAD("✕", "Failed"),
    NONE("○", "Not reached"), // an empty circle: a dash reads as a minus (walk F11)
    INFO("i", "Note"),
    WAIT("…", "Waiting"),
}

@Composable
internal fun StatusKind.color(): Color = when (this) {
    StatusKind.OK -> Look.Ok
    StatusKind.WARN, StatusKind.WAIT -> Look.Warn
    StatusKind.BAD -> Look.Bad
    StatusKind.NONE -> Look.Muted
    StatusKind.INFO -> Look.Accent
}

/** The quiet colour behind a pill or notice of this kind. */
@Composable
private fun StatusKind.tint(): Color = when (this) {
    StatusKind.OK -> Look.OkSoft
    StatusKind.WARN, StatusKind.WAIT -> Look.WarnSoft
    StatusKind.BAD -> Look.BadSoft
    StatusKind.NONE, StatusKind.INFO -> Look.Soft
}

/**
 * A plain status line: a mark, the text, and colour. It is never tappable, so its text must never name an
 * action ("open", "tap", "see"). A message that needs the person to act is an [ActionMessage]. [report] true: a red one is
 * an error the person got (P388, [reportError]), not a state such as "Rejected".
 */
@Composable
fun Status(kind: StatusKind, text: String, modifier: Modifier = Modifier, style: androidx.compose.ui.text.TextStyle = MaterialTheme.typography.bodyLarge, weight: FontWeight = FontWeight.SemiBold, report: Boolean = false) {
    Row(if (report) modifier.reportError(kind, text) else modifier, horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.Top) {
        Text(kind.mark, color = kind.color(), fontWeight = FontWeight.Bold, style = style)
        Text(text, color = kind.color(), fontWeight = weight, style = style)
    }
}

/**
 * P388: a red error sentence the person got ([Notice], [ActionMessage], [MissingRead], a [Status] that says so): a test
 * version reports it by itself ([PhoneReports.onError]), once it was drawn with at least half of it in view: one scrolled
 * away is not in the picture, so it waits until the person scrolls to it. The effect lives as long as the sentence is in
 * view, so the report knows whether it still is when its picture is drawn.
 */
internal fun Modifier.reportError(kind: StatusKind, text: String): Modifier = if (kind != StatusKind.BAD) this else composed {
    val context = LocalContext.current
    var inView by remember { mutableStateOf(false) }
    if (inView) LaunchedEffect(text) {
        repeat(2) { withFrameNanos {} } // the second frame begins after the first was drawn
        val shown = coroutineContext.job
        PhoneReports.onError(context, text) { shown.isActive }
        awaitCancellation()
    }
    onGloballyPositioned { inView = it.boundsInWindow().height >= it.size.height / 2f }
}

/**
 * P388 (the owner's review of #562): stands in every page or part that shows pay, bank details or a document's amounts, or
 * may do so: while it is on the screen, a report the app takes by itself goes without a picture. One asked for is as before.
 */
@Composable
internal fun NoErrorPicture() = DisposableEffect(Unit) {
    PhoneReports.payShown.incrementAndGet()
    onDispose { PhoneReports.payShown.decrementAndGet() }
}

/** The tinted square an icon sits in at the left of a row or a card (the design's 44 dp tile, its glyph 22 dp). */
@Composable
fun IconTile(icon: Int, modifier: Modifier = Modifier, tint: Color = Look.Accent, ground: Color = Look.Soft, glyph: androidx.compose.ui.unit.Dp = 22.dp) {
    Box(modifier.size(44.dp).background(ground, RoundedCornerShape(Look.Control)), contentAlignment = Alignment.Center) {
        Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(glyph), tint = tint)
    }
}

/** A short status word in a rounded tint, always with its mark, so it never depends on colour alone. */
@Composable
fun Pill(kind: StatusKind, word: String, modifier: Modifier = Modifier, icon: Int? = null) {
    Surface(modifier, shape = RoundedCornerShape(Look.Chip), color = kind.tint(), border = BorderStroke(Look.LineWidth, kind.color()), contentColor = kind.color()) {
        Row(Modifier.padding(horizontal = 10.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
            // b132: the designer's pills carry a line icon before the words in place of the mark; as large as the words.
            if (icon != null) Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(with(LocalDensity.current) { 16.sp.toDp() }))
            else Text(kind.mark, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.labelMedium)
            Text(word, style = MaterialTheme.typography.labelMedium)
        }
    }
}

/**
 * A tinted card that tells the person something: amber for "do this first", blue for "good to know", red for a
 * fault. Like [Status] it is never tappable, so its text must never name a tap. [report] false: a red one that is no
 * error the person got, so no report of it (P388).
 */
@Composable
fun Notice(kind: StatusKind, text: String, modifier: Modifier = Modifier, report: Boolean = true) {
    Surface((if (report) modifier.reportError(kind, text) else modifier).fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), color = kind.tint(), border = BorderStroke(Look.LineWidth, kind.color()), contentColor = Look.Ink) {
        Row(Modifier.padding(Look.Gap), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
            Text(kind.mark, color = kind.color(), fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodyLarge)
            Text(text, fontWeight = FontWeight.Medium, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

/** The words of the one question before sign-out (MD, 1 Dec 2026). */
const val SIGN_OUT_QUESTION = "Sign out? Your private key and your data on this phone will be erased."

/** The same question where the erased key is the only way to sign in, until re-key exists (second review, S4). */
const val SIGN_OUT_QUESTION_OWN_KEY = "$SIGN_OUT_QUESTION To use a new phone, show your face to the camera and your manager will confirm."

/**
 * The one question before sign-out: "Sign out" or "Cancel". Cancel, Back or a tap beside it change nothing. The same
 * dialog wherever sign-out is offered. It says first what waits on the phone unsent (core `Outbox`, I2; P370: also what
 * waits outside it, [otherUnsent], and that something cannot be read), each by what
 * it is; with [list] false (past the offline hours, rule 7: nothing kept is shown) only how many. It is read off the main
 * thread ([unsentParts]); until it is known "Sign out" cannot be tapped, "Cancel" can. One limit for the whole wait
 * ([UNSENT_WAIT_MS]): a change meanwhile reads again and never starts it anew; an answer after it still shows.
 */
@Composable
fun SignOutDialog(onSignOut: () -> Unit, onCancel: () -> Unit, list: Boolean = true) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val read by produceState<List<String>?>(null, OutboxStore.of(context).changes, list) {
        value = null
        value = unsentParts(context, list)
    }
    val late by produceState(false, read == null) {
        value = false
        if (read == null) {
            withContext(Dispatchers.Default) { delay(UNSENT_WAIT_MS) } // apart from the reads, which may hang
            value = true
        }
    }
    val unsent = read ?: if (late) notRead(list) else null
    AppAlertDialog(
        onDismissRequest = onCancel,
        // A build where the app's own key is the only sign-in (no browser sign-in): sign-out is a one-way door for now.
        text = {
            val question = if (TestParts.browserSignIn) SIGN_OUT_QUESTION else SIGN_OUT_QUESTION_OWN_KEY
            // The window scrolls ([AppAlertDialog]): a long list at a large text size never pushes the question out of reach.
            Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
                if (unsent == null) Status(StatusKind.WAIT, "Loading…")
                for (part in unsent.orEmpty() + question) Text(part, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            }
        },
        // The erasing choice looks different from Cancel, as the erase buttons do everywhere.
        confirmButton = { SmallAction("Sign out", onSignOut, enabled = unsent != null, danger = true) },
        dismissButton = { SmallAction("Cancel", onCancel) },
    )
}

/** How long the sign-out question waits for [unsentParts]: a phone that does not answer never keeps the person signed in. */
private const val UNSENT_WAIT_MS = 5_000L

/**
 * P370: the sign-out question's part about what waits ([unsentWords]), read off the main thread, each store once. Empty:
 * nothing waits. The read failed: [notRead].
 */
private suspend fun unsentParts(context: Context, list: Boolean): List<String> = withContext(Dispatchers.IO) {
    // On its own: a read that hangs is left behind, a child would be waited for.
    val reading = CoroutineScope(Dispatchers.IO).async { runCatching { listOfNotNull(unsentNow(context, list)) }.getOrNull() }
    reading.await() ?: notRead(list)
}

/** What waits is not known (read too late, or the read failed): that it cannot be read, so nothing is claimed. */
private fun notRead(list: Boolean): List<String> = listOfNotNull(unsentWords(emptyList(), list, unreadable = true, chatUnknown = true))

private fun unsentNow(context: Context, list: Boolean): String? {
    val outbox = OutboxStore.of(context)
    val waiting = outbox.waiting
    val chat = ChatStore.unsentCount(context)
    return unsentWords(
        waiting, list, otherUnsent(context, waiting, chat), outbox.unreadable, com.example.erp.face.TeamMarks.finalCount(context),
        ServerWalk.drawnWords(Safe(context).read(ServerWalk.DRAWN)).second, chatUnknown = chat == null,
    )
}

/**
 * A refusal shown to the person: the bad notice, with one short "no" buzz when it first shows (MD, 1 Dec 2026).
 * Use it wherever the server, the fingerprint or a check refused something the person did.
 */
@Composable
fun RefusalNotice(text: String, modifier: Modifier = Modifier, report: Boolean = true) {
    RefusalBuzz(text)
    Notice(StatusKind.BAD, text, modifier, report)
}

/**
 * One short buzz each time [key] becomes something new; none for null. For a refusal shown some other way. Once per
 * refusal: turning the phone or coming back to the app does not buzz the same one again.
 */
@Composable
fun RefusalBuzz(key: String?) {
    val view = LocalView.current
    // Only a short number of the words is kept across a turn, never the words themselves (they may hold a name).
    var buzzed by rememberSaveable { mutableStateOf<Int?>(null) }
    LaunchedEffect(key) {
        if (key != null && key.hashCode() != buzzed) {
            buzzNo(view)
            buzzed = key.hashCode()
        }
    }
}

/**
 * The refusal buzz; true when the phone was asked to give it. The phone's own settings win: nothing on silent
 * without vibration, and the phone itself skips it when touch vibration is off. It is the screen's own touch
 * feedback, so no permission is needed. Before Android 11 there is no "reject" feel: a long press stands in.
 */
fun buzzNo(view: View): Boolean {
    if (view.context.getSystemService(AudioManager::class.java)?.ringerMode == AudioManager.RINGER_MODE_SILENT) return false
    return view.performHapticFeedback(if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.LONG_PRESS)
}

/**
 * The row card: an icon in a tinted square, a title on its own line and under it one line of text with, when
 * the card has a state, a pill at the right. With large text on the phone the pill moves under the text, so
 * nothing is squeezed. With [onClick] the whole card is one tap target.
 */
@Composable
fun RowCard(
    icon: Int,
    title: String,
    text: String,
    modifier: Modifier = Modifier,
    pill: Pair<StatusKind, String>? = null,
    selected: Boolean = false,
    /** The tile in the warning colours: a row that came back and needs a fix. */
    warn: Boolean = false,
    /** A chevron at the right (a row of a list that opens a page), and the row's least height. */
    chevron: Boolean = false,
    minHeight: androidx.compose.ui.unit.Dp = Look.Touch,
    onClick: (() -> Unit)? = null,
) {
    val pillBelow = LocalDensity.current.fontScale > 1.3f
    val shape = RoundedCornerShape(Look.Corner)
    val border = BorderStroke(if (selected) 2.dp else Look.LineWidth, if (selected) Look.Accent else Look.Line)
    val color = if (selected) Look.Soft else Look.Surface
    val inside = @Composable {
        Row(Modifier.padding(Look.Gap), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            if (warn) IconTile(icon, tint = Look.Warn, ground = Look.WarnSoft) else IconTile(icon, ground = if (selected) Look.Surface else Look.Soft)
            // The title keeps the card's full width; the pill shares the smaller second line.
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(title, style = MaterialTheme.typography.titleMedium)
                if (pill == null || pillBelow) {
                    if (text.isNotEmpty()) Text(text, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                    if (pill != null) Pill(pill.first, pill.second)
                } else {
                    // The pill sits at the right of the line; when the two do not fit side by side it moves under the text,
                    // so a long pill never squeezes the text away.
                    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.spacedBy(4.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                        Text(text, Modifier.padding(end = 8.dp), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                        Pill(pill.first, pill.second)
                    }
                }
            }
            if (chevron) Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, modifier = Modifier.size(24.dp), tint = Look.Muted)
        }
    }
    val size = modifier.fillMaxWidth().heightIn(min = minHeight)
    if (onClick != null) Surface(onClick, size, shape = shape, border = border, color = color, contentColor = Look.Ink, shadowElevation = Look.Shadow, content = inside)
    else Surface(size, shape = shape, border = border, color = color, contentColor = Look.Ink, shadowElevation = Look.Shadow, content = inside)
}

/**
 * A message the person must act on. It cannot be built without the action: [onAct] is required, so a message
 * that says "open" always opens something (the "no dead ends" rule).
 */
@Composable
fun ActionMessage(kind: StatusKind, text: String, actionLabel: String, onAct: () -> Unit, modifier: Modifier = Modifier, report: Boolean = true) {
    Panel(modifier) {
        Status(kind, text, report = report)
        MainButton(actionLabel, onAct)
    }
}

@Composable
fun Panel(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Surface(modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), border = BorderStroke(Look.LineWidth, Look.Line), color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) { content() }
    }
}

/**
 * The one main button of a screen. [forward] adds the arrow of a step that leads on. While it waits its words stay readable
 * (never faded), on a pale ground with an edge. [inside]: the room around the words, less where buttons share a row.
 */
@Composable
fun MainButton(label: String, onClick: () -> Unit, modifier: Modifier = Modifier, forward: Boolean = false, enabled: Boolean = true, icon: Int? = null, inside: PaddingValues = ButtonDefaults.ContentPadding) {
    Button(
        onClick, modifier.fillMaxWidth().heightIn(min = Look.Touch), enabled = enabled, shape = RoundedCornerShape(Look.Touch / 2),
        colors = ButtonDefaults.buttonColors(disabledContainerColor = Look.Soft, disabledContentColor = Look.Ink), border = if (enabled) null else BorderStroke(Look.LineWidth, Look.Line),
        contentPadding = inside,
    ) {
        // b132: the designer's icon before the words (the fingerprint on a decision), as large as the words.
        if (icon != null) Icon(painterResource(icon), contentDescription = null, modifier = Modifier.padding(end = 8.dp).size(with(LocalDensity.current) { 20.sp.toDp() }))
        Text(label, style = MaterialTheme.typography.labelLarge)
        if (forward) Icon(painterResource(R.drawable.ic_forward), contentDescription = null, modifier = Modifier.padding(start = 10.dp))
    }
}

/**
 * A second, quieter button. [danger] is for an action that takes something away; it never sits beside the main button.
 * b132: [icon] before the words; [quiet]: the look's line as its edge and the ink as its words (the designer's neutral
 * "Remind me later"), 48 dp high.
 */
@Composable
fun OutlineButton(label: String, onClick: () -> Unit, modifier: Modifier = Modifier, danger: Boolean = false, icon: Int? = null, quiet: Boolean = false, enabled: Boolean = true, inside: PaddingValues = ButtonDefaults.ContentPadding) {
    val ink = if (!enabled) Look.Muted else if (danger) Look.Bad else if (quiet) Look.Ink else Look.Accent
    OutlinedButton(
        onClick,
        modifier.fillMaxWidth().heightIn(min = if (quiet) Look.Tap else Look.Touch),
        enabled = enabled,
        shape = RoundedCornerShape(Look.Touch / 2),
        border = BorderStroke(if (quiet || !enabled) Look.LineWidth else 2.dp, if (quiet) Look.Line else ink),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = ink, disabledContentColor = ink),
        contentPadding = inside,
    ) {
        if (icon != null) Icon(painterResource(icon), contentDescription = null, modifier = Modifier.padding(end = 8.dp).size(with(LocalDensity.current) { 18.sp.toDp() }))
        Text(label, style = MaterialTheme.typography.labelLarge)
    }
}

/**
 * The bar at the top of a step: back at the left, the step chip in the middle, help at the right, always in the
 * same places. A part is drawn only when it has somewhere to lead.
 */
@Composable
fun TopBar(modifier: Modifier = Modifier, step: Pair<Int, Int>? = null, onBack: (() -> Unit)? = null, onHelp: (() -> Unit)? = null) {
    Row(modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(48.dp)) {
            if (onBack != null) IconButton(onBack, Modifier.size(48.dp)) { Icon(painterResource(R.drawable.ic_back), contentDescription = "Back", tint = Look.Ink) }
        }
        Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
            if (step != null) {
                Surface(shape = RoundedCornerShape(50), color = Look.Soft, contentColor = Look.Ink) {
                    Text("STEP ${step.first} OF ${step.second}", Modifier.padding(horizontal = 14.dp, vertical = 6.dp), style = MaterialTheme.typography.labelMedium)
                }
            }
        }
        Box(Modifier.size(48.dp)) {
            if (onHelp != null) IconButton(onHelp, Modifier.size(48.dp)) { Icon(painterResource(R.drawable.ic_help), contentDescription = "Help", tint = Look.Ink) }
        }
    }
}

/** The small label in capitals above a title. */
@Composable
fun Eyebrow(text: String, modifier: Modifier = Modifier) {
    Text(text.uppercase(), modifier, color = Look.Accent, style = MaterialTheme.typography.labelMedium, letterSpacing = 1.sp)
}

/**
 * A page's picture (P386): small and plain, never on a filled square, so nobody takes it for a button. A fingerprint is
 * never drawn as a page's picture: Android's own box shows where the sensor is.
 */
@Composable
fun PageMark(icon: Int, modifier: Modifier = Modifier) {
    Icon(painterResource(icon), contentDescription = null, modifier = modifier.size(32.dp), tint = Look.Accent)
}

/** A setting with its explanation. The whole row is the switch, so it is easy to hit and is read out as one thing. */
@Composable
fun SwitchRow(title: String, explanation: String, checked: Boolean, onChange: (Boolean) -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier.fillMaxWidth().heightIn(min = Look.Touch).toggleable(checked, role = Role.Switch, onValueChange = onChange),
        horizontalArrangement = Arrangement.spacedBy(Look.Gap),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            Text(explanation, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
        Switch(checked, onCheckedChange = null)
    }
}

/**
 * One of several choices of which at most one is taken: a round mark and the words, one touch-high row. Looks like
 * a choice, not like a way to another screen.
 */
@Composable
fun Choice(label: String, chosen: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier.fillMaxWidth().heightIn(min = Look.Touch).selectable(chosen, role = Role.RadioButton, onClick = onClick),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RadioButton(chosen, onClick = null, colors = RadioButtonDefaults.colors(selectedColor = Look.Accent, unselectedColor = Look.Muted))
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    }
}

/** One line with one action at its end: something to know now, without taking the screen. */
@Composable
fun LineBar(text: String, actionLabel: String, onAct: () -> Unit, modifier: Modifier = Modifier, second: Pair<String, () -> Unit>? = null) {
    Surface(modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), border = BorderStroke(2.dp, Look.Accent), color = Look.Soft, contentColor = Look.Ink) {
        Row(Modifier.padding(start = 14.dp, end = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(text, Modifier.weight(1f).padding(vertical = 8.dp), style = MaterialTheme.typography.titleMedium)
            second?.let { (label, act) -> SmallAction(label, act) }
            SmallAction(actionLabel, onAct)
        }
    }
}

/** A small action inside a card or a line: touch-high, as wide as its word. [says] is what a screen reader reads. */
@Composable
fun SmallAction(label: String, onClick: () -> Unit, modifier: Modifier = Modifier, says: String? = null, enabled: Boolean = true, danger: Boolean = false) {
    TextButton(onClick, modifier.heightIn(min = Look.Touch).then(if (says != null) Modifier.semantics { contentDescription = says } else Modifier), enabled = enabled) {
        Text(label, style = MaterialTheme.typography.labelLarge, color = if (!enabled) Look.Muted else if (danger) Look.Bad else Look.Accent)
    }
}

/**
 * The heading of a group of cards on a page: the title at the left and, when there is one, a count at the right. Never
 * in capitals (the design's rule for Cockpit). Read out as a heading.
 */
@Composable
fun SectionHeader(title: String, modifier: Modifier = Modifier, count: String? = null, bucket: Boolean = false) {
    // [bucket]: the design's 15 sp bold heading of a bucket in a list ("Later (1)"), 16 dp under what is above it.
    Row(modifier.fillMaxWidth().padding(top = if (bucket) 4.dp else 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, Modifier.weight(1f).semantics { heading() }, style = if (bucket) MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Bold) else MaterialTheme.typography.titleMedium, color = Look.Ink)
        if (count != null) Text(count, style = MaterialTheme.typography.labelMedium, color = Look.Muted)
    }
}

/**
 * A capsule that names where a card leads, 48 dp high as the design's tonal pill. A picture of a button only: the card
 * around it is the one tap target.
 */
@Composable
fun Capsule(label: String, modifier: Modifier = Modifier) {
    Surface(modifier, shape = RoundedCornerShape(50), color = Look.Soft, contentColor = Look.Accent, border = BorderStroke(Look.LineWidth, Look.Accent)) {
        Row(Modifier.heightIn(min = 48.dp).padding(horizontal = 16.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(label, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
            Icon(painterResource(R.drawable.ic_forward), contentDescription = null, modifier = Modifier.size(18.dp))
        }
    }
}

/**
 * The capsule as a real button (the design's tonal pill): 48 dp high, as wide as its words, with [icon] before them
 * where one is given. [filled]: in the accent, for the one short main action beside a page's title ("New task").
 */
@Composable
fun CapsuleButton(label: String, onClick: () -> Unit, modifier: Modifier = Modifier, icon: Int? = null, filled: Boolean = false) {
    OutlinedButton(
        onClick, modifier.heightIn(min = 48.dp), shape = RoundedCornerShape(50), border = BorderStroke(Look.LineWidth, Look.Accent),
        colors = ButtonDefaults.outlinedButtonColors(containerColor = if (filled) Look.Accent else Look.Soft, contentColor = if (filled) MaterialTheme.colorScheme.onPrimary else Look.Accent),
    ) {
        // As large as the words beside it, also at a large font size (a size in sp, not dp).
        if (icon != null) Icon(painterResource(icon), contentDescription = null, modifier = Modifier.padding(end = 6.dp).size(with(LocalDensity.current) { 18.sp.toDp() }))
        Text(label, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
    }
}

/**
 * One of a row of filters (the design's filter chips, 48 dp high): the chosen one is filled with the accent and carries
 * the mark, so it is never told by colour alone. Read out as a tab.
 */
@Composable
fun ChoiceChip(label: String, selected: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier, icon: Int? = null) {
    Surface(
        selected = selected, onClick = onClick, modifier = modifier.heightIn(min = 48.dp).semantics { role = Role.Tab }, shape = RoundedCornerShape(50),
        color = if (selected) Look.Accent else Look.Surface, contentColor = if (selected) MaterialTheme.colorScheme.onPrimary else Look.Ink,
        border = BorderStroke(Look.LineWidth, if (selected) Look.Accent else Look.Line),
    ) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            if (selected) Text(StatusKind.OK.mark, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.labelMedium)
            else if (icon != null) Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(with(LocalDensity.current) { 18.sp.toDp() }))
            Text(label, style = MaterialTheme.typography.labelMedium)
        }
    }
}

/**
 * The design's segmented bar (Mine | Team; Waiting | Done | Sent): one capsule in equal parts, the chosen part filled
 * with the accent and carrying the mark (never colour alone), each part 48 dp high and read out as a tab, its word at
 * 15 sp. When a word would not fit its part on one line, and always from a font size of 1.3, the parts stand one
 * above the other, so no word is broken.
 */
@Composable
fun Segmented(words: List<String>, current: Int, onChoose: (Int) -> Unit, modifier: Modifier = Modifier) = androidx.compose.foundation.layout.BoxWithConstraints(modifier.fillMaxWidth()) {
    val style = MaterialTheme.typography.labelMedium
    // Side by side only while every word, with the mark beside it, fits its part on one line (measured, so it holds in
    // every look and width); and never from a font size of 1.3.
    val measurer = androidx.compose.ui.text.rememberTextMeasurer()
    val room = constraints.maxWidth / words.size - with(LocalDensity.current) { 24.dp.roundToPx() }
    val stacked = LocalDensity.current.fontScale >= 1.3f || words.any { measurer.measure("${StatusKind.OK.mark} $it", style.copy(fontWeight = FontWeight.Bold), maxLines = 1).size.width > room }
    val shape = if (stacked) RoundedCornerShape(Look.Corner) else RoundedCornerShape(50)
    val parts = @Composable { part: Modifier ->
        words.forEachIndexed { index, word ->
            val on = index == current
            Surface(
                selected = on, onClick = { onChoose(index) }, modifier = part.heightIn(min = 48.dp).semantics { role = Role.Tab }, shape = androidx.compose.ui.graphics.RectangleShape,
                color = if (on) Look.Accent else Look.Surface, contentColor = if (on) MaterialTheme.colorScheme.onPrimary else Look.Ink,
            ) {
                Row(Modifier.padding(horizontal = 8.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally), verticalAlignment = Alignment.CenterVertically) {
                    if (on) Text(StatusKind.OK.mark, fontWeight = FontWeight.Bold, style = style)
                    Text(word, style = style)
                }
            }
        }
    }
    val frame = Modifier.fillMaxWidth().clip(shape).border(Look.LineWidth, Look.Line, shape)
    if (stacked) Column(frame) { parts(Modifier.fillMaxWidth()) }
    else Row(frame.height(androidx.compose.foundation.layout.IntrinsicSize.Min)) { parts(Modifier.weight(1f).fillMaxHeight()) }
}

/**
 * The calm foot of a list (the delta of 5 Dec): one muted line that says where the list stands ([note]) and, centred
 * under it, the tonal "Read it again" pill, 48 dp high and 180 dp wide or more.
 */
@Composable
fun ReadAgain(note: String?, onRead: () -> Unit, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        if (note != null) Text(note, style = MaterialTheme.typography.bodyMedium, color = Look.Muted, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        CapsuleButton("Read it again", onRead, Modifier.widthIn(min = 180.dp), icon = R.drawable.ic_refresh)
    }
}

/** One block of rows on one card (the design's grouped surface): [rows] with an inset hairline between them. */
@Composable
fun GroupCard(modifier: Modifier = Modifier, rows: List<@Composable () -> Unit>) {
    Surface(modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), border = BorderStroke(Look.LineWidth, Look.Line), color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow) {
        Column {
            rows.forEachIndexed { index, row ->
                if (index > 0) androidx.compose.material3.HorizontalDivider(Modifier.padding(horizontal = 8.dp), thickness = Look.LineWidth, color = Look.Line)
                row()
            }
        }
    }
}

/**
 * A row of a [GroupCard]: the icon tile, the title, one short line and a chevron; 60 dp or more, taller with large text.
 * [count]: how many wait there, in words (AD0: "3 waiting", never a bare number), before the chevron; from a font size
 * of 1.5 under the line, so the title is never squeezed. [pill]: its state, under the line. [selected]: open beside the
 * list on a large screen: the soft ground and a bar at the left. [onClick] null: a row that leads nowhere, no chevron.
 */
@Composable
fun GroupRow(icon: Int, title: String, text: String, count: String? = null, pill: Pair<StatusKind, String>? = null, selected: Boolean = false, report: Boolean = false, onClick: (() -> Unit)?) {
    val countBelow = LocalDensity.current.fontScale >= 1.5f
    val bar = Look.Accent
    Row(
        Modifier.fillMaxWidth().heightIn(min = 60.dp)
            .then(if (selected) Modifier.background(Look.Soft).drawBehind { drawRect(bar, size = size.copy(width = 3.dp.toPx())) }.semantics { this.selected = true } else Modifier)
            .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier).padding(horizontal = 14.dp, vertical = 10.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        IconTile(icon, ground = if (selected) Look.Surface else Look.Soft)
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            if (text.isNotEmpty()) Text(text, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            if (pill != null) Pill(pill.first, pill.second, (if (report) Modifier.reportError(pill.first, pill.second) else Modifier).padding(top = 4.dp))
            if (count != null && countBelow) Text(count, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold, color = Look.Ink)
        }
        if (count != null && !countBelow) Text(count, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold, color = Look.Ink)
        if (onClick != null) Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, tint = Look.Muted)
    }
}

/** A short fact with its own small icon ("Owner only" with the padlock, "Changed" with the tick), in full ink: never a pale grey. */
@Composable
fun IconTag(icon: Int, text: String, modifier: Modifier = Modifier, ink: Color = Look.Muted, ground: Color = Look.Track) {
    Surface(modifier, shape = RoundedCornerShape(Look.Chip), color = ground, contentColor = ink, border = BorderStroke(Look.LineWidth, Look.Line)) {
        Row(Modifier.padding(horizontal = 10.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(with(LocalDensity.current) { 18.sp.toDp() }))
            Text(text, style = MaterialTheme.typography.labelMedium)
        }
    }
}

/** A few words that are not a status (a task's kind, its priority) in a quiet chip on the track colour: no mark, no colour of its own. */
@Composable
fun Tag(text: String, modifier: Modifier = Modifier) {
    Surface(modifier, shape = RoundedCornerShape(Look.Chip), color = Look.Track, contentColor = Look.Ink, border = BorderStroke(Look.LineWidth, Look.Line)) {
        Text(text, Modifier.padding(horizontal = 10.dp, vertical = 6.dp), style = MaterialTheme.typography.labelMedium)
    }
}

/**
 * The green card (design C1, the owner's shape of 5 Dec; the delta of 5 Dec: compact): the label row, with the small
 * chips at its right on the same line ("! N urgent" and one chip per other kind with a place of its own, [chips]; they
 * wrap under the label only when they do not fit), the big figure, one summary [line], and one pill as wide as the
 * card ([action]). The card's own numbers: 22 dp corners, 16 dp padding, 4 dp between the rows, 12 before the pill,
 * which is 48 dp; the card's rim is the look's own ([Look.VaultLine]). About 190 to 200 dp tall in all.
 */
@Composable
fun VaultCard(label: String, figure: String, line: String, modifier: Modifier = Modifier, chip: String? = null, action: Pair<String, () -> Unit>? = null, actionIcon: Int? = null, chips: List<Pair<String, () -> Unit>> = emptyList()) {
    val shape = RoundedCornerShape(Look.Vault)
    Surface(modifier.fillMaxWidth(), shape = shape, color = Look.VaultTop, contentColor = Look.OnVault, border = BorderStroke(Look.LineWidth, Look.VaultLine), shadowElevation = Look.Shadow * 2) {
        Column(Modifier.background(Brush.verticalGradient(listOf(Look.VaultTop, Look.VaultBottom))).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                Text(label, Modifier.padding(end = 8.dp), style = MaterialTheme.typography.labelMedium, color = Look.OnVaultMuted)
                if (chip != null) Box(Modifier.heightIn(min = Look.Tap), contentAlignment = Alignment.Center) { VaultChip(StatusKind.WARN.mark, chip) }
                // A chip that leads somewhere: the chip's look, a 48 dp tap target around it.
                for ((words, go) in chips) Box(Modifier.heightIn(min = Look.Tap).clickable(onClick = go), contentAlignment = Alignment.Center) { VaultChip(null, words, R.drawable.ic_forward) }
            }
            Text(figure, style = MaterialTheme.typography.headlineMedium.copy(fontSize = 30.sp, lineHeight = 36.sp))
            if (line.isNotEmpty()) Text(line, style = MaterialTheme.typography.bodyMedium, color = Look.OnVaultMuted)
            if (action != null) {
                Button(
                    action.second, Modifier.padding(top = 8.dp).fillMaxWidth().heightIn(min = Look.Tap), shape = RoundedCornerShape(50),
                    colors = ButtonDefaults.buttonColors(containerColor = Look.VaultAction, contentColor = Look.OnVaultAction),
                ) {
                    // As large as the words beside it, also at a large font size (a size in sp, not dp).
                    if (actionIcon != null) Icon(painterResource(actionIcon), contentDescription = null, modifier = Modifier.padding(end = 8.dp).size(with(LocalDensity.current) { 18.sp.toDp() }))
                    Text(action.first, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

/** The small chip on the green card: an optional bold [mark] before the [words], an optional glyph after them. */
@Composable
private fun VaultChip(mark: String?, words: String, icon: Int? = null) {
    Surface(shape = RoundedCornerShape(50), color = Look.VaultChip, contentColor = Look.OnVaultChip, border = BorderStroke(Look.LineWidth, Look.OnVaultChip)) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            if (mark != null) Text(mark, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.labelMedium)
            Text(words, style = MaterialTheme.typography.labelMedium)
            if (icon != null) Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(with(LocalDensity.current) { 15.sp.toDp() }))
        }
    }
}

/**
 * A white card of the page with a title, a large [figure] at its right, a line under the title and, when [progress]
 * (0 to 1) is given, a solid 6 dp track inside the look's line, with the accent filling it in proportion. Then, without a divider (the delta
 * of 5 Dec: the spacing separates them): the state as a pill and, when the card leads somewhere, a capsule that
 * names the place, on one line where they fit. The whole card is one tap target. With large text the figure moves
 * under the title, so nothing is squeezed; [rows] are drawn between the line and the footer.
 */
@Composable
fun ProgressCard(
    title: String, line: String, modifier: Modifier = Modifier, figure: String? = null, progress: Float? = null,
    pill: Pair<StatusKind, String>? = null, action: String? = null, onClick: (() -> Unit)? = null, rows: (@Composable ColumnScope.() -> Unit)? = null,
) {
    val shape = RoundedCornerShape(Look.Corner)
    val border = BorderStroke(Look.LineWidth, Look.Line)
    val inside = @Composable {
        Column(Modifier.padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.spacedBy(4.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                Text(title, Modifier.padding(end = 12.dp), style = MaterialTheme.typography.titleMedium)
                // The design's 19 sp bold figure: two over the card's title.
                if (figure != null) Text(figure, style = MaterialTheme.typography.titleMedium.let { it.copy(fontSize = (it.fontSize.value + 2).sp, lineHeight = (it.lineHeight.value + 2).sp) }, color = Look.Accent)
            }
            if (line.isNotEmpty()) Text(line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            if (progress != null) {
                // A solid 6 dp bar: the track is told from the card by the look's line around it (3:1), the filled part by the accent.
                val bar = RoundedCornerShape(50)
                Box(Modifier.fillMaxWidth().clip(bar).background(Look.Track).border(Look.LineWidth, Look.Line, bar).padding(Look.LineWidth)) {
                    Box(Modifier.fillMaxWidth(progress.coerceIn(0f, 1f)).height(6.dp).background(Look.Accent, bar))
                }
            }
            rows?.invoke(this)
            if (pill != null || (action != null && onClick != null)) {
                FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                    if (pill != null) Pill(pill.first, pill.second, Modifier.padding(end = 8.dp)) else Box(Modifier)
                    if (action != null && onClick != null) Capsule(action)
                }
            }
        }
    }
    val size = modifier.fillMaxWidth().heightIn(min = Look.Touch)
    if (onClick != null) Surface(onClick, size, shape = shape, border = border, color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow, content = inside)
    else Surface(size, shape = shape, border = border, color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow, content = inside)
}
