package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.example.erp.core.Installed
import com.example.erp.core.InstalledDepartment
import com.example.erp.core.InstalledLists
import com.example.erp.core.InstalledPerson
import com.example.erp.core.InstalledRole
import com.example.erp.core.InstalledRow
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.UUID

/**
 * Who is HR Head, administrator or head of a department against the server (rules in core Installed): [reader] for the list and
 * whom to choose from, read live and never kept; [writes] for the three signed steps (the admin lists' one path with its
 * trace and request ID). Blocks: off the main thread.
 */
class ServerInstalled(private val reader: Transport, internal val writes: ServerAdminLists) {
    /** The server itself said that it has no such call: no row and no page, until the app starts again. */
    var notThere by mutableStateOf(false)
        private set

    /** Both readings or none: a name is told apart by the second one. */
    fun lists(): Listed<InstalledLists> {
        val (list, none) = ask(Installed.LIST)
        if (list == null) return none!!
        val (choices, no) = ask(Installed.CHOICES)
        if (choices == null) return no!!
        fun rows(fields: Map<String, String?>, key: String) = ServerAttendance.nested(fields[key])
        return Installed.read(list, rows(list, "items"), rows(list, "ended"), rows(choices, "people"), rows(choices, "departments"), rows(list, "merged_lines"))?.let { Listed(it, null) }
            ?: Listed(null, Why.UNREADABLE.sentence, why = Why.UNREADABLE)
    }

    private fun ask(method: String): Pair<Map<String, String?>?, Listed<InstalledLists>?> {
        val reply = reader.call(method, emptyMap(), UUID.randomUUID().toString())
        val none = noList<InstalledLists>(reply, Installed::listRefusal) ?: return (reply as Reply.Answer).fields to null
        if (none.why == Why.NOT_THERE) notThere = true
        return null to none
    }
}

/**
 * "Heads and administrators" (owner and MD, 27 December 2026): who is HR Head, administrator or head of a department; a person
 * chosen or taken off, and the new owner's list confirmed, each with the fingerprint. Its row under More is the only way here:
 * no alert, no link and no other app. Online only: nothing is kept on the phone, and nothing is decided from an older list.
 * No screenshot, and no picture with an error report.
 */
@Composable
internal fun InstalledScreen(server: ServerInstalled, sign: Sign, onLeave: () -> Unit) {
    KeepOffScreenshots()
    NoErrorPicture() // for every page below: they are drawn from here
    var version by remember { mutableIntStateOf(0) }
    // Each refusal drops the list read before: it is not shown again, neither by Back nor without signal.
    var refusals by remember { mutableIntStateOf(0) }
    val read = rememberListed(version, refusals) { server.lists() }
    // The list with which "Choose a person" was begun.
    var choosing by remember { mutableStateOf<InstalledLists?>(null) }
    var taking by remember { mutableStateOf<Pair<InstalledLists, InstalledRow>?>(null) }
    // "Later" was tapped: only until this page is opened again; nothing is sent or kept.
    var later by remember { mutableStateOf(false) }
    // Why the last step was not taken, over the list read again.
    var refused by remember { mutableStateOf<String?>(null) }
    val notThere = server.notThere
    val leave by rememberUpdatedState(onLeave)
    LaunchedEffect(notThere) { if (notThere) leave() }
    val back: () -> Unit = { choosing = null; taking = null }
    val fresh: () -> Unit = { back(); refused = null; version++ }
    val steps = SignedSteps(
        server.writes, sign, server::lists, Installed.READING, Installed.NO_ANSWER_YET, Installed::stays,
        onBack = back, onFresh = fresh, onRefused = { refused = it; back(); refusals++ }, onNotThere = onLeave,
    )
    val begun = choosing
    if (begun != null) {
        ChoosePages(steps, begun)
        return
    }
    val off = taking
    if (off != null) {
        TakePage(steps, off.first, off.second)
        return
    }
    val lists = read?.value
    val choose: (InstalledLists) -> Unit = { refused = null; choosing = it }
    val take: (InstalledLists, InstalledRow) -> Unit = { from, row -> refused = null; taking = from to row }
    if (lists != null && read.problem == null && !notThere && lists.confirmable) {
        ConfirmPage(steps, lists, refused, later, onLeave, choose, take) { later = true }
        return
    }
    AdminPage(onLeave, Installed.TITLE) {
        refused?.takeIf { it != read?.problem }?.let { Notice(StatusKind.BAD, it) }
        if (later && lists?.toConfirm == true) Notice(StatusKind.INFO, Installed.LIST_WAITS)
        if (read == null || notThere) Status(StatusKind.WAIT, Installed.READING)
        else {
            read.problem?.let { MissingRead(read.why ?: if (read.offline) Why.NO_CONNECTION else Why.UNREADABLE, { version++ }, text = it) }
            // An older list, shown while there is no signal, is to look at only.
            if (lists != null) Everybody(lists, fresh = read.problem == null, choose, take)
        }
    }
}

