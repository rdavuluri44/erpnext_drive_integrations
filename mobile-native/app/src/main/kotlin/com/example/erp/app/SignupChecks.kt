package com.example.erp.app

import android.graphics.BitmapFactory
import android.util.Base64
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ModalBottomSheetProperties
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.SecureFlagPolicy
import com.example.erp.core.CheckLine
import com.example.erp.core.HrRead
import com.example.erp.core.Outcome
import com.example.erp.core.Part
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Saver
import com.example.erp.core.SignupChecks
import com.example.erp.core.SignupDecision
import com.example.erp.core.SignupItem
import com.example.erp.core.SignupSaid
import com.example.erp.core.Tone
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import com.example.erp.core.Why
import com.example.erp.core.SignedDecision
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The phone sign-up's requests in a real build, for the project manager and the admin (P82; core `SignupChecks`, path
 * table SC1-SC22): `pending` and `detail` read as the person (GET), and `confirm_identity`, `approve`, `confirm_rekey` and `refuse`
 * through the Saver with one request ID kept in memory for Try again ([InboxIds]).
 */
class ServerSignups(private val reader: Transport, writer: Transport, tracer: Tracer, private val user: () -> String?) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /** SC14 (AD1): the requests this person may decide now; why not, when they cannot be read. */
    fun pending(): Part<List<SignupItem>> {
        val reply = reader.call(SignupChecks.PENDING, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        val items = SignupChecks.pending(ServerAttendance.nested((reply as Reply.Answer).fields["items"])) ?: return Part.Missing(Why.UNREADABLE)
        return Part.Shown(items)
    }

    /** SC2: null when it could not be read (no connection, refused, damaged), or when the answer is about another request than [name]. */
    fun detail(name: String): SignupItem? {
        val reply = reader.call(SignupChecks.DETAIL, mapOf("name" to name), UUID.randomUUID().toString())
        val fields = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields ?: return null
        return SignupChecks.item(fields.mapValues { (key, value) -> if (key == "actions") ServerAttendance.nested(value) else value })?.takeIf { it.name == name }
    }

    /**
     * SC17: who reads (the signed-in user the frame already knows, `bootstrap.user`), for the warning that they checked
     * the identity themselves. Null when not known: then nothing is claimed either way, and the server still refuses
     * `second_approver_needed`.
     */
    fun me(): String? = user()?.trim()?.takeIf { it.isNotEmpty() }

    /** SC7 to SC12: one decision, and what it means. */
    fun decide(decision: SignupDecision, id: String, args: Map<String, String?>): SignupSaid {
        val result = saver.save(id, "${decision.word} (phone sign-up)", decision.method, args)
        val saved = result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY
        // SD6: kept on the phone with its signature; it sends by itself.
        if (result.kept) return SignupSaid(if (decision == SignupDecision.UNDO) SignupChecks.UNDO_KEPT else result.sentence, keepId = true, kept = true)
        return SignupChecks.said(decision, result.outcome, if (saved) result.fields["code"] else codes.take(id), result.sentence, result.fields["confirmer_role"]?.takeIf { saved }, result.fields["state"]?.takeIf { saved })
    }
}

/** A sign-up request's page from the Inbox row (SC1). */
@Composable
fun SignupCheckPage(
    server: ServerSignups, row: WaitingItem, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onDecided: () -> Unit,
    above: @Composable () -> Unit = {}, onSending: (Boolean) -> Unit = {},
) = SignupRequestPage(server, row.name, SignupChecks.heading(row), row.mark, sign, onBack, onDecided, above, onSending = onSending)

/**
 * One access request (AD2), from the Inbox or from Access requests: who asked, the checks done before a decision
 * (SC17, with `number_verified`), the history, and exactly the server's decisions, each signed with the fingerprint;
 * a refusal through its own sheet with a reason (AD3). The check code is typed from the person's phone, never shown
 * here (the server never sends it); the photo only for the one who checks the identity (SC18). No screenshot in any build.
 * [heading] null: by the request itself (SC19); [listed]: the list's item it was opened from, for `number_verified`
 * (SC19). [onSending] is told while a decision is asked or on its way, so the screen around keeps it on this page.
 */
