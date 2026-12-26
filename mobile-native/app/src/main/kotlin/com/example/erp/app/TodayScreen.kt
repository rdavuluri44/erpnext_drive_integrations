package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.Icon
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.draw.clip
import androidx.compose.ui.window.DialogProperties
import androidx.compose.foundation.clickable
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import androidx.compose.material3.Surface
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import com.example.erp.core.Recovery
import com.example.erp.core.Source
import com.example.erp.core.TaskBook
import com.example.erp.core.TaskRow
import com.example.erp.core.WaitingItem
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.example.erp.core.OwnFacts
import com.example.erp.core.TeamFacts
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Card
import com.example.erp.core.CardKind
import com.example.erp.core.Format
import com.example.erp.core.FaceWork
import com.example.erp.core.Lead
import com.example.erp.core.Today
import com.example.erp.core.TodayFacts
import com.example.erp.core.Tone
import java.time.LocalDateTime

private fun kind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

private fun icon(kind: CardKind) = when (kind) {
    CardKind.MY_ATTENDANCE -> R.drawable.ic_fingerprint
    // A rejection is not "back": the person icon of the team's entries (walk F14).
    CardKind.MY_TEAM, CardKind.FACES_MISSING, CardKind.RETURNED -> R.drawable.ic_person
    CardKind.WAITING_TO_SEND -> R.drawable.ic_offline
    CardKind.TO_VERIFY, CardKind.TO_APPROVE -> R.drawable.ic_inbox
    CardKind.MY_SITES, CardKind.MY_REQUESTS -> R.drawable.ic_today
    CardKind.CHAT -> R.drawable.ic_chat
    CardKind.MAIL -> R.drawable.ic_mail
}

/**
 * Cockpit, the home screen (design stage 2). What is shown is decided by core `Today` from what the server says
 * exists for this person. From the top: the first row as the owner's picture of 5 December 2026 has it (the site and
 * the date in a small line over the title "Cockpit"; at the right the round account button and the round button for
 * signing in on a computer); "Online" or "Offline" and the status line; the green card
 * (core `Today.vault`), only when something needs the person (what waits for their decision, what they verify: the
 * rows the bar's Inbox number counts, counts only, with one pill to Inbox) or when the Inbox count is not known; the
 * attendance cards (the person's own day, the team's with its bar); "Tasks Today" (counts by
 * kind, never a task's words: the owner, 5 December 2026); then the other cards. A card is one tap to one place; a
 * card whose screen is not built yet is shown but is not a button. Phone: one column. Tablet: two (the vault and
 * attendance at the left, tasks and the rest at the right). Sections are 20 dp apart, the cards of one section 12.
 * The titles and headlines here are the design's own sizes ([CockpitType]). The delta of 5 Dec (the designer's review
 * of the Samsung screenshots): cards with 20 dp corners, 16 dp padding and no inner divider lines; the green card
 * compact; the date never broken; the figure rows with their own icons.
 *
 * @param who the person's site, in the small line with the date.
 * @param figures the person's figures from the server (`CockpitFigures`), under the cards on the same page.
 * @param figuresQuiet the figures were all read and there are none: only then may "nothing is waiting" be said.
 * @param person the signed-in person's name, for the letters on the account button; null: a person glyph.
 * @param onAccount what the account button opens (More). Null: it is drawn but is not a button.
 * @param onComputer what the QR button opens: the computer sign-in screen where the route is offered. Null: the button
 *   says [computerNote] (why the route cannot run here) and nothing else.
 */
