package com.example.erp.app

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
import com.example.erp.core.ComputerChanges
import com.example.erp.core.HrRead
import com.example.erp.core.NotMeSaid
import com.example.erp.core.PersonalRecords
import com.example.erp.core.RecordRequest
import com.example.erp.core.RecordRequests
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.TeamDecisions
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The questions about one personal record against the server (rules in core PersonalRecords): [reader] for the list, read
 * live and never kept; [writes] for the answer and the end (the admin lists' one path with its trace and request ID).
 * Blocks: off the main thread.
 */
class ServerPersonalRecords(private val reader: Transport, internal val writes: ServerAdminLists) {
    /** The server itself said that it has no such call: no row and no page, until the app starts again. */
    var notThere by mutableStateOf(false)
        private set

    fun list(): Listed<RecordRequests> {
        val reply = reader.call(PersonalRecords.LIST, emptyMap(), UUID.randomUUID().toString())
        if (reply is Reply.Answer && TeamDecisions.noCall(reply)) {
            notThere = true
            return Listed(null, null, why = Why.NOT_THERE)
        }
        HrRead.why(reply)?.let { found ->
            val why = if (found == Why.NOT_THERE) Why.SERVER_FAILED else found // a gateway's 404 says nothing about the call
            val elsewhere = reply is Reply.Answer && reply.fields["code"] == "phone_only"
            return Listed(null, if (elsewhere) "Open this on your key phone." else why.sentence, offline = why == Why.NO_CONNECTION, why = why)
        }
        val fields = (reply as Reply.Answer).fields
        return PersonalRecords.read(ServerAttendance.nested(fields["waiting"]), ServerAttendance.nested(fields["open"]), fields["minutes"])?.let { Listed(it, null) }
            ?: Listed(null, Why.UNREADABLE.sentence, why = Why.UNREADABLE)
    }
}

/**
 * "Read one personal record" (owner, 27 December 2026): the HR Head sees who asks to read whose record and why, and says yes or
 * no with the fingerprint; a record that can be read now is ended here too, without one. Its row under More leads here, and
 * its row in Inbox with the alert (which says nothing of it); no link and no other app. Online only: nothing is kept on the phone, and nothing is decided from an older list. No
 * screenshot, and no picture with an error report.
 */
@Composable
internal fun PersonalRecordsScreen(server: ServerPersonalRecords, sign: Sign, onLeave: () -> Unit) {
    KeepOffScreenshots()
    NoErrorPicture()
    var version by remember { mutableIntStateOf(0) }
    // Each refusal drops the list read before: it is not shown again, neither by Back nor without signal.
    var refusals by remember { mutableIntStateOf(0) }
    val read = rememberListed(version, refusals) { server.list() }
    // The question on show, with the minutes the list named beside it.
    var asked by remember { mutableStateOf<Pair<RecordRequest, Int?>?>(null) }
    var ending by remember { mutableStateOf<RecordRequest?>(null) }
    // Why the last answer was not taken, over the list read again.
    var refused by remember { mutableStateOf<String?>(null) }
    // Only the ERP's own word that it has no such call: a gateway's 404 is a list that could not be read.
    val notThere = server.notThere
    val leave by rememberUpdatedState(onLeave)
    LaunchedEffect(notThere) { if (notThere) leave() }
    val question = asked
    if (question != null) {
        QuestionPage(
            server, sign, question.first, question.second, onBack = { asked = null }, onFresh = { asked = null; version++ },
            onRefused = { refused = it; asked = null; refusals++ }, onNotThere = onLeave,
        )
        return
    }
    val running = ending
    if (running != null) {
        EndPage(server.writes, running, onBack = { ending = null }, onFresh = { ending = null; version++ })
        return
    }
    AdminPage(onLeave, PersonalRecords.TITLE) {
        refused?.takeIf { it != read?.problem }?.let { Notice(StatusKind.BAD, it) }
        if (read == null || notThere) Status(StatusKind.WAIT, PersonalRecords.READING)
        else {
            read.problem?.let { MissingRead(read.why ?: if (read.offline) Why.NO_CONNECTION else Why.UNREADABLE, { version++ }, text = it) }
            // An older list, shown while there is no signal, is to look at only.
            read.value?.let { list ->
                RequestList(list, fresh = read.problem == null, onAsked = { refused = null; asked = it to list.minutes }, onEnd = { refused = null; ending = it })
            }
        }
    }
}

/** The questions that wait and the records that can be read now; without a [fresh] list nothing here can be tapped. */
@Composable
private fun RequestList(list: RecordRequests, fresh: Boolean, onAsked: (RecordRequest) -> Unit, onEnd: (RecordRequest) -> Unit) {
    if (!fresh) Status(StatusKind.INFO, SignedDecision.NEEDS_SIGNAL)
    if (list.unread) Notice(StatusKind.WARN, PersonalRecords.UNREAD_ROW)
    else if (list.waiting.isEmpty()) Notice(StatusKind.INFO, PersonalRecords.NOBODY_ASKS)
    for (row in list.waiting) {
        RowCard(R.drawable.ic_id_document, PersonalRecords.rowTitle(row), PersonalRecords.rowText(row), chevron = fresh, onClick = if (fresh) ({ onAsked(row) }) else null)
    }
    if (list.open.isNotEmpty()) SectionHeader(PersonalRecords.OPEN_NOW)
    for (row in list.open) {
        Panel {
            Text(PersonalRecords.record(row), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            Text(PersonalRecords.about(row), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            Text(PersonalRecords.openText(row), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            if (fresh && PersonalRecords.ends(row)) OutlineButton(PersonalRecords.END_NOW, { onEnd(row) })
        }
    }
}

/** One question: who asks, which record, whose, why and for how long, all before the fingerprint; then yes or no. */
@Composable
private fun QuestionPage(
    server: ServerPersonalRecords, sign: Sign, row: RecordRequest, minutes: Int?,
    onBack: () -> Unit, onFresh: () -> Unit, onRefused: (String) -> Unit, onNotThere: () -> Unit,
) {
    NoErrorPicture()
    val scope = rememberCoroutineScope()
    var looking by remember { mutableStateOf(false) }
    // One request ID for one opening of this page: it repeats with it, and the question opened again starts new, so a new
    // fingerprint never goes with the old signature.
    DisposableEffect(row.name) { onDispose { for (yes in listOf(true, false)) AdminListIds.forget(PersonalRecords.key(row, yes)) } }
    // The server takes the signature this long only; after that the page no longer asks by itself.
    val until = remember { longArrayOf(0L) }
    // Read once more before the fingerprint: without signal, or once the question is gone or changed, nothing is signed.
    val lookThenSign: Sign = { what, done ->
        looking = true
        scope.launch {
            val now = OfflineReads.within({ Listed<RecordRequests>(null, ComputerChanges.NO_SIGNAL, offline = true) }) { server.list() }
            looking = false
            val list = now.value
            val same = list?.waiting?.firstOrNull { it.name == row.name }
            when {
                server.notThere -> onNotThere()
                now.refused -> onRefused(now.problem ?: Why.NOT_ALLOWED.sentence)
                list == null -> done(false, if (now.offline) ComputerChanges.NO_SIGNAL else now.problem)
                same == null -> onRefused(PersonalRecords.GONE)
                same != row || list.minutes != minutes -> onRefused(PersonalRecords.CHANGED)
                else -> sign(what) { signed, trouble ->
                    if (signed) until[0] = Recover.clock() + SettingsInUse.windows.signalSeconds * 1000L
                    done(signed, trouble)
                }
            }
        }
    }
    ChangePage(
        server.writes, lookThenSign, PersonalRecords.TITLE, held = false, onBack = onBack, onFresh = onFresh,
        result = { PersonalRecords.result(row, it) }, refusal = { code, said -> PersonalRecords.refusal(code, said, row.asker) },
        // After TOO_LATE only the list, read again, says what counts.
        onRefused = { code, words -> (PersonalRecords.leaves(code) || words == PersonalRecords.TOO_LATE).also { if (it) onRefused(words) } },
        askAgain = PersonalRecords.NO_ANSWER_YET, askedOut = SignedDecision.noAnswer(), asksItself = { Recover.clock() < until[0] }, leavesWhenOver = true, unsureWords = PersonalRecords.TOO_LATE,
    ) { submit ->
        Text(PersonalRecords.question(row), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(PersonalRecords.about(row), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(PersonalRecords.why(row), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Text(PersonalRecords.limits(minutes), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        PersonalRecords.notTold(row)?.let { Status(StatusKind.INFO, it) }
        if (looking) Status(StatusKind.WAIT, PersonalRecords.READING)
        else {
            fun answer(yes: Boolean) = submit(AdminChange(PersonalRecords.key(row, yes), PersonalRecords.DECIDE, PersonalRecords.TITLE, PersonalRecords.args(row, yes), PersonalRecords.signs(row, yes)), null)
            MainButton(PersonalRecords.yes(row), { answer(true) }, icon = R.drawable.ic_fingerprint)
            OutlineButton(PersonalRecords.NO, { answer(false) })
        }
    }
}

/** "End it now": asked once, then sent without a fingerprint (it only takes something away), and again by itself until it is answered. */
@Composable
private fun EndPage(writes: ServerAdminLists, row: RecordRequest, onBack: () -> Unit, onFresh: () -> Unit) {
    // 0: not said yet; then the number of the try.
    var version by remember { mutableIntStateOf(0) }
    var said by remember { mutableStateOf<NotMeSaid?>(null) }
    var lostOne by remember { mutableStateOf(false) }
    val key = PersonalRecords.endKey(row)
    DisposableEffect(key) { onDispose { AdminListIds.forget(key) } }
    LaunchedEffect(version) {
        if (version == 0) return@LaunchedEffect
        said = null
        val request = AdminListIds.of(key)
        val (got, code) = withContext(Dispatchers.IO) { writes.change(request, PersonalRecords.END_NOW, PersonalRecords.END, PersonalRecords.endArgs(row) + ("request_id" to request)) }
        said = PersonalRecords.ended(row, got, code, lostOne).also { if (it.again) lostOne = true }
    }
    val answer = said
    AdminPage({ if (version == 0) onBack() else if (answer != null) onFresh() }, PersonalRecords.TITLE) {
        Text(PersonalRecords.record(row), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Text(PersonalRecords.about(row), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        when {
            version == 0 -> {
                Text(PersonalRecords.endQuestion(row), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                MainButton(PersonalRecords.END_YES, { if (version == 0) version = 1 })
                OutlineButton("Cancel", onBack)
            }
            answer == null -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            else -> {
                Notice(if (answer.done) StatusKind.OK else if (answer.again) StatusKind.WAIT else StatusKind.BAD, answer.words)
                if (answer.again) {
                    AutoRecover(true) { version++ }
                    QuietRetry { version++ }
                }
                MainButton("Back to the list", onFresh)
            }
        }
    }
}
