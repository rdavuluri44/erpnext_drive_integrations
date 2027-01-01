package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.example.erp.core.Amendment
import com.example.erp.core.ApprovalDocument
import com.example.erp.core.DocFile
import com.example.erp.core.DocGot
import com.example.erp.core.DocLine
import com.example.erp.core.DocTable
import com.example.erp.core.DriveFiles
import com.example.erp.core.DriveGot
import com.example.erp.core.DriveView
import com.example.erp.core.Inbox
import com.example.erp.core.Jmap
import com.example.erp.core.Said
import com.example.erp.core.Unread
import com.example.erp.core.SlowDown
import com.example.erp.core.Why
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * D8: one attachment, whole (the File list's size) and of the kind its name says (its first bytes), into a random
 * folder under [root]; otherwise the folder goes at once. The caller deletes it when the viewer closes.
 */
internal fun ServerApprovals.fetch(file: DocFile, root: File): DriveGot<File> {
    ApprovalDocument.notOpened(file)?.let { return DriveGot.No(it, again = false) }
    val fetch = fetcher ?: return DriveGot.No(ApprovalDocument.NO_ADDRESS, again = false)
    val folder = DriveOpen.folder(root)
    val part = File(folder, DriveFiles.cleanName(file.name))
    return DriveOpen.keptOnlyOpen(folder) {
        when (val got = fetch.fetch(ApprovalDocument.FETCH, ApprovalDocument.fetchArgs(file), part, file.size!!, {}) { _, _ -> }) {
            // The folder swept meanwhile (a lock): the bytes are gone, never a crash.
            Fetched.Whole -> if (Jmap.looksLike(file.view, head(part))) DriveGot.Yes(part) else DriveGot.No(ApprovalDocument.NOT_WHAT_IT_SAYS, again = false)
            Fetched.Damaged, Fetched.RangeRefused -> DriveGot.No(DriveFiles.DAMAGED)
            is Fetched.Lost -> DriveGot.No(if (got.reason == "cut short") DriveFiles.DAMAGED else DriveFiles.LOST)
            is Fetched.Refused -> when (got.status) {
                401 -> DriveGot.No(DriveFiles.SIGNED_OUT, again = false)
                403, 404 -> DriveGot.No(ApprovalDocument.FILE_NOT_ALLOWED, again = false)
                else -> DriveGot.No(DriveFiles.DRIVE_BUSY)
            }
            is Fetched.Unsafe -> DriveGot.No(got.sentence)
        }
    }
}

/**
 * R11, R15 (core ApprovalDocument): the whole document behind one approval, read live as the person
 * (`approval_document`): its stage and amount, its fields, every table (items, taxes) line by line, and its
 * attachments, opened inside the app. A cancelled document offers "Make a corrected copy" (`approval_amend`): a
 * reason, one fingerprint, one request ID kept for Try again. Nothing is kept: an opened attachment is deleted when it
 * closes and at every lock. Back returns to the approval (not while a request is on its way); [backLabel] is the button at
 * the end that does the same, null (a figure's list, which has no approval behind it): only the arrow at the top.
 */
@Composable
internal fun DocumentPage(
    server: ServerApprovals, doctype: String, name: String, title: String, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit,
    maxSide: Int = 4096, metered: () -> Boolean = rememberMetered(), backLabel: String? = "Back to the approval",
) {
    // A whole document (lines, amounts, attachments) is never in a screenshot, in any build.
    KeepOffScreenshots()
    NoErrorPicture()
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var again by remember { mutableIntStateOf(0) }
    var got by remember { mutableStateOf<DocGot?>(null) }
    var shown by remember { mutableStateOf<Pair<File, DriveView>?>(null) }
    var fileNote by remember { mutableStateOf<String?>(null) }
    var getting by remember { mutableStateOf(false) }
    var reason by remember { mutableStateOf("") }
    var asking by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    var said by remember { mutableStateOf<Pair<Amendment, Said>?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    // A fingerprint answer that comes after the page went sends nothing.
    val here = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { here.set(false); FingerprintQuestion.left(asking) } }
    val back = { if (!sending) onBack() }
    val held = heldDecision(setOf(ApprovalDocument.AMEND), name)
    // Once the outbox finished it, the page is read again and nothing said before stays (as ExceptionsScreen).
    WhenHeldEnds(held, sending, kept = said?.second?.kept == true) { said = null; again++ }
    var askingFile by remember { mutableStateOf<DocFile?>(null) }
    BackHandler(onBack = back)
    LaunchedEffect(again) {
        got = null
        got = OfflineReads.within({ DocGot.No(ApprovalDocument.UNREADABLE, unread = Unread(Why.NO_CONNECTION, retry = true)) }) { server.document(doctype, name) }
    }
    val file = shown
    if (file != null) {
        val close = {
            file.first.parentFile?.deleteRecursively()
            shown = null
        }
        DisposableEffect(file) { onDispose { file.first.parentFile?.deleteRecursively() } }
        BackHandler(onBack = close)
        Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = close)
            Text(file.first.name, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            Box(Modifier.fillMaxWidth().weight(1f)) { InsideView(file.first, file.second, maxSide = maxSide) }
            OutlineButton("Close", close)
        }
        return
    }

    fun open(doc: DocFile) {
        fileNote = null
        getting = true
        scope.launch {
            // A file that comes after Back (this scope ended meanwhile) never stays.
            var came: File? = null
            val result = try {
                withContext(Dispatchers.IO) {
                    server.fetch(doc, DriveOpen.root(context)).also {
                        came = (it as? DriveGot.Yes)?.value
                        if (!isActive) came?.parentFile?.deleteRecursively()
                    }
                }.also { ensureActive() }
            } catch (e: kotlinx.coroutines.CancellationException) {
                came?.parentFile?.deleteRecursively()
                throw e
            }
            getting = false
            when (result) {
                is DriveGot.Yes -> shown = result.value to doc.view
                is DriveGot.No -> fileNote = result.sentence
            }
        }
    }

    /** D9, D10: one fingerprint, then `approval_amend` with the request ID kept for this amendment until its answer is final. */
    fun amend(amendment: Amendment, question: String) {
        if (asking || sending) return
        trouble = null
        asking = true
        sign(question) { signed, why ->
            if (!here.get()) return@sign
            asking = false
            if (!signed) {
                trouble = why
                return@sign
            }
            val key = ApprovalDocument.key(amendment)
            val id = InboxIds.of(key)
            sending = true
            scope.launch {
                try {
                    val answer = withContext(Dispatchers.IO) { server.amend(id, amendment) }
                    if (!answer.keepId) InboxIds.forget(key)
                    said = amendment to answer
                    if (answer.done || answer.lookAgain) {
                        reason = ""
                        again++
                    }
                } finally {
                    sending = false
                }
            }
        }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text("The whole document, as the company system shows it to you. Reference: ${Inbox.short(name)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            said?.takeIf { !(held && it.second.kept) }?.let { (amendment, words) ->
                if (words.done) Notice(StatusKind.OK, words.sentence) else if (words.kept) Notice(StatusKind.WAIT, words.sentence) else RefusalNotice(words.sentence)
                if (words.keepId && !words.kept && !sending) MainButton("Try again", { said = null; amend(amendment, "Try again: make a corrected copy of ${Inbox.short(amendment.name)}. Reason: ${Inbox.short(amendment.reason)}") })
            }
            // SD6: an amendment kept with its signature sends by itself (up to 24 h, same ID and header): said whether or not
            // the document can be read now (offline too), and no form again.
            if (held) Notice(StatusKind.WAIT, ApprovalDocument.KEPT)
            when (val read = got) {
                null -> Status(StatusKind.WAIT, "Reading the whole document.")
                is DocGot.No -> {
                    val unread = read.unread
                    // Read again by itself only where nothing could be read (never a refusal), and not while a corrected copy
                    // is asked, sent or held.
                    if (unread?.retry == true && !asking && !sending && !held) MissingRead(unread.why, { again++ }, read.sentence, auto = true, sent = said != null)
                    else {
                        // Beside the corrected copy "Didn't work." would be taken for the copy.
                        Notice(StatusKind.NONE, if (unread?.why == Why.SLOW_DOWN) SlowDown.SLOW_DOWN else read.sentence)
                        if (read.again) MainButton("Try again", { again++ })
                    }
                }
                is DocGot.Yes -> {
                    val doc = read.document
                    ApprovalDocument.amountLine(doc)?.let { line ->
                        if (doc.amount == null || ApprovalDocument.moneyMissing(doc)) Status(StatusKind.INFO, line) else Text("Amount: $line", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                    }
                    Panel {
                        doc.title?.let { Text(it, style = MaterialTheme.typography.titleMedium, color = Look.Ink) }
                        Text("Now: ${ApprovalDocument.stage(doc)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                        doc.amendedFrom?.let { Text("Corrected copy of $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                    }
                    if (doc.lines.isNotEmpty()) Panel { for (line in doc.lines) DocLineText(line) }
                    for (table in doc.tables) DocTablePart(table)
                    Text("Attachments", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                    if (doc.files.isEmpty()) Text(ApprovalDocument.NO_FILES, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                    for (each in doc.files) {
                        val why = ApprovalDocument.notOpened(each)
                        // DF19: a large file on mobile data is asked about first, as in Drive and Mail.
                        if (why == null) OutlineButton("Open ${ApprovalDocument.fileLine(each)}", { if (!getting) { if (DriveFiles.askOnData(each.size ?: 0, metered())) askingFile = each else open(each) } })
                        else Panel {
                            Text(ApprovalDocument.fileLine(each), style = MaterialTheme.typography.bodyLarge)
                            Status(StatusKind.INFO, why, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                    if (getting) Status(StatusKind.WAIT, "Fetching the attachment.")
                    fileNote?.let { Notice(StatusKind.WARN, it) }
                    // D9: a cancelled document gets a corrected copy, with a reason and the fingerprint.
                    val waiting = said?.second?.keepId == true || held
                    if (ApprovalDocument.amendable(doc) && said?.second?.done != true && !waiting) {
                        Text("Make a corrected copy", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                        Text("The cancelled document stays as it is. A new draft is made from it for the sender to correct and send again.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                        ReasonField(reason, { reason = it.take(ApprovalDocument.REASON_MAX) }, "Why (5 to 500 characters)")
                        val problem = ApprovalDocument.reasonProblem(reason)
                        if (problem != null && reason.isNotEmpty()) Status(StatusKind.WARN, problem)
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        when {
                            sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
                            else -> MainButton("Make a corrected copy with your fingerprint", {
                                if (problem == null) amend(ApprovalDocument.amendment(doc, reason), ApprovalDocument.question(doc, reason)) else trouble = problem
                            })
                        }
                    }
                }
            }
            if (backLabel != null) OutlineButton(backLabel, back)
        }
    }
    askingFile?.let { each ->
        AppAlertDialog(
            onDismissRequest = { askingFile = null },
            text = { Text(DriveFiles.dataQuestion(each.size ?: 0), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
            confirmButton = { SmallAction("Open now", { askingFile = null; open(each) }) },
            dismissButton = { SmallAction("Cancel", { askingFile = null }) },
        )
    }
}

@Composable
internal fun DocLineText(line: DocLine) = Text("${line.label}: ${line.value}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)

/** One table (items, taxes): [ApprovalDocument.ROWS_AT_ONCE] lines at a time, "Show more lines" for the next. */
@Composable
private fun DocTablePart(table: DocTable) {
    var count by remember(table) { mutableIntStateOf(ApprovalDocument.ROWS_AT_ONCE) }
    Text("${table.label} (${table.rows.size})", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    for (row in table.rows.take(count)) Panel {
        Text(row.name, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        for (line in row.lines) DocLineText(line)
    }
    if (table.more) Status(StatusKind.INFO, ApprovalDocument.MORE_LINES, style = MaterialTheme.typography.bodyMedium)
    if (table.rows.size > count) OutlineButton("Show more lines (${table.rows.size - count} more)", { count += ApprovalDocument.ROWS_AT_ONCE })
}