@Composable
fun SignupRequestPage(
    server: ServerSignups, name: String, heading: String?, key: String, sign: (String, (Boolean, String?) -> Unit) -> Unit,
    onBack: () -> Unit, onDecided: () -> Unit, above: @Composable () -> Unit = {}, listed: SignupItem? = null, onSending: (Boolean) -> Unit = {},
) = CockpitType {
    KeepOffScreenshots()
    val scope = rememberCoroutineScope()
    var readAgain by remember(key) { mutableIntStateOf(0) }
    var loaded by remember(key) { mutableStateOf(false) }
    var item by remember(key) { mutableStateOf<SignupItem?>(null) }
    var me by remember(key) { mutableStateOf<String?>(null) }
    var now by remember(key) { mutableStateOf(LocalDateTime.now()) }
    // In memory only, like everything a person types.
    var code by remember(key) { mutableStateOf("") }
    var document by remember(key) { mutableStateOf<String?>(null) }
    var listSeen by remember(key) { mutableStateOf(false) }
    var reason by remember(key) { mutableStateOf("") }
    // The reason sheet open, and for which decision (Refuse, or S10's Undo new phone); null: closed.
    var sheetFor by remember(key) { mutableStateOf<SignupDecision?>(null) }
    val refusing = sheetFor != null
    var sheetTrouble by remember(key) { mutableStateOf<String?>(null) }
    // Set: sheetTrouble came from the reason's own checks (empty, too long), so typing takes it away; a failed fingerprint's stays.
    var sheetTroubleFromTyping by remember(key) { mutableStateOf(false) }
    var busy by remember(key) { mutableStateOf(false) }
    // b77: the fingerprint question is open (part of [busy]); Back does not wait for it, so one that never answers never holds the page.
    var asking by remember(key) { mutableStateOf(false) }
    var trouble by remember(key) { mutableStateOf<String?>(null) }
    var said by remember(key) { mutableStateOf<Pair<SignupDecision, SignupSaid>?>(null) }
    val shown = remember(key) { java.util.concurrent.atomic.AtomicBoolean(true) }
    DisposableEffect(key) {
        onDispose {
            shown.set(false)
            FingerprintQuestion.left(asking) // b77: its open question is closed
            onSending(false)
        }
    }
    LaunchedEffect(busy) { onSending(busy) }
    val back = { if (!busy || asking) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(key, readAgain) {
        loaded = false
        item = withContext(Dispatchers.IO) { server.detail(name) }
        me = server.me()
        now = LocalDateTime.now()
        loaded = true
    }

    fun decide(decision: SignupDecision) {
        val current = item ?: return
        if (busy) return
        SignupChecks.problem(decision, code, document, listSeen, reason)?.let {
            if (refusing) {
                sheetTrouble = it
                sheetTroubleFromTyping = true
            } else {
                trouble = it
            }
            return
        }
        trouble = null
        sheetTrouble = null
        busy = true
        asking = true
        sign(SignupChecks.question(decision, current, document, com.example.erp.core.AppName.shown(BuildConfig.APP_NAME))) { signed, why ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                busy = false
                if (refusing) {
                    sheetTrouble = why
                    sheetTroubleFromTyping = false
                } else {
                    trouble = why
                }
                return@sign
            }
            sheetFor = null
            val idKey = SignupChecks.idKey(decision, current, code, document, reason)
            val id = InboxIds.of(idKey)
            val args = SignupChecks.args(decision, current, code, document, reason, id)
            scope.launch {
                try {
                    val answer = withContext(Dispatchers.IO) { server.decide(decision, id, args) }
                    if (!answer.keepId) InboxIds.forget(idKey)
                    said = decision to answer
                    if (answer.done) onDecided()
                } finally {
                    busy = false
                }
            }
        }
    }

    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            val current = item?.let { SignupChecks.withList(it, listed) }
            Text(current?.takeIf { "undo" in it.actions }?.let(SignupChecks::heading) ?: heading ?: current?.let(SignupChecks::heading) ?: "Phone sign-up waiting", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val answer = said
            when {
                answer != null -> {
                    val (decision, words) = answer
                    if (words.done) Notice(StatusKind.OK, words.sentence) else if (words.kept) Notice(StatusKind.WAIT, words.sentence) else RefusalNotice(words.sentence)
                    if (words.keepId && !words.kept) MainButton("Try again", { said = null; decide(decision) })
                    if (words.reread && !words.done) MainButton("Read it again", { said = null; readAgain++ })
                    if (words.done) MainButton("Back to the list", back) else OutlineButton("Back to the list", back)
                }
                !loaded -> Status(StatusKind.WAIT, "Reading the request.")
                current == null -> {
                    // b42: read again by itself; the quiet "Try again" once the tries slowed down.
                    AutoRecover(true) { readAgain++ }
                    Notice(StatusKind.NONE, "This could not be read: no connection, or it no longer waits for you.")
                    QuietRetry { readAgain++ }

                    OutlineButton("Back to the list", back)
                }
                else -> {
                    RequestHeader(current, now)
                    Facts(
                        listOfNotNull(
                            current.email?.let { "Work mail" to it },
                            current.mobile?.let { "Mobile" to it },
                            (current.employeeName ?: current.employee)?.let { "Employee" to listOfNotNull(current.employeeName, current.employee?.let { e -> "($e)" }).joinToString(" ") },
                        ),
                    )
                    val lines = SignupChecks.checklist(current, me, now)
                    if (lines.isNotEmpty()) Panel { for (line in lines) CheckRow(line) }
                    val history = SignupChecks.history(current, now)
                    if (history.isNotEmpty()) {
                        SectionHeader("History", bucket = true)
                        Facts(history)
                    }
                    // SC18, SC20: only the one who checks the identity or confirms a re-key ever has the photo; the admin never.
                    // SC23: the Undo's photo, in memory only (P224: `has_photo` without it inline: not shown here; cleanup 3.69).
                    val photo = current.photo
                    if (photo != null) Photo(photo) else if (current.hasPhoto == true) Notice(StatusKind.NONE, PHOTO_NOT_SHOWN)
                    // PP3: a changed version is said above the decisions.
                    above()
                    // SD13 (cleanup 3.62 a): the outbox still keeps this request's signed decision: said so, no decision.
                    val held = heldDecision(setOf(SignupChecks.CONFIRM, SignupChecks.APPROVE, SignupChecks.REFUSE, SignupChecks.CONFIRM_REKEY, SignupChecks.REKEY_UNDO), name)
                    val choices = if (held) emptyList() else SignupChecks.choices(current)
                    if (held) Notice(StatusKind.WAIT, if ("undo" in current.actions) SignupChecks.UNDO_KEPT else SignedDecision.KEPT) else if (choices.isEmpty()) {
                        // R16: the server's actions only; none now: plain words and a fresh read, never the web.
                        Notice(StatusKind.INFO, SignupChecks.NOTHING_FOR_YOU)
                        MainButton("Read it again", { readAgain++ })
                    }
                    // P5: a refusal is said right above the decisions; the item stays open.
                    trouble?.let { RefusalNotice(it) }
                    if (busy) Status(StatusKind.WAIT, "Sending. Wait for the answer.")
                    if (SignupDecision.CONFIRM in choices) {
                        Notice(StatusKind.INFO, "Meet the person. Compare them and their photo with an original ID. Check the phone's fingerprints and faces together: only theirs may be left.")
                        OutlinedTextField(
                            code, { code = it.filter(Char::isDigit).take(6) }, Modifier.fillMaxWidth().keyField(), label = { Text("The 6-digit code on their phone") }, singleLine = true,
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword), textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner),
                        )
                        Text("The original document you checked", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                        for (kind in SignupChecks.DOCUMENTS) Choice(kind, document == kind, { document = kind })
                        SwitchRow("Fingerprints and faces checked", "Only the person's own are left on their phone.", listSeen, { listSeen = it })
                        MainButton("Confirm identity with fingerprint", { decide(SignupDecision.CONFIRM) }, enabled = !busy)
                    }
                    if (SignupDecision.CONFIRM_REKEY in choices) {
                        Notice(StatusKind.INFO, SignupChecks.SPEAK_FIRST)
                        MainButton("Confirm new phone with fingerprint", { decide(SignupDecision.CONFIRM_REKEY) }, enabled = !busy)
                    }
                    if (SignupDecision.UNDO in choices) {
                        Notice(StatusKind.WARN, SignupChecks.UNDO_WHAT)
                        OutlineButton("Undo new phone", {
                            if (!busy) {
                                sheetTrouble = null
                                sheetFor = SignupDecision.UNDO
                            }
                        }, danger = true)
                    }
                    if (SignupDecision.APPROVE in choices) {
                        // Approving an approved request again replaces its lost link (API.md `approve`).
                        MainButton(if (current.state == SignupChecks.APPROVED) "Approve again (new link)" else "Approve with fingerprint", { decide(SignupDecision.APPROVE) }, enabled = !busy)
                    }
                    if (SignupDecision.REFUSE in choices) {
                        OutlineButton("Refuse", {
                            if (!busy) {
                                sheetTrouble = null
                                sheetFor = SignupDecision.REFUSE
                            }
                        }, danger = true)
                    }
                    OutlineButton("Back to the list", back)
                    val undoing = sheetFor == SignupDecision.UNDO
                    if (refusing) {
                        RefuseSheet(
                            // Counted and limited as the server counts (SC13): over the limit it is said at once, and nothing is sent;
                            // typing takes away only "say why" (a fingerprint that failed stays said).
                            reason, {
                                reason = it
                                if (sheetTroubleFromTyping) {
                                    sheetTrouble = null
                                    sheetTroubleFromTyping = false
                                }
                            }, beforeCheck = current.state == SignupChecks.PENDING_IDENTITY,
                            trouble = if (undoing) {
                                // SC25: as the server counts it; never cut, over the most it is said at once.
                                Presence.reasonProblem(reason).takeIf { reason.trim().let { r -> r.codePointCount(0, r.length) } > Presence.REASON_MAX } ?: sheetTrouble
                            } else {
                                SignupChecks.problem(SignupDecision.REFUSE, "", null, false, reason).takeIf { SignupChecks.reasonLength(reason) > SignupChecks.REASON_MAX } ?: sheetTrouble
                            },
                            onRefuse = { decide(sheetFor ?: SignupDecision.REFUSE) }, onCancel = { if (!busy) sheetFor = null }, undo = undoing,
                            report = sheetTrouble != null && !sheetTroubleFromTyping, // P388: a failed fingerprint
                        )
                    }
                }
            }
        }
    }
}