/** The new owner's list, once: the question, or which departments were merged, under everybody it is about; what is confirmed is this list and no newer one. */
@Composable
private fun ConfirmPage(
    steps: SignedSteps<InstalledLists>, lists: InstalledLists, refused: String?, later: Boolean, onLeave: () -> Unit,
    onChoose: (InstalledLists) -> Unit, onTake: (InstalledLists, InstalledRow) -> Unit, onLater: () -> Unit,
) {
    val args = Installed.confirmArgs(lists)
    SecondLookStep(
        steps, Installed.TITLE, Installed.key(Installed.CONFIRM, args), moved = { Installed.confirmMoved(lists, it) }, result = Installed::confirmed,
        refusal = Installed::confirmRefusal, onBack = onLeave, doneLabel = Installed.BACK,
    ) { key, submit ->
        refused?.let { Notice(StatusKind.BAD, it) }
        if (later) Notice(StatusKind.INFO, Installed.LIST_WAITS)
        Everybody(lists, fresh = true, onChoose, onTake)
        for (line in lists.merged.ifEmpty { listOfNotNull(Installed.KNOW_THEM.takeIf { !later }) }) Text(line, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        MainButton(Installed.CONFIRM_LIST, { submit(AdminChange(key, Installed.CONFIRM, Installed.CONFIRM_LIST, args, Installed.CONFIRM_LIST), null) }, icon = R.drawable.ic_fingerprint)
        if (!later) OutlineButton(Installed.LATER, onLater)
    }
}

/** Everybody on the list, by role; without a [fresh] list nothing here can be tapped. */
@Composable
private fun Everybody(lists: InstalledLists, fresh: Boolean, onChoose: (InstalledLists) -> Unit, onTake: (InstalledLists, InstalledRow) -> Unit) {
    if (!fresh) Status(StatusKind.INFO, SignedDecision.NEEDS_SIGNAL)
    if (lists.beforeHandover) Notice(StatusKind.INFO, Installed.NOT_HANDED_OVER)
    if (lists.unread || lists.mergedUnread) Notice(StatusKind.WARN, Installed.UNREAD_ROW)
    if (lists.noHrHead) Notice(StatusKind.WARN, Installed.NO_HR_HEAD)
    if (lists.alikeRoles) Notice(StatusKind.WARN, Installed.ROLES_ALIKE)
    if (fresh) MainButton(Installed.CHOOSE_ONE, { onChoose(lists) })
    // The line comes whole from the server. Its `no_top_line` stays hidden until the words are agreed.
    lists.setupLine?.let { Notice(StatusKind.INFO, it) }
    for (end in lists.ended) Notice(StatusKind.INFO, Installed.endedLine(lists, end))
    for (role in InstalledRole.entries) {
        val rows = lists.rows.filter { it.role == role }
        if (rows.isNotEmpty()) SectionHeader(role.words)
        for (row in rows) Panel {
            About(lists, row)
            if (fresh) OutlineButton(Installed.TAKE_OFF, { onTake(lists, row) }, danger = true)
        }
    }
}

@Composable
private fun About(lists: InstalledLists, row: InstalledRow) {
    Text(Installed.rowTitle(lists, row), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    if (row.owner) Status(StatusKind.INFO, Installed.OWNER)
    Installed.rowText(lists, row).takeIf { it.isNotEmpty() }?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    if (row.unknown) Status(StatusKind.WARN, Installed.chosen(row)) else Text(Installed.chosen(row), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    for (mark in Installed.marks(row)) Status(StatusKind.WARN, mark)
}

/** "Choose a person", one page after the other; Back goes one step back, Cancel to the list, and nothing is sent before the last one. */
@Composable
private fun ChoosePages(steps: SignedSteps<InstalledLists>, lists: InstalledLists) {
    var person by remember { mutableStateOf<InstalledPerson?>(null) }
    // Another person starts without a role, another role without a department.
    var role by remember { mutableStateOf<InstalledRole?>(null) }
    var place by remember { mutableStateOf<InstalledDepartment?>(null) }
    val who = person
    val what = role
    val where = place
    when {
        who == null -> ChoosePerson(lists, steps.onBack) { role = null; place = null; person = it }
        what == null -> AdminPage({ person = null }, Installed.whatShouldBe(who)) {
            Text(Installed.personText(lists, who), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            for (each in listOf(InstalledRole.HEAD, InstalledRole.HR_HEAD, InstalledRole.ADMINISTRATOR)) ChoiceCard(R.drawable.ic_person, each.words, "") { place = null; role = each }
            OutlineButton(Installed.CANCEL, steps.onBack)
        }
        what == InstalledRole.HEAD && where == null -> ChooseDepartment(lists, who, onBack = { role = null }) { place = it }
        else -> {
            val record = where?.name
            val args = Installed.args(who.user, what, record)
            SecondLookStep(
                steps, Installed.CHOOSE_ONE, Installed.key(Installed.GIVE, args), moved = { Installed.giveMoved(lists, it, who, what, record) },
                result = { Installed.given(lists, who, what, record, steps.writes.user(), it) }, refusal = Installed::refusal, onBack = { if (where != null) place = null else role = null }, doneLabel = Installed.BACK,
            ) { key, submit ->
                Text(Installed.question(lists, who, what, record), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                Text(Installed.personText(lists, who), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                Installed.explained(what)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                Installed.untilHandover(lists, who, what)?.let { Status(StatusKind.INFO, it) }
                MainButton(Installed.CHOOSE, { submit(AdminChange(key, Installed.GIVE, Installed.CHOOSE, args, Installed.signs(lists, who, what, record)), null) }, icon = R.drawable.ic_fingerprint)
                OutlineButton(Installed.CANCEL, steps.onFresh)
            }
        }
    }
}

/** One thing to choose; with very large text its picture and arrow stand over the words, so that no name is broken inside. */
@Composable
private fun ChoiceCard(icon: Int, title: String, text: String, onClick: () -> Unit) {
    if (LocalDensity.current.fontScale <= 1.3f) {
        RowCard(icon, title, text, chevron = true, onClick = onClick)
        return
    }
    Surface(onClick, Modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), color = Look.Surface, contentColor = Look.Ink, border = BorderStroke(Look.LineWidth, Look.Line), shadowElevation = Look.Shadow) {
        Column(Modifier.padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                IconTile(icon)
                Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, modifier = Modifier.size(24.dp), tint = Look.Muted)
            }
            Text(title, style = MaterialTheme.typography.titleMedium)
            if (text.isNotEmpty()) Text(text, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
    }
}

/** ponytail: every row is drawn, as in People; a list that draws only what is in view once a site has many hundred accounts. */
@Composable
private fun ChoosePerson(lists: InstalledLists, onBack: () -> Unit, onChoose: (InstalledPerson) -> Unit) {
    var typed by remember { mutableStateOf("") }
    AdminPage(onBack, Installed.CHOOSE_ONE) {
        if (lists.choicesUnread) Notice(StatusKind.WARN, Installed.UNREAD_ROW)
        SearchField(typed, Installed.SEARCH_PERSON) { typed = it }
        val found = Installed.findPerson(lists, typed)
        if (found.isEmpty()) Notice(StatusKind.INFO, Installed.NO_PERSON)
        for (person in found) {
            ChoiceCard(R.drawable.ic_person, Installed.personTitle(person), Installed.personText(lists, person)) { onChoose(person) }
        }
    }
}

@Composable
private fun ChooseDepartment(lists: InstalledLists, person: InstalledPerson, onBack: () -> Unit, onChoose: (InstalledDepartment) -> Unit) {
    var typed by remember { mutableStateOf("") }
    AdminPage(onBack, Installed.whichDepartment(person)) {
        if (lists.choicesUnread) Notice(StatusKind.WARN, Installed.UNREAD_ROW)
        SearchField(typed, Installed.SEARCH_DEPARTMENT) { typed = it }
        val found = Installed.findDepartment(lists, typed)
        if (found.isEmpty()) Notice(StatusKind.INFO, Installed.NO_DEPARTMENT)
        for (each in found) ChoiceCard(R.drawable.ic_groups, Installed.department(lists, each.name), "") { onChoose(each) }
    }
}

@Composable
private fun TakePage(steps: SignedSteps<InstalledLists>, lists: InstalledLists, row: InstalledRow) {
    val args = Installed.args(row.user, row.role, row.department)
    SecondLookStep(
        steps, Installed.TITLE, Installed.key(Installed.TAKE, args), moved = { Installed.takeMoved(lists, it, row) },
        result = { Installed.taken(lists, row, it) }, refusal = Installed::refusal, onBack = steps.onBack, doneLabel = Installed.BACK, repeated = Installed::takenBefore,
    ) { key, submit ->
        Text(Installed.takeQuestion(lists, row), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        About(lists, row)
        MainButton(Installed.TAKE_OFF, { submit(AdminChange(key, Installed.TAKE, Installed.TAKE_OFF, args, Installed.takeSigns(lists, row)), null) }, icon = R.drawable.ic_fingerprint)
        OutlineButton(Installed.CANCEL, steps.onFresh)
    }
}