@Composable
fun TodayScreen(
    who: String, facts: TodayFacts, now: LocalDateTime, onOpen: (Lead) -> Unit, onRefresh: () -> Unit, open: Set<Lead> = Lead.entries.toSet(),
    figures: (@Composable () -> Unit)? = null, figuresQuiet: Boolean = true,
    person: String? = null, onAccount: (() -> Unit)? = null, onComputer: (() -> Unit)? = null, computerNote: String = COMPUTER_LATER,
    /** b42: what failed is read again by itself (the server's Cockpit): "Try again" only once the tries slowed down. */
    auto: Boolean = false,
    /** P334: a card of the phone's own (the battery card), above the day's cards; null: none. */
    notice: (@Composable () -> Unit)? = null,
) = CockpitType {
    val retry = !auto || Recover.slow
    // Walk F5, R4: a card whose place is not shown here (roles, modules) is not shown at all.
    val all = Today.cards(facts, now).filter { it.lead == null || it.lead in open }
    // What needs the person (decisions, checks) is the green card's, said once; the team's rejected entries ask nothing
    // of the person (P159, b125) and are in My sent records: the person's own day and the team's are the cards under it.
    val hero = Today.vault(facts, now, open)
    val cards = all.filter { it.kind != CardKind.TO_VERIFY && it.kind != CardKind.TO_APPROVE && it.kind != CardKind.RETURNED }
    val (first, others) = cards.partition { it.kind == CardKind.MY_ATTENDANCE || it.kind == CardKind.MY_TEAM }
    val (own, crew) = first.partition { it.kind == CardKind.MY_ATTENDANCE }
    val tasksOpen = Lead.TASKS in open
    val taskRows = facts.tasks?.takeIf { tasksOpen }?.let(Today::taskRows)
    val tasksUnread = tasksOpen && Source.TASKS in facts.failed
    // Each of these is one section of the page.
    val top = @Composable {
        if (hero != null) {
            VaultCard(
                hero.label, hero.figure, hero.line, chip = hero.urgent.takeIf { it > 0 }?.let { "$it urgent" },
                // The main pill leads to the most pressing kind's place; nothing known (the list could not be read): it reads again.
                action = hero.action?.let { it.label to { onOpen(it.lead) } } ?: ("Try again" to onRefresh).takeIf { retry },
                actionIcon = hero.action?.let { when (it.lead) { Lead.INBOX -> R.drawable.ic_inbox; Lead.FACE_CHECKS -> R.drawable.ic_person; else -> R.drawable.ic_tasks } },
                chips = hero.chips.map { it.label to { onOpen(it.lead) } },
            )
        }
        for (card in own) TodayCard(card, onOpen, open, facts)
    }
    val below = @Composable {
        for (card in crew) TodayCard(card, onOpen, open, facts)
        if (taskRows != null || tasksUnread) TasksCard(taskRows, count = facts.tasks?.takeIf { taskRows != null }?.count, online = facts.online) { onOpen(Lead.TASKS) }
        if (others.isNotEmpty()) Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { for (card in others) TodayCard(card, onOpen, open, facts) }
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(cockpitMargin(maxWidth)), verticalArrangement = Arrangement.spacedBy(Look.Section)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                CockpitHeader(who, now, person, onAccount, onComputer, computerNote)
                // Directly under the first row, on one line where they fit: whether the phone reaches the server (a pill of
                // 36 dp or more), and the status at 15 sp.
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                    val tall = Modifier.heightIn(min = 36.dp)
                    if (facts.online) Pill(StatusKind.OK, "Online", tall) else Pill(StatusKind.NONE, "Offline", tall)
                    val (tone, line) = Today.status(facts, now)
                    Status(kind(tone), line, style = MaterialTheme.typography.bodyMedium, weight = FontWeight.Medium)
                }
                notice?.invoke()
                for (warning in Today.warnings(facts)) Notice(StatusKind.WARN, warning)
                // An Inbox list that is not known is said once, by the vault card, which has "Try again" itself.
                Today.failedLine(facts, said = if (hero != null && !hero.open) setOf(Source.APPROVALS) else emptySet())?.let {
                    if (retry) ActionMessage(StatusKind.BAD, it, "Try again", onRefresh) else Notice(StatusKind.BAD, "$it ${Recovery.BY_ITSELF}")
                }

                // "Nothing is waiting" also counts the vault's cards and the tasks: never over something that waits.
                if (hero == null && all.isEmpty() && taskRows.isNullOrEmpty() && figuresQuiet) Today.emptyLine(facts)?.let { Notice(StatusKind.OK, it) }
            }
            // The cards of the page are 12 apart (the design's gap). A tablet (the design's split): the green card and the
            // person's own day at the left (40%, the owner's locked split), the crew, the tasks and the figures at the right (60%).
            if (wide) {
                Row(horizontalArrangement = Arrangement.spacedBy(Look.Gap)) {
                    Column(Modifier.weight(0.4f), verticalArrangement = Arrangement.spacedBy(12.dp)) { top() }
                    Column(Modifier.weight(0.6f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        below()
                        figures?.invoke()
                    }
                }
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    top()
                    below()
                }
                if (figures != null) Column(Modifier.widthIn(max = 640.dp)) { figures() }
            }
        }
    }
}