/** A tone of the sign-up rules as the mark and colour of the screens. */
private fun signupKind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

/** The design's header card: the name, the kind, the state in mark and words, and how long it stays open. */
@Composable
private fun RequestHeader(item: SignupItem, now: LocalDateTime) {
    Panel {
        val title = MaterialTheme.typography.titleMedium
        Text(item.personName, style = title.copy(fontSize = (title.fontSize.value + 3).sp, lineHeight = (title.lineHeight.value + 3).sp), color = Look.Ink)
        RequestMarks(item)
        RequestTime(item, now)
    }
}

/** The kind (a quiet tag) and the state (mark and words, never colour alone), side by side where they fit. */
@Composable
internal fun RequestMarks(item: SignupItem) {
    val (tone, words) = SignupChecks.status(item)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp), itemVerticalAlignment = Alignment.CenterVertically) {
        item.kind?.let { Tag(SignupChecks.kindWords(it)) }
        Pill(signupKind(tone), words)
    }
}

/** SC16: "Runs out <when>", or "Has run out" with its mark. */
@Composable
internal fun RequestTime(item: SignupItem, now: LocalDateTime) {
    val (ended, words) = SignupChecks.timeLeft(item, now) ?: return
    if (ended) Status(StatusKind.BAD, words, style = MaterialTheme.typography.bodyMedium) else Text(words, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
}

/**
 * Labels and values on one card (the design's P2): side by side, the label taking about two fifths; from a font size
 * of 1.5 the value stands under its label, so a long one is never squeezed.
 */
@Composable
private fun Facts(rows: List<Pair<String, String>>) {
    if (rows.isEmpty()) return
    val stacked = LocalDensity.current.fontScale >= 1.5f
    Panel {
        for ((label, value) in rows) {
            if (stacked) {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(label, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = Look.Muted)
                    Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold, color = Look.Ink)
                }
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(label, Modifier.weight(0.42f), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = Look.Muted)
                    Text(value, Modifier.weight(0.58f), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold, color = Look.Ink, textAlign = TextAlign.End)
                }
            }
        }
    }
}

