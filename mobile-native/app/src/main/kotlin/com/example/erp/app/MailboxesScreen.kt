package com.example.erp.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.example.erp.core.ComputerChanges
import com.example.erp.core.HrRead
import com.example.erp.core.MailboxChoice
import com.example.erp.core.MailboxLists
import com.example.erp.core.MailboxReader
import com.example.erp.core.Mailboxes
import com.example.erp.core.OpenMailbox
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.TeamDecisions
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.launch

/**
 * Who opens which mailbox against the server (rules in core Mailboxes): [reader] for the list, read live and never kept;
 * [writes] for the four signed steps (the admin lists' one path with its trace and request ID); [zone]: the site's time
 * zone, null while not known; [now]: the server's time in milliseconds. Blocks: off the main thread.
 */
class ServerMailboxes(private val reader: Transport, internal val writes: ServerAdminLists, internal val zone: () -> ZoneId?, internal val now: () -> Long) {
    /** The server itself said that it has no such call: no row and no page, until the app starts again. */
    var notThere by mutableStateOf(false)
        private set

    fun list(): Listed<MailboxLists> {
        val reply = reader.call(Mailboxes.LIST, emptyMap(), UUID.randomUUID().toString())
        if (reply is Reply.Answer && TeamDecisions.noCall(reply)) {
            notThere = true
            return Listed(null, null, why = Why.NOT_THERE)
        }
        HrRead.why(reply)?.let { found ->
            val code = (reply as? Reply.Answer)?.fields?.get("code")
            val why = when {
                code == "signin_service_error" || found == Why.NOT_THERE -> Why.SERVER_FAILED // read again by itself; a gateway's 404 says nothing about the call
                Mailboxes.listRefusal(code) != null -> Why.NOT_ALLOWED
                else -> found
            }
            return Listed(null, Mailboxes.listRefusal(code) ?: why.sentence, offline = why == Why.NO_CONNECTION, why = why)
        }
        val fields = (reply as Reply.Answer).fields
        fun rows(key: String) = ServerAttendance.nested(fields[key])
        return Mailboxes.read(rows("open"), rows("mailboxes"), rows("readers"), fields["decides"], fields["hours"], fields["left_days"])?.let { Listed(Mailboxes.withoutOwn(it, writes.user()), null) }
            ?: Listed(null, Why.UNREADABLE.sentence, why = Why.UNREADABLE)
    }
}

/**
 * "Mailboxes" (owner and MD, 27 December 2026): who opens a mailbox that is not their own; opened, made longer and closed here,
 * each with the fingerprint. Its row under More is the only way here: no alert, no link and no other app. Online only:
 * nothing is kept on the phone, and nothing is decided from an older list. No screenshot, and no picture with an error report.
 */
@Composable
internal fun MailboxesScreen(server: ServerMailboxes, sign: Sign, onLeave: () -> Unit) {
    KeepOffScreenshots()
    NoErrorPicture() // for every page below: they are drawn from here
    var version by remember { mutableIntStateOf(0) }
    // Each refusal drops the list read before: it is not shown again, neither by Back nor without signal.
    var refusals by remember { mutableIntStateOf(0) }
    val read = rememberListed(version, refusals) { server.list() }
    // The list with which "Open a mailbox" was begun.
    var opening by remember { mutableStateOf<MailboxLists?>(null) }
    var extending by remember { mutableStateOf<OpenMailbox?>(null) }
    var closing by remember { mutableStateOf<OpenMailbox?>(null) }
    // Why the last step was not taken, over the list read again.
    var refused by remember { mutableStateOf<String?>(null) }
    val notThere = server.notThere
    val leave by rememberUpdatedState(onLeave)
    LaunchedEffect(notThere) { if (notThere) leave() }
    val back: () -> Unit = { opening = null; extending = null; closing = null }
    val fresh: () -> Unit = { back(); version++ }
    val steps = MailboxSteps(server, sign, onBack = back, onFresh = fresh, onRefused = { refused = it; back(); refusals++ }, onNotThere = onLeave)
    val list = opening
    if (list != null) {
        OpenPages(steps, list)
        return
    }
    val longer = extending
    if (longer != null) {
        ExtendPage(steps, longer)
        return
    }
    val ending = closing
    if (ending != null) {
        ClosePage(steps, ending)
        return
    }
    AdminPage(onLeave, Mailboxes.TITLE) {
        refused?.takeIf { it != read?.problem }?.let { Notice(StatusKind.BAD, it) }
        if (read == null || notThere) Status(StatusKind.WAIT, Mailboxes.READING)
        else {
            read.problem?.let { MissingRead(read.why ?: if (read.offline) Why.NO_CONNECTION else Why.UNREADABLE, { version++ }, text = it) }
            // An older list, shown while there is no signal, is to look at only.
            read.value?.let { lists ->
                OpenNow(
                    lists, server.zone(), fresh = read.problem == null,
                    onOpen = { refused = null; opening = lists }, onExtend = { refused = null; extending = it }, onClose = { refused = null; closing = it },
                )
            }
        }
    }
}