/** The design's outer margin of Cockpit: 16 on a phone, 24 from a tablet's width (600 dp) on. */
private fun cockpitMargin(width: Dp): Dp = if (width >= 600.dp) 24.dp else 16.dp

/** What the QR button says where this build has no computer sign-in route (no sign-in host; the owner, 5 Dec; cleanup 2.74). */
const val COMPUTER_LATER = "Sign in on a computer comes in a later build."

/** The notice's heading, over its sentence. */
const val COMPUTER_TITLE = "Computer sign-in"

/** The date of Cockpit's first line with no breaking spaces or hyphens, so "05-Dec-26" is never split (the delta of 5 Dec, G-4; P363). */
fun unbrokenDate(day: java.time.LocalDate): String = Format.date(day).replace(' ', '\u00A0').replace('-', '\u2011')

/**
 * Cockpit's first row, as the owner's picture has it: at the left a small muted line (the site and the date, both
 * always whole: [SiteAndDate]; where they do not fit there, at the page's full width, see below) over the bold title "Cockpit" (24 sp); at the right,
 * centred on the two lines, the round buttons, 8 dp apart: signing in on a computer (a 48 dp card-coloured circle with
 * a line, the code glyph; it opens the computer sign-in screen ([onComputer]) where the route is offered, and
 * elsewhere shows only the notice [ComputerNotice] with why not ([note]: a tablet, no Bluetooth advertising, or
 * [COMPUTER_LATER]): the owner wants it seen, 5 Dec; cleanup row 2.74) and the account (a 48 dp tap slot holding a 44 dp dark green
 * circle with the person's letters in white, or a person glyph when no name is held; it opens More, where signing out
 * and This phone are). With large text the title shrinks to stay on its line; the buttons stay 48 dp, and the letters
 * keep their size, as a glyph does (the name is read out in full).
 *
 * @param who the site(s), or null for the page while it is read (the date alone).
 */