/** One line of the checks (P1): the document's icon or the state's mark, then the words, never cut; a warning as its own block. */
@Composable
private fun CheckRow(line: CheckLine) {
    if (line.warning) return Notice(StatusKind.WARN, line.words)
    val kind = signupKind(line.tone)
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        if (line.document) {
            Icon(painterResource(R.drawable.ic_id_document), contentDescription = null, modifier = Modifier.size(20.dp), tint = Look.Accent)
        } else {
            Text(kind.mark, color = kind.color(), fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodyMedium)
        }
        Text(line.words, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
    }
}

/**
 * Refuse with a reason (AD3, the design's P3): the reason counted as the server counts it (SC13), what the person
 * will see, and the refusal signed with the fingerprint. With large text the two buttons stand one above the other.
 * The sheet's own window is kept off screenshots in every build (secure policy on, not inherited from the page).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RefuseSheet(reason: String, onReason: (String) -> Unit, beforeCheck: Boolean, trouble: String?, onRefuse: () -> Unit, onCancel: () -> Unit, undo: Boolean = false, report: Boolean = false) {
    ModalBottomSheet(
        onDismissRequest = onCancel, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        // Its own window: no screenshot of it either, in any build (not only inherited from the page's window).
        properties = ModalBottomSheetProperties(securePolicy = SecureFlagPolicy.SecureOn),
        shape = RoundedCornerShape(topStart = Look.Sheet, topEnd = Look.Sheet), containerColor = Look.Surface, contentColor = Look.Ink,
    ) {
        // P317: the sheet is a window of its own; the app's text size again.
        KeepTextSize {
            Column(
                Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).navigationBarsPadding().imePadding().padding(start = 16.dp, end = 16.dp, top = 20.dp, bottom = 20.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                val title = MaterialTheme.typography.titleMedium
                Text(if (undo) "Undo the new phone" else "Refuse this request", style = title.copy(fontSize = (title.fontSize.value + 3).sp, lineHeight = (title.lineHeight.value + 3).sp), color = Look.Ink)
                OutlinedTextField(
                    reason, onReason, Modifier.fillMaxWidth().heightIn(min = 96.dp, max = 168.dp), label = { Text(if (undo) "Why it is undone" else "Why it is refused") },
                    textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(14.dp),
                )
                FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (trouble != null) Status(StatusKind.BAD, trouble, Modifier.padding(end = 8.dp), style = MaterialTheme.typography.bodyMedium, report = report)
                    val counted = if (undo) reason.trim().let { it.codePointCount(0, it.length) } else SignupChecks.reasonLength(reason)
                    Text("$counted / ${if (undo) Presence.REASON_MAX else SignupChecks.REASON_MAX}", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold, color = Look.Ink)
                }
                // Before the identity check the person's phone shows "waiting" until the request ends (API.md `status`).
                Text(
                    when {
                        undo -> "The person and HR are told."
                        beforeCheck -> "They will see the request as waiting until it ends; tell them in person."
                        else -> "The person is told."
                    },
                    style = MaterialTheme.typography.bodyMedium, color = Look.Muted,
                )
                if (LocalDensity.current.fontScale < 1.5f) {
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        OutlineButton("Cancel", onCancel, Modifier.weight(0.38f))
                        OutlineButton(if (undo) "Undo with fingerprint" else "Refuse with fingerprint", onRefuse, Modifier.weight(0.62f), danger = true)
                    }
                } else {
                    OutlineButton(if (undo) "Undo with fingerprint" else "Refuse with fingerprint", onRefuse, danger = true)
                    OutlineButton("Cancel", onCancel)
                }
            }
        }
    }
}

/**
 * A photo held in memory (the person's face for the identity check, a task's proof photo), decoded in memory only, off
 * the main thread, never larger than the screen needs.
 */
