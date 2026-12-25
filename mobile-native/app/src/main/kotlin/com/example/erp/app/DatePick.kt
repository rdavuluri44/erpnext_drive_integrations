package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ModalBottomSheetProperties
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.SecureFlagPolicy
import com.example.erp.core.DayWords
import com.example.erp.core.MyHr
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.util.Locale

/*
 * P314: one way to pick every date (the agreed texts are in core DayWords; the designer's spec of 20 Dec, group D).
 * Chips first, then "Pick a day" opens our own month grid ([MonthGrid]) in a full-height sheet; the chosen date is
 * always written with its weekday. Material's picker failed the Samsung trial at text 2.0 on a 320 dp phone.
 */

/** What a note under the calendar marks in its days (MK1 holiday, MK2 already asked): a small icon in the cell. */
internal enum class NoteKind(val icon: Int) { HOLIDAY(R.drawable.ic_cal_holiday), ASKED(R.drawable.ic_cal_asked) }

/** A note under the calendar, shown while the month on screen holds one of its days (MK1, MK2). */
internal data class DayNote(val from: LocalDate, val to: LocalDate, val words: String, val kind: NoteKind)

/** One day (D1): the chips, "Pick a day", and the weekday + date line under them ([line], default DT1 to DT3). */
@Composable
internal fun DayPick(
    label: String, day: LocalDate, today: LocalDate, chips: List<Pair<String, LocalDate>>, allowed: (LocalDate) -> Boolean, blockedWhy: String?,
    onPick: (LocalDate) -> Unit, line: String = DayWords.dayLine(day, today),
) {
    var open by remember { mutableStateOf(false) }
    Text(label, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((words, chip) in chips) ChoiceChip(words, day == chip, { onPick(chip) })
        ChoiceChip(DayWords.PICK_A_DAY, chips.none { it.second == day }, { open = true }, icon = R.drawable.ic_calendar_grid)
    }
    Text(line, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    if (open) CalendarSheet(label, false, day, day, today, allowed, blockedWhy, emptyList(), null, { from, _ -> open = false; onPick(from) }, { open = false })
}

/**
 * A range (D2): the chips (CH7), "Pick a day", and our two existing labels ([labels], e.g. "First day" / "Last day"),
 * each with its weekday + date, then the leave days count of [countFor] (LC), which the calendar's summary shows too.
 */
@Composable
internal fun DaysPick(
    from: LocalDate, to: LocalDate, today: LocalDate, chips: List<Pair<String, LocalDate>>, allowed: (LocalDate) -> Boolean, blockedWhy: String?,
    notes: List<DayNote>, onPick: (LocalDate, LocalDate) -> Unit, labels: Pair<String, String>, countFor: ((LocalDate, LocalDate) -> String?)? = null,
) {
    var open by remember { mutableStateOf(false) }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((words, chip) in chips) ChoiceChip(words, from == chip && to == chip, { onPick(chip, chip) })
        ChoiceChip(DayWords.PICK_A_DAY, chips.none { from == it.second && to == it.second }, { open = true }, icon = R.drawable.ic_calendar_grid)
    }
    for ((label, day) in listOf(labels.first to from, labels.second to to)) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        Text(DayWords.dayLine(day, today), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    }
    countFor?.invoke(from, to)?.let { Status(StatusKind.INFO, it, style = MaterialTheme.typography.bodyMedium) }
    if (open) CalendarSheet(DayWords.PICK_A_DAY, true, from, to, today, allowed, blockedWhy, notes, countFor, { a, b -> open = false; onPick(a, b) }, { open = false })
}

/** The half day (D3): one chip per leave day (CH8) up to 14 days; longer leave: the calendar, limited to the leave. */
@Composable
internal fun HalfDayPick(from: LocalDate, to: LocalDate, half: LocalDate, today: LocalDate, onPick: (LocalDate) -> Unit, blockedWhy: String = DayWords.HALF_DAY_INSIDE) {
    val chips = DayWords.halfDayChips(from, to)
    if (chips == null) {
        DayPick(DayWords.WHICH_DAY, half, today, emptyList(), { !it.isBefore(from) && !it.isAfter(to) }, blockedWhy, onPick)
        return
    }
    Text(DayWords.WHICH_DAY, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold, color = Look.Accent)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((words, day) in chips) ChoiceChip(words, half == day, { onPick(day) })
    }
}