@Composable
private fun CockpitHeader(
    who: String?, now: LocalDateTime, person: String?, onAccount: (() -> Unit)?, onComputer: (() -> Unit)? = null, note: String = COMPUTER_LATER,
) {
    var computer by remember { mutableStateOf(false) }
    if (computer) ComputerNotice(note) { computer = false }
    val date = unbrokenDate(now.toLocalDate())
    val style = MaterialTheme.typography.labelMedium
    val measurer = rememberTextMeasurer()
    BoxWithConstraints {
        // The line stands over the title only where the site and the date fit whole beside the buttons (two of 48 dp, two
        // gaps of 8 and 4 of padding), up to 1.3 times the font size. Else it takes the page's width: over the row, or,
        // with more than two lines of sites, under it, so the buttons stay at the top however many sites there are.
        val room = constraints.maxWidth - with(LocalDensity.current) { (Look.Tap * 2 + 20.dp).roundToPx() }
        val beside = LocalDensity.current.fontScale <= 1.3f &&
            (who == null || listOf(who, SITE_DOT, date).sumOf { measurer.measure(it, style, softWrap = false).size.width } <= room)
        val over = !beside && (who == null || measurer.measure(who, style, constraints = Constraints(maxWidth = constraints.maxWidth)).lineCount <= 2)
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (over) SiteAndDate(who, date)
            Row(Modifier.fillMaxWidth().padding(top = if (over) 0.dp else 8.dp).heightIn(min = 64.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f).padding(end = 4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    if (beside) SiteAndDate(who, date)
                    val title = MaterialTheme.typography.headlineMedium
                    Text(
                        "Cockpit", Modifier.semantics { heading() }, style = title, color = Look.Ink, maxLines = 1, softWrap = false,
                        autoSize = TextAutoSize.StepBased(minFontSize = 15.sp, maxFontSize = title.fontSize, stepSize = 1.sp),
                    )
                }
                val round = Modifier.size(Look.Tap)
                val edge = BorderStroke(Look.LineWidth, Look.Line)
                Surface({ if (onComputer != null) onComputer() else computer = true }, round.semantics { contentDescription = COMPUTER_TITLE }, shape = CircleShape, color = Look.Surface, contentColor = Look.Ink, border = edge, shadowElevation = Look.Shadow) {
                    Box(contentAlignment = Alignment.Center) { Icon(painterResource(R.drawable.ic_qr), contentDescription = null, modifier = Modifier.size(22.dp)) }
                }
                val letters = Today.initials(person)
                val account = round.semantics { contentDescription = if (letters != null && person != null) "Your account, ${person.trim()}" else "Your account" }
                val face = @Composable {
                    Box(Modifier.size(44.dp), contentAlignment = Alignment.Center) {
                        if (letters == null) Icon(painterResource(R.drawable.ic_person), contentDescription = null)
                        else Text(letters, Modifier.clearAndSetSemantics { }, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold, fontSize = with(LocalDensity.current) { 17.dp.toSp() }, maxLines = 1, softWrap = false)
                    }
                }
                // The 48 dp slot is the tap target; the circle inside it is 44.
                val circle = @Composable { Surface(shape = CircleShape, color = Look.VaultTop, contentColor = Look.OnVault, border = edge, content = face) }
                if (onAccount != null) Box(account.clip(CircleShape).clickable(onClick = onAccount, role = androidx.compose.ui.semantics.Role.Button), contentAlignment = Alignment.Center) { circle() }
                else Box(account, contentAlignment = Alignment.Center) { circle() }
            }
            if (!beside && !over) SiteAndDate(who, date)
        }
    }
}

/** Between the site and the date. */
private const val SITE_DOT = " · "

/**
 * Cockpit's first line: the site, " · " and the date on one line, read out as one. Neither is ever cut: where the two do
 * not fit side by side, the site takes the lines it needs and the date goes on its own line under it.
 */
@Composable
private fun SiteAndDate(who: String?, date: String) {
    val small = MaterialTheme.typography.labelMedium
    Layout(
        content = {
            Text(who.orEmpty(), style = small, color = Look.Muted)
            Text(SITE_DOT, style = small, color = Look.Muted, maxLines = 1, softWrap = false)
            Text(date, style = small, color = Look.Muted, maxLines = 1, softWrap = false)
        },
        modifier = Modifier.semantics(mergeDescendants = true) { },
    ) { measurables, constraints ->
        val loose = constraints.copy(minWidth = 0, minHeight = 0)
        val day = measurables[2].measure(loose)
        val dot = measurables[1].measure(loose)
        val inRow = measurables[0].maxIntrinsicWidth(constraints.maxHeight) <= constraints.maxWidth - day.width - dot.width
        val site = measurables[0].measure(loose)
        when {
            who == null -> layout(day.width, day.height) { day.place(0, 0) }
            inRow -> layout(site.width + dot.width + day.width, maxOf(site.height, day.height)) {
                site.place(0, 0)
                dot.place(site.width, 0)
                day.place(site.width + dot.width, 0)
            }
            else -> layout(maxOf(site.width, day.width), site.height + day.height) {
                site.place(0, 0)
                day.place(0, site.height)
            }
        }
    }
}