@Composable
internal fun Photo(dataUrl: String, description: String = "The person's photo", notShown: String = PHOTO_NOT_SHOWN) {
    var loaded by remember(dataUrl) { mutableStateOf(false) }
    var bitmap by remember(dataUrl) { mutableStateOf<android.graphics.Bitmap?>(null) }
    LaunchedEffect(dataUrl) {
        bitmap = withContext(Dispatchers.Default) { photoBitmap(dataUrl) }
        loaded = true
    }
    val shown = bitmap
    when {
        shown != null -> Image(shown.asImageBitmap(), contentDescription = description, modifier = Modifier.fillMaxWidth().heightIn(max = 360.dp))
        loaded -> Notice(StatusKind.NONE, notShown)
    }
}

const val PHOTO_NOT_SHOWN = "The photo cannot be shown."

/** The most a side of the photo may measure (the server's own limit is far below), and the size it is shown at. */
private const val PHOTO_MOST = 4000
private const val PHOTO_SHOWN = 1280

/**
 * How much the photo is made smaller while it is decoded (a power of two, as the decoder takes it), so its longer
 * side comes to about [PHOTO_SHOWN]; null when it is no picture or a side is over [PHOTO_MOST]: it is not decoded at all.
 */
internal fun photoSample(width: Int, height: Int): Int? {
    if (width <= 0 || height <= 0 || width > PHOTO_MOST || height > PHOTO_MOST) return null
    var sample = 1
    while (maxOf(width, height) / (sample * 2) >= PHOTO_SHOWN) sample *= 2
    return sample
}

/** The size is read first, without making a bitmap; only a picture within the limits is decoded, and smaller. */
private fun photoBitmap(dataUrl: String): android.graphics.Bitmap? {
    val bytes = try {
        Base64.decode(dataUrl.substringAfter(','), Base64.NO_WRAP)
    } catch (e: IllegalArgumentException) {
        return null
    }
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
    val sample = photoSample(bounds.outWidth, bounds.outHeight) ?: return null
    return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
}