/** A month (D4): month chips, newest first, scrolling sideways (CH12; the spec's LazyRow, 8 dp apart). */
@Composable
internal fun MonthChips(months: List<YearMonth>, at: Int, today: LocalDate, onPick: (Int) -> Unit) {
    LazyRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        itemsIndexed(months) { index, month -> ChoiceChip(DayWords.monthChip(month, today), index == at, { onPick(index) }) }
    }
}

/** Card and block edges: 1 dp, Outdoor 2 dp (the look's own line). */
@Composable
private fun edge(): BorderStroke = BorderStroke(Look.LineWidth, Look.Line)

/**
 * The full-height sheet (spec section 4): a top bar (close + title), the chosen days in words in a framed block
 * (DT1 to DT7, with the LC count), the month card with its two buttons and the grid, today's ring explained, the
 * reason some days cannot be picked (NP), the marks of the month shown (MK, icon + words), and a fixed footer with
 * Done. Its own window is kept off screenshots.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CalendarSheet(
    title: String, range: Boolean, from: LocalDate?, to: LocalDate?, today: LocalDate, allowed: (LocalDate) -> Boolean, blockedWhy: String?,
    notes: List<DayNote>, countFor: ((LocalDate, LocalDate) -> String?)?, onDone: (LocalDate, LocalDate) -> Unit, onCancel: () -> Unit,
) {
    var start by remember { mutableStateOf(from) }
    var end by remember { mutableStateOf(if (range) to else null) }
    var shown by remember { mutableStateOf(YearMonth.from(from ?: today)) }
    ModalBottomSheet(
        onDismissRequest = onCancel, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        properties = ModalBottomSheetProperties(securePolicy = SecureFlagPolicy.SecureOn),
        shape = RoundedCornerShape(topStart = Look.Sheet, topEnd = Look.Sheet), containerColor = Look.Ground, contentColor = Look.Ink, dragHandle = null,
    ) {
        // P317: the sheet is a window of its own; the app's text size again.
        KeepTextSize {
            BoxWithConstraints(Modifier.fillMaxWidth().fillMaxHeight().navigationBarsPadding()) {
                // Spec section 2 with our 48 dp rule: 12 dp margins from 360 dp, 20 on tablets, none below 360 (7 x 48 = 336 dp).
                val margin = when {
                    maxWidth >= 840.dp -> 20.dp
                    maxWidth >= 360.dp -> 12.dp
                    else -> 0.dp
                }
                val text = if (margin > 12.dp) margin else 12.dp
                Column(Modifier.fillMaxSize()) {
                    Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                        Box(
                            Modifier.size(48.dp).semantics { contentDescription = DayWords.CANCEL }.clickable(role = Role.Button, onClick = onCancel),
                            contentAlignment = Alignment.Center,
                        ) { Icon(painterResource(R.drawable.ic_back), contentDescription = null, tint = Look.Ink) }
                        Text(title, Modifier.weight(1f).padding(start = 8.dp), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                    }
                    Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Summary(range, start, end, today, countFor, Modifier.padding(horizontal = text))
                        Column(
                            Modifier.padding(horizontal = margin).widthIn(max = 520.dp).fillMaxWidth().border(edge(), RoundedCornerShape(Look.Corner))
                                .background(Look.Surface, RoundedCornerShape(Look.Corner)).padding(vertical = 8.dp),
                        ) {
                            MonthBar(shown) { shown = it }
                            MonthGrid(shown, today, start, end, allowed, blockedWhy, notes) { day ->
                                val a = start
                                if (!range) start = day
                                else if (a == null || end != null || day.isBefore(a)) { start = day; end = null } else end = day
                            }
                        }
                        Column(Modifier.padding(horizontal = text), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (YearMonth.from(today) == shown) TodayLegend()
                            if (blockedWhy != null) Notice(StatusKind.WARN, blockedWhy)
                            if (range && start != null && end == null) Status(StatusKind.INFO, DayWords.EARLIER_STARTS_AGAIN, style = MaterialTheme.typography.bodyMedium)
                            for (note in notes.filter { !YearMonth.from(it.to).isBefore(shown) && !YearMonth.from(it.from).isAfter(shown) }) {
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                                    Mark(note.kind, 20.dp)
                                    Text(note.words, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
                                }
                            }
                        }
                    }
                    // The fixed footer: the bar's ground with its top edge, Done 56 dp tall.
                    val line = Look.Line
                    val lineWidth = Look.LineWidth
                    Column(
                        Modifier.fillMaxWidth().background(Look.Nav).drawBehind { drawLine(line, Offset.Zero, Offset(size.width, 0f), lineWidth.toPx()) }
                            .padding(horizontal = 16.dp, vertical = 12.dp),
                    ) {
                        val first = start
                        MainButton(DayWords.DONE, { if (first != null) onDone(first, end ?: first) }, enabled = first != null && allowed(first) && allowed(end ?: first))
                    }
                }
            }
        }
    }
}

/** The chosen days in words (spec: a framed block; one day 20 sp bold in the accent; a range 17 sp bold, its count below). */
@Composable
private fun Summary(range: Boolean, start: LocalDate?, end: LocalDate?, today: LocalDate, countFor: ((LocalDate, LocalDate) -> String?)?, modifier: Modifier) {
    Column(
        modifier.fillMaxWidth().border(edge(), RoundedCornerShape(16.dp)).background(Look.Surface, RoundedCornerShape(16.dp)).padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        val title = MaterialTheme.typography.titleMedium
        if (!range) {
            Text(start?.let { DayWords.dayLine(it, today) } ?: DayWords.CHOOSE_FIRST, style = title.copy(fontSize = title.fontSize * 20f / 17f, lineHeight = TextUnit.Unspecified), color = Look.Accent)
        } else {
            Text(DayWords.rangeStep(start, end, today), style = title, color = Look.Ink)
            val counted = start?.let { countFor?.invoke(it, end ?: it) }
            if (counted != null) Status(StatusKind.INFO, counted, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

/** The month's name between its two 48 dp buttons (CH13 are their words). */
@Composable
private fun MonthBar(shown: YearMonth, onShow: (YearMonth) -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        MonthButton(DayWords.EARLIER_MONTH, back = true) { onShow(shown.minusMonths(1)) }
        Text(MyHr.month(shown), Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, color = Look.Ink, textAlign = TextAlign.Center)
        MonthButton(DayWords.LATER_MONTH, back = false) { onShow(shown.plusMonths(1)) }
    }
}

@Composable
private fun MonthButton(words: String, back: Boolean, onClick: () -> Unit) {
    Surface(onClick, Modifier.size(48.dp).semantics { contentDescription = words }, shape = RoundedCornerShape(Look.Control), color = Look.Track, contentColor = Look.Ink, border = edge()) {
        Box(contentAlignment = Alignment.Center) {
            Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, modifier = if (back) Modifier.scale(-1f, 1f) else Modifier)
        }
    }
}

/** MK3 outside the cell: a ring like today's, and "Today". */
@Composable
private fun TodayLegend() {
    val (width, color) = todayRing()
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(20.dp).border(width, color, CircleShape))
        Text(DayWords.TODAY, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
    }
}

/** Today's ring: 2 dp in the accent; Outdoor (the look with heavy lines) 2.5 dp in the text's black. */
@Composable
private fun todayRing(): Pair<Dp, Color> = if (Look.LineWidth > 1.dp) 2.5.dp to Look.Ink else 2.dp to Look.Accent

/** A mark's icon on its badge: a holiday on the warning tint, an earlier request on the highlight. */
@Composable
private fun Mark(kind: NoteKind, size: Dp) {
    val (ground, ink) = when (kind) {
        NoteKind.HOLIDAY -> Look.WarnSoft to Look.Warn
        NoteKind.ASKED -> Look.Soft to Look.Ink
    }
    Box(Modifier.size(size).background(ground, CircleShape), contentAlignment = Alignment.Center) {
        Icon(painterResource(kind.icon), contentDescription = null, tint = ink, modifier = Modifier.size(size * 0.8f))
    }
}

private val WEEKDAY: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE", Locale.ENGLISH)

/**
 * Our own month grid (spec sections 1 and 2), Monday first. From 336 dp of width: 7 equal columns of 48 dp or more.
 * Narrower (our 48 dp rule wins over the spec's 44.5 dp slots), each week stands in two rows, Monday to Thursday and
 * Friday to Sunday, every day with its weekday name: nothing is cut off or scrolled away. A day is at least 54 dp
 * tall (56 narrow); its number follows the phone's text up to a ceiling (24 narrow, 26, 30 on a tablet) and never
 * wraps; a 14 dp strip under it holds its mark (lock, holiday, asked) or "Today". Every colour pair is in LookTest.
 */
@Composable
private fun MonthGrid(month: YearMonth, today: LocalDate, start: LocalDate?, end: LocalDate?, allowed: (LocalDate) -> Boolean, blockedWhy: String?, notes: List<DayNote>, onTap: (LocalDate) -> Unit) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val seven = maxWidth / 7 >= 48.dp
        val tablet = maxWidth / 7 >= 64.dp
        val cell = maxWidth / (if (seven) 7 else 4)
        val density = LocalDensity.current
        val ceiling = when {
            tablet -> 30.dp
            seven -> 26.dp
            else -> 24.dp
        }
        fun fit(style: TextStyle, most: Dp) = with(density) { style.copy(fontSize = style.fontSize.toDp().coerceAtMost(most).toSp(), lineHeight = TextUnit.Unspecified) }
        val body = MaterialTheme.typography.bodyLarge
        val number = fit(if (tablet) body.copy(fontSize = body.fontSize * 17f / 16f) else body, ceiling)
        val weekday = fit(MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Bold), cell * 0.36f)
        // "Today" (15 sp, about 2.9 em wide) goes inside the cell only where it fits; otherwise the legend under the grid says it.
        val todayInCell = with(density) { MaterialTheme.typography.labelSmall.fontSize.toDp() } * 2.9f <= cell
        Column {
            if (seven) {
                Row {
                    for (i in 0 until 7) {
                        Box(Modifier.width(cell).heightIn(min = 32.dp), contentAlignment = Alignment.Center) {
                            Text(WEEKDAY.format(DayOfWeek.MONDAY.plus(i.toLong())), style = weekday, color = Look.Muted, maxLines = 1, softWrap = false)
                        }
                    }
                }
            }
            val lead = month.atDay(1).dayOfWeek.value - 1
            val weeks = (lead + month.lengthOfMonth() + 6) / 7
            val parts = if (seven) listOf(0 until 7) else listOf(0 until 4, 4 until 7)
            for (week in 0 until weeks) {
                for (part in parts) {
                    Row {
                        for (col in part) {
                            val n = week * 7 + col - lead + 1
                            if (n !in 1..month.lengthOfMonth()) Box(Modifier.width(cell).height(48.dp))
                            else DayCell(month.atDay(n), today, start, end, allowed, blockedWhy, notes, cell, if (seven) 54.dp else 56.dp, number, weekday.takeUnless { seven }, todayInCell, onTap)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun DayCell(
    day: LocalDate, today: LocalDate, start: LocalDate?, end: LocalDate?, allowed: (LocalDate) -> Boolean, blockedWhy: String?, notes: List<DayNote>, cell: Dp, tall: Dp,
    number: TextStyle, weekday: TextStyle?, todayInCell: Boolean, onTap: (LocalDate) -> Unit,
) {
    val ok = allowed(day)
    val last = end ?: start
    val chosen = day == start || day == last
    val inside = start != null && last != null && day.isAfter(start) && day.isBefore(last)
    val shape = when {
        day == start && day == last -> RoundedCornerShape(24.dp)
        day == start -> RoundedCornerShape(topStart = 24.dp, bottomStart = 24.dp, topEnd = 4.dp, bottomEnd = 4.dp)
        day == last -> RoundedCornerShape(topStart = 4.dp, bottomStart = 4.dp, topEnd = 24.dp, bottomEnd = 24.dp)
        else -> RoundedCornerShape(Look.Control)
    }
    val accent = Look.Accent
    val lineWidth = Look.LineWidth
    // The range's rails and a blocked day's edge: the accent and the line; Outdoor's heavy lines in black.
    val rail = if (lineWidth > 1.dp) Look.Ink else accent
    val line = Look.Line
    val (ringWidth, ringColor) = todayRing()
    val note = notes.firstOrNull { !day.isBefore(it.from) && !day.isAfter(it.to) }
    val mark = note?.kind
    // Read aloud with the date: why the day cannot be picked, and its holiday or request.
    val aloud = listOfNotNull(if (ok) null else "Cannot be picked.", blockedWhy.takeUnless { ok }, note?.words).joinToString(" ")
    Box(
        Modifier.width(cell).heightIn(min = tall)
            .semantics(mergeDescendants = true) {
                contentDescription = DayWords.day(day, today)
                selected = chosen || inside
                if (aloud.isNotEmpty()) stateDescription = aloud
                if (ok) role = Role.Button
            }
            .then(if (ok) Modifier.clickable { onTap(day) } else Modifier)
            .padding(horizontal = if (chosen || inside) 0.dp else 2.dp, vertical = 3.dp)
            .then(
                when {
                    chosen -> Modifier.background(accent, shape)
                    inside -> Modifier.background(Look.Soft).drawBehind {
                        val w = lineWidth.toPx()
                        drawLine(rail, Offset(0f, w / 2), Offset(size.width, w / 2), w)
                        drawLine(rail, Offset(0f, size.height - w / 2), Offset(size.width, size.height - w / 2), w)
                    }
                    !ok -> Modifier.background(Look.Track, shape).drawBehind {
                        val w = lineWidth.toPx()
                        // Dashed in the day looks; Outdoor's 2 dp edge stays solid, as the spec has it.
                        val dash = if (lineWidth > 1.dp) null else PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))
                        drawRoundRect(line, Offset(w / 2, w / 2), Size(size.width - w, size.height - w), CornerRadius(Look.Control.toPx()), Stroke(w, pathEffect = dash))
                    }
                    else -> Modifier
                },
            )
            .then(if (day == today && !chosen) Modifier.border(ringWidth, ringColor, shape) else Modifier),
        contentAlignment = Alignment.Center,
    ) {
        val ink = when {
            chosen -> MaterialTheme.colorScheme.onPrimary
            !ok -> Look.Muted
            day == today -> ringColor
            else -> Look.Ink
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            if (weekday != null) Text(WEEKDAY.format(day), style = weekday, color = if (chosen) ink else Look.Muted, maxLines = 1, softWrap = false)
            Text(
                "${day.dayOfMonth}", style = number, maxLines = 1, softWrap = false, color = ink,
                fontWeight = if (day == today || chosen) FontWeight.Bold else null, textDecoration = if (ok) null else TextDecoration.LineThrough,
            )
            Box(Modifier.heightIn(min = 14.dp), contentAlignment = Alignment.Center) {
                when {
                    !ok -> Icon(painterResource(R.drawable.ic_lock), contentDescription = null, tint = Look.Muted, modifier = Modifier.size(12.dp))
                    mark != null && chosen -> Icon(painterResource(mark.icon), contentDescription = null, tint = ink, modifier = Modifier.size(12.dp))
                    mark != null -> Mark(mark, 14.dp)
                    day == today && todayInCell -> Text(DayWords.TODAY, style = MaterialTheme.typography.labelSmall.copy(lineHeight = TextUnit.Unspecified), color = ink, maxLines = 1, softWrap = false)
                }
            }
        }
    }
}