/** Where every step of the page leads: [onBack] to the list as read, [onFresh] to one read again, [onRefused] to that with the words over it. */
private class MailboxSteps(
    val server: ServerMailboxes, val sign: Sign, val onBack: () -> Unit, val onFresh: () -> Unit, val onRefused: (String) -> Unit, val onNotThere: () -> Unit,
)

/** Who opens what now; without a [fresh] list nothing here can be tapped. Closing is open to everybody who gets the list (API.md). */
@Composable
private fun OpenNow(list: MailboxLists, zone: ZoneId?, fresh: Boolean, onOpen: () -> Unit, onExtend: (OpenMailbox) -> Unit, onClose: (OpenMailbox) -> Unit) {
    if (fresh) MainButton(Mailboxes.OPEN_ONE, onOpen) else Status(StatusKind.INFO, SignedDecision.NEEDS_SIGNAL)
    if (list.unread) Notice(StatusKind.WARN, Mailboxes.UNREAD_ROW)
    else if (list.open.isEmpty()) Notice(StatusKind.INFO, Mailboxes.NOTHING_OPEN)
    for (row in list.open) {
        Panel {
            val words = Mailboxes.rowText(row, zone)
            if (Mailboxes.reminds(row)) Status(StatusKind.WARN, words) else Text(words, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            // The sentence of a person's mailbox has only the name.
            if (row.personal) Text(Mailboxes.address(row.address), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            row.user?.let { Text(Mailboxes.reader(it), style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
            if (fresh && row.mayExtend) OutlineButton(Mailboxes.EXTEND_IT, { onExtend(row) })
            if (fresh) OutlineButton(Mailboxes.CLOSE_IT, { onClose(row) })
        }
    }
}

/** "Open a mailbox", one page after the other; Back goes one step back, Cancel to the list, and nothing is sent before the last one. */
@Composable
private fun OpenPages(steps: MailboxSteps, list: MailboxLists) {
    var box by remember { mutableStateOf<MailboxChoice?>(null) }
    var reader by remember { mutableStateOf<MailboxReader?>(null) }
    var urgent by remember { mutableStateOf(false) }
    // In memory only, like everything a person types.
    var reason by remember { mutableStateOf("") }
    var follows by remember { mutableStateOf(false) }
    var written by remember { mutableStateOf(false) }
    // For whom the reason and the tick were given: another mailbox or another reader starts without them.
    var lastBox by remember { mutableStateOf<MailboxChoice?>(null) }
    // "Who takes over" was tapped for the mailbox chosen.
    var follow by remember { mutableStateOf(false) }
    var lastReader by remember { mutableStateOf<MailboxReader?>(null) }
    val empty: () -> Unit = { reason = ""; follows = false }
    val which = box
    val who = reader
    when {
        which == null -> ChooseMailbox(list, steps.onBack) { if (it != lastBox) empty(); lastBox = it; box = it }
        which.left && follow -> SuccessorPages(steps, list, which, onBack = { follow = false })
        who == null -> ChooseReader(list, which, onBack = { box = null }, onSuccessor = { follow = true }) { if (it != lastReader) empty(); lastReader = it; reader = it }
        which.whose != null && !which.left && !urgent -> AdminPage({ reader = null }, Mailboxes.OPEN_ONE) {
            Notice(StatusKind.WARN, Mailboxes.emergency(which, list.hours))
            MainButton(Mailboxes.IS_EMERGENCY, { urgent = true })
            OutlineButton(Mailboxes.CANCEL, steps.onBack)
        }
        which.whose != null && !written -> AdminPage({ if (urgent) urgent = false else reader = null }, Mailboxes.OPEN_ONE) {
            var problem by remember { mutableStateOf<String?>(null) }
            Text(Mailboxes.why(which, who), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            ReasonField(reason, { reason = Presence.limit(it); problem = null }, REASON)
            problem?.let { Status(StatusKind.WARN, it) }
            if (which.left) Tick(Mailboxes.takesOver(which, who), follows) { follows = it }
            closes(steps.server, which, list)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
            MainButton(Mailboxes.OPEN_IT, {
                problem = Presence.reasonProblem(reason)
                written = problem == null
            })
            OutlineButton(Mailboxes.CANCEL, steps.onBack)
        }
        else -> {
            val args = Mailboxes.openArgs(which, who, reason, follows)
            val question = Mailboxes.question(which, who)
            SignedStep(
                steps, Mailboxes.OPEN_ONE, Mailboxes.key(Mailboxes.OPEN, args), moved = { Mailboxes.openMoved(list, it, which, who) },
                result = { Mailboxes.opened(who, it, steps.server.zone()) }, running = false, onBack = { if (which.whose == null) reader = null else written = false },
            ) { key, submit ->
                Text(question, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                if (which.whose != null) Text(Mailboxes.mailbox(which.address), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                Text(Mailboxes.reader(who.user), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                if (which.whose != null) Text(Mailboxes.reason(reason), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                if (Mailboxes.follows(which, follows)) Text(Mailboxes.takesOver(which, who), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                closes(steps.server, which, list)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                MainButton(Mailboxes.OPEN_IT, {
                    submit(AdminChange(key, Mailboxes.OPEN, Mailboxes.OPEN_ONE, args, Mailboxes.openSigns(which, who, reason, follows)), null)
                }, icon = R.drawable.ic_fingerprint)
                OutlineButton(Mailboxes.CANCEL, steps.onFresh)
            }
        }
    }
}

private const val REASON = "Reason (5 to 1,000 characters)"

private fun closes(server: ServerMailboxes, box: MailboxChoice, list: MailboxLists): String? = Mailboxes.closes(box, list, server.now(), server.zone())

/** ponytail: every row is drawn, as in People; a list that draws only what is in view once a site has many hundred mailboxes. */
@Composable
private fun ChooseMailbox(list: MailboxLists, onBack: () -> Unit, onChoose: (MailboxChoice) -> Unit) {
    var typed by remember { mutableStateOf("") }
    AdminPage(onBack, Mailboxes.WHICH) {
        SearchField(typed, Mailboxes.SEARCH) { typed = it }
        val found = Mailboxes.findMailbox(list, typed)
        if (found.isEmpty()) Notice(StatusKind.INFO, Mailboxes.NO_MAILBOX)
        for (box in found) {
            val may = Mailboxes.offered(list, box)
            RowCard(R.drawable.ic_mail, Mailboxes.choiceTitle(box), Mailboxes.choiceText(list, box), chevron = may, onClick = if (may) ({ onChoose(box) }) else null)
        }
    }
}

@Composable
private fun ChooseReader(list: MailboxLists, box: MailboxChoice, onBack: () -> Unit, onSuccessor: () -> Unit, onChoose: (MailboxReader) -> Unit) {
    AdminPage(onBack, Mailboxes.WHO) {
        Text(Mailboxes.mailbox(box.address), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        // Nobody has to read the mailbox for that.
        if (box.left && (box.mayDecide || Mailboxes.successors(list, box).isNotEmpty())) OutlineButton(Mailboxes.whoTakesOver(box), onSuccessor)
        People(Mailboxes.readers(list, box), onChoose)
    }
}

@Composable
private fun People(people: List<MailboxReader>, onChoose: (MailboxReader) -> Unit) {
    var typed by remember { mutableStateOf("") }
    if (people.isEmpty()) return Notice(StatusKind.INFO, Mailboxes.NOBODY)
    SearchField(typed, Mailboxes.SEARCH) { typed = it }
    val found = Mailboxes.findReader(people, typed)
    if (found.isEmpty()) Notice(StatusKind.INFO, Mailboxes.NO_PERSON)
    for (person in found) RowCard(R.drawable.ic_person, Mailboxes.address(person.name), Mailboxes.address(person.user), chevron = true, onClick = { onChoose(person) })
}

/** "Who takes over from ...?": whom senders are told to write to, or nobody. It opens nothing. */
@Composable
private fun SuccessorPages(steps: MailboxSteps, list: MailboxLists, box: MailboxChoice, onBack: () -> Unit) {
    var picked by remember { mutableStateOf(false) }
    // Null with [picked]: nobody.
    var who by remember { mutableStateOf<MailboxReader?>(null) }
    val title = Mailboxes.whoTakesOver(box)
    if (!picked) {
        AdminPage(onBack, title) {
            Text(Mailboxes.mailbox(box.address), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            val people = Mailboxes.successors(list, box)
            if (people.isNotEmpty()) People(people) { who = it; picked = true }
            if (box.mayDecide) RowCard(R.drawable.ic_person, Mailboxes.NOBODY_TAKES_OVER, "", chevron = true, onClick = { who = null; picked = true })
        }
        return
    }
    val chosen = who
    val args = Mailboxes.successorArgs(box, chosen)
    SignedStep(
        steps, title, Mailboxes.key(Mailboxes.SUCCESSOR, args), moved = { Mailboxes.successorMoved(it, box, chosen) },
        result = { Mailboxes.successorSet(box, chosen, it) }, running = false, onBack = { picked = false },
    ) { key, submit ->
        Text(Mailboxes.successorLine(box, chosen), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(Mailboxes.mailbox(box.address), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        if (chosen != null) Text(Mailboxes.address(chosen.user), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        MainButton(Mailboxes.CONFIRM, { submit(AdminChange(key, Mailboxes.SUCCESSOR, Mailboxes.CONFIRM, args, Mailboxes.successorSigns(box, chosen)), null) }, icon = R.drawable.ic_fingerprint)
        OutlineButton(Mailboxes.CANCEL, steps.onFresh)
    }
}

@Composable
private fun Tick(label: String, on: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = Look.Touch).toggleable(on, role = Role.Checkbox, onValueChange = onChange),
        horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(on, onCheckedChange = null, colors = CheckboxDefaults.colors(checkedColor = Look.Accent, uncheckedColor = Look.Ink, checkmarkColor = MaterialTheme.colorScheme.onPrimary))
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    }
}

@Composable
private fun ExtendPage(steps: MailboxSteps, row: OpenMailbox) {
    var reason by remember { mutableStateOf("") }
    val args = Mailboxes.extendArgs(row, reason)
    val question = Mailboxes.extendQuestion(row)
    SignedStep(
        steps, Mailboxes.TITLE, Mailboxes.key(Mailboxes.EXTEND, args), moved = { Mailboxes.extendMoved(it, row) },
        result = { Mailboxes.extended(row, it, steps.server.zone()) }, running = true, onBack = steps.onBack, doneLabel = Mailboxes.DONE,
    ) { key, submit ->
        Text(question, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(Mailboxes.rowText(row, steps.server.zone()), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Text(Mailboxes.mailbox(row.address), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        row.user?.let { Text(Mailboxes.reader(it), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
        ReasonField(reason, { reason = Presence.limit(it) }, REASON)
        MainButton(Mailboxes.EXTEND_IT, {
            val problem = Presence.reasonProblem(reason)
            submit(if (problem != null) null else AdminChange(key, Mailboxes.EXTEND, Mailboxes.EXTEND_IT, args, Mailboxes.extendSigns(row, reason)), problem)
        }, icon = R.drawable.ic_fingerprint)
        OutlineButton(Mailboxes.CANCEL, steps.onFresh)
    }
}

@Composable
private fun ClosePage(steps: MailboxSteps, row: OpenMailbox) {
    val args = Mailboxes.closeArgs(row)
    val question = Mailboxes.closeQuestion(row)
    SignedStep(
        steps, Mailboxes.TITLE, Mailboxes.key(Mailboxes.CLOSE, args), moved = { Mailboxes.closeMoved(it, row) },
        result = { Mailboxes.closed(row, it) }, running = true, onBack = steps.onBack,
    ) { key, submit ->
        Text(question, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(Mailboxes.mailbox(row.address), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        row.user?.let { Text(Mailboxes.reader(it), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
        MainButton(Mailboxes.CLOSE_IT, { submit(AdminChange(key, Mailboxes.CLOSE, Mailboxes.CLOSE_IT, args, Mailboxes.signs(question)), null) }, icon = R.drawable.ic_fingerprint)
        OutlineButton(Mailboxes.CANCEL, steps.onFresh)
    }
}

/**
 * One signed step: the list is read once more before the fingerprint, and nothing is signed without signal or when [moved]
 * says that it is no longer as shown. [running]: the step is about a mailbox that is open now.
 */
@Composable
private fun SignedStep(
    steps: MailboxSteps, title: String, key: String, moved: (MailboxLists) -> String?, result: (Map<String, String?>) -> Pair<Boolean, String>,
    running: Boolean, onBack: () -> Unit, doneLabel: String = "Back to the list",
    form: @Composable ColumnScope.(key: String, submit: (AdminChange?, String?) -> Unit) -> Unit,
) {
    val server = steps.server
    val scope = rememberCoroutineScope()
    var looking by remember { mutableStateOf(false) }
    // One request ID for one opening of this page and one set of fields: "Try again" repeats with it; opened again it starts new,
    // so a new fingerprint never goes with the old signature.
    DisposableEffect(key) { onDispose { AdminListIds.forget(key) } }
    // The server takes the signature this long only; after that nothing is sent again from here.
    val until = remember { longArrayOf(0L) }
    val lookThenSign: Sign = { what, done ->
        looking = true
        scope.launch {
            val now = OfflineReads.within({ Listed<MailboxLists>(null, ComputerChanges.NO_SIGNAL, offline = true) }) { server.list() }
            looking = false
            val list = now.value
            val trouble = list?.let(moved)
            when {
                server.notThere -> steps.onNotThere()
                now.refused -> steps.onRefused(now.problem ?: Why.NOT_ALLOWED.sentence)
                list == null -> done(false, if (now.offline) ComputerChanges.NO_SIGNAL else now.problem)
                trouble != null -> steps.onRefused(trouble)
                else -> steps.sign(what) { signed, why ->
                    if (signed) until[0] = Recover.clock() + SettingsInUse.windows.signalSeconds * 1000L
                    done(signed, why)
                }
            }
        }
    }
    ChangePage(
        server.writes, lookThenSign, title, held = false, onBack = onBack, onFresh = steps.onFresh, result = result,
        refusal = { code, said -> Mailboxes.refusal(code, said, running) }, doneLabel = doneLabel,
        onRefused = { code, words -> (!Mailboxes.stays(code)).also { if (it) steps.onRefused(words) } },
        askAgain = Mailboxes.NO_ANSWER_YET, askedOut = SignedDecision.noAnswer(), asksItself = { Recover.clock() < until[0] }, leavesWhenOver = true, unsureWords = Mailboxes.TOO_LATE,
    ) { submit ->
        if (looking) Status(StatusKind.WAIT, Mailboxes.READING) else form(key, submit)
    }
}