/**
 * The QR button's notice (the delta of 5 Dec, A13): a 28 dp rounded card (340 dp wide at most on a phone, 400 on a
 * tablet) with the look's line, over a 64% scrim, a 44 dp tile with the
 * code glyph beside the heading [COMPUTER_TITLE], the sentence [note] (why the route cannot run here; [COMPUTER_LATER], the owner's words, where the build has none), and one 48 dp
 * "Close" capsule, at the right, or as wide as the card from 1.5 times the phone's font size.
 */
@Composable
private fun ComputerNotice(note: String, onClose: () -> Unit) {
    // The app's own window says whether this is a tablet (600 dp or more), before the notice opens its own.
    val tablet = with(LocalDensity.current) { androidx.compose.ui.platform.LocalWindowInfo.current.containerSize.width.toDp() } >= 600.dp
    AppDialog(onClose, DialogProperties(usePlatformDefaultWidth = false)) {
        val wide = LocalDensity.current.fontScale >= 1.5f
        // The design's scrim: 64% black behind the card (LookTest holds the card against it).
        val window = (androidx.compose.ui.platform.LocalView.current.parent as? androidx.compose.ui.window.DialogWindowProvider)?.window
        androidx.compose.runtime.SideEffect { window?.setDimAmount(0.64f) }
        Surface(Modifier.padding(16.dp).widthIn(max = if (tablet) 400.dp else 340.dp), shape = RoundedCornerShape(Look.Sheet), color = Look.Surface, contentColor = Look.Ink, border = BorderStroke(Look.LineWidth, Look.Line)) {
            // It scrolls, so Close is reached at a large font size on a phone on its side.
            Column(Modifier.verticalScroll(rememberScrollState()).padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconTile(R.drawable.ic_qr, tint = Look.OnVault, ground = Look.VaultTop, glyph = 24.dp)
                    Text(COMPUTER_TITLE, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
                }
                Text(note, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                Box(Modifier.fillMaxWidth().padding(top = 4.dp), contentAlignment = Alignment.CenterEnd) {
                    CapsuleButton("Close", onClose, if (wide) Modifier.fillMaxWidth() else Modifier.widthIn(min = 104.dp))
                }
            }
        }
    }
}

@Composable
private fun TodayCard(card: Card, onOpen: (Lead) -> Unit, open: Set<Lead>, facts: TodayFacts) {
    // A card is a button only when its place is shown: a module that is off (B43) leads nowhere.
    val lead = card.lead?.takeIf { it in open }
    val onClick = if (lead != null) ({ onOpen(lead) }) else null
    val pill = kind(card.tone) to card.word
    val team = facts.team
    when {
        // The figure says how many; the line beside it says what it counts and where the sheet is, never the figure again.
        card.kind == CardKind.MY_TEAM && team != null ->
            ProgressCard("Crew Attendance", Today.crewLine(team), figure = "${team.marked} / ${team.total}", progress = team.marked.toFloat() / team.total, pill = pill, action = "Mark team", onClick = onClick)
        card.kind == CardKind.MY_ATTENDANCE -> ProgressCard("Your attendance today", card.line, pill = pill, action = "My attendance", onClick = onClick)
        else -> RowCard(icon(card.kind), card.title, card.line, pill = pill, onClick = onClick)
    }
}

/**
 * The tasks card, with its own title "Tasks Today" and, at the title's right, the bar's number ([count]): one row per
 * kind of task that needs the person today (the kind, how many, a pill), and the capsule to Tasks. Counts only, and no
 * mark that looks like a box to tick: the whole card is one tap to Tasks, and a task is finished on its own page.
 * [rows] null: the tasks could not be read, which is said and never shown as none; without a connection ([online]
 * false) with the plain mark, as the figures say it, not as a failure.
 */
@Composable
private fun TasksCard(rows: List<TaskRow>?, count: Int?, online: Boolean, onOpen: () -> Unit) {
    val pillBelow = LocalDensity.current.fontScale > 1.3f
    Surface(onOpen, Modifier.fillMaxWidth().heightIn(min = Look.Touch), shape = RoundedCornerShape(Look.Corner), border = BorderStroke(Look.LineWidth, Look.Line), color = Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow) {
        Column(Modifier.padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("Tasks Today", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium)
                if (count != null) Text("$count", Modifier.semantics { contentDescription = "Tasks that need you today: $count" }, style = MaterialTheme.typography.titleMedium)
            }
            when {
                rows == null -> Status(if (online) StatusKind.BAD else StatusKind.NONE, "Your tasks could not be read just now.", report = true)
                rows.isEmpty() -> Status(StatusKind.OK, "No task needs you today.")
                else -> for (row in rows) {
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text(row.title, style = MaterialTheme.typography.titleMedium)
                            Text(row.line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                            if (pillBelow) Pill(kind(row.tone), row.word)
                        }
                        if (!pillBelow) Pill(kind(row.tone), row.word)
                    }
                }
            }
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) { Capsule("Open all tasks") }
        }
    }
}

/**
 * Cockpit while someone is signed in (walk R3): the attendance cards from the same server reads as My attendance and
 * My team (core `Today.fromServer`), so its numbers are those of the screens behind them; those two are read each
 * time it is shown. Inbox and Tasks are never read here: the frame reads them once for the bar and hands the same
 * readings down, so the vault card's count is the bar's Inbox number and "Tasks Today" the bar's Tasks number.
 *
 * @param inbox the frame's reading of the server's Inbox list. Null: this person has no Inbox, so the green card has
 *   nothing of it (only what came back, when there is any).
 * @param tasks the frame's reading of the person's own tasks and what the bar's Tasks number counts (B51). Null: this
 *   person has no Tasks, so no tasks card.
 * @param onReload "Try again": the frame reads Inbox and Tasks again, as this screen reads the attendance again.
 * @param person the signed-in person's name, [onAccount] what the account button opens and [onComputer] with
 *   [computerNote] what the QR button does (see [TodayScreen]).
 * @param clock the phone's clock, asked again every minute.
 */
@Composable
fun ServerCockpitScreen(
    server: ServerAttendance, onOpen: (Lead) -> Unit, open: Set<Lead>, figures: ServerCockpit? = null,
    inbox: Reading<List<WaitingItem>>? = null, tasks: Pair<Reading<TaskBook>, List<String>>? = null, onReload: () -> Unit = {},
    /** b128: the frame's reading of Faces to check (counts only); null: this person has no Faces to check. */
    faces: Reading<FaceWork>? = null,
    person: String? = null, onAccount: (() -> Unit)? = null, onComputer: (() -> Unit)? = null, computerNote: String = COMPUTER_LATER,
    clock: () -> LocalDateTime = LocalDateTime::now,
    /** R20: a figure's own list in the app; R22: [admin] sees why a card is not shown. */
    onList: (com.example.erp.core.NumberCard) -> Unit = {}, admin: Boolean = false, notice: (@Composable () -> Unit)? = null,
) {
    // "Nothing is waiting" waits for the figures too: said only once they were read and there are none (b14).
    var quiet by remember { mutableStateOf(figures == null) }
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Pair<OwnFacts, TeamFacts>?>(null) }
    // b34: the attendance cards from the copies kept on the phone (no connection): their time; the page says Offline.
    var asOf by remember { mutableStateOf<Long?>(null) }
    var figuresAsOf by remember { mutableStateOf<Long?>(null) }
    // b58 (core `Lanes` L2): this reading was asked by the person's "Try again".
    var tapped by remember { mutableStateOf(false) }
    var late by remember { mutableStateOf(false) }
    LaunchedEffect(version) {
        val byTap = tapped.also { tapped = false }
        // b58: Cockpit's readings are background reads (lane 3, core `Lanes`); after "Try again", the person's (lane 2).
        val kept = OfflineReads.background(lane3 = !byTap) { OfflineReads.read({ (own, team): Pair<OwnFacts, TeamFacts> -> own.online && team.online }) {
            coroutineScope {
                // b57: the start answer once for both halves (it was read twice at the same moment), then both at once.
                val boot = server.read(ServerAttendance.BOOTSTRAP)
                val own = async { server.own(boot) }
                val team = async { server.team(boot) }
                own.await() to team.await()
            }
        } }
        asOf = kept.asOf
        late = kept.late
        read = kept.value.let { (own, team) -> if (kept.asOf != null) own.copy(online = false) to team.copy(online = false) else own to team }
    }
    // The clock moves on while the page is open: the date turns at midnight, and what is due today becomes urgent, without a new reading.
    var tick by remember { mutableIntStateOf(0) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(60_000)
            tick++
        }
    }
    val shown = read
    val now = remember(tick, shown, inbox, tasks) { clock() }
    // Until the frame's readings have answered too: never a card that says "could not be read" for a reading still on its way.
    if (shown == null || inbox?.done == false || tasks?.first?.done == false || faces?.done == false) {
        CockpitType {
            BoxWithConstraints(Modifier.fillMaxSize()) {
                Column(Modifier.fillMaxSize().padding(cockpitMargin(maxWidth)), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    CockpitHeader(null, now, person, onAccount, onComputer, computerNote)
                    Status(StatusKind.WAIT, "Reading your day.")
                }
            }
        }
        return
    }
    val (own, team) = shown


    // The sites in view by their names (never "Site A" from a stand-in): check-in sites, then the sites marked for.
    val who = (own.sites.orEmpty().map { it.label } + team.sites.orEmpty().filter { it.supervisor || it.verifier }.map { it.label }).distinct().joinToString(", ").ifEmpty { "No site yet" }
    val book = tasks?.first?.value
    val facts = Today.fromServer(own, team)
        .let { if (inbox != null) Today.withInbox(it, inbox.value, now, facesApart = faces?.value != null) else it }
        .let { if (faces != null) Today.withFaces(it, faces.value) else it }
        // Counted on the server's day of that reading, as the bar's number is.
        .let { if (tasks != null) Today.withTasks(it, book?.lists, book?.today?.atStartOfDay() ?: now, tasks.second) else it }
    // b42: whatever Cockpit names as not read (attendance, its later reads too, approvals, tasks), or read without a
    // connection, is read again by itself (the frame's Inbox and tasks with it).
    AutoRecover(!facts.online || facts.failed.isNotEmpty()) { read = null; quiet = figures == null; version++; onReload() }
    // b58 (L2, L5): the person's tap: read at once, nothing just read handed out again.
    val again = { APP_LANES.tap(); tapped = true; read = null; quiet = figures == null; version++; onReload() }
    KeptCopy(listOfNotNull(asOf, figuresAsOf).minOrNull(), again, fill = true, late = late) {
        TodayScreen(
            who, facts, now, onOpen, onRefresh = again, open = open, auto = true,
            figures = figures?.let { cockpit -> { CockpitFigures(cockpit, onQuiet = { quiet = it }, open = open, onLead = onOpen, onAsOf = { figuresAsOf = it }, onList = onList, admin = admin) } }, figuresQuiet = quiet,
            person = person, onAccount = onAccount, onComputer = onComputer, computerNote = computerNote, notice = notice,
        )
    }
}
