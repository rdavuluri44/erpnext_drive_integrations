package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.DriveFiles
import com.example.erp.core.Format
import com.example.erp.core.Jmap
import com.example.erp.core.MailAttachment
import com.example.erp.core.MailGate
import com.example.erp.core.MailItem
import com.example.erp.core.MailResult
import com.example.erp.core.MailSession
import com.example.erp.core.MailTrouble
import com.example.erp.core.MailWindow
import com.example.erp.core.Mails
import com.example.erp.core.OpenedMail
import com.example.erp.core.Person
import com.example.erp.core.TextPart
import java.io.File
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The real Mail for the frame (b74, mail phase 3): the activity's [link], where Mail stands now ([gate]: the modules,
 * the mailbox, the lock, the offline limit), the person's mailbox addresses from the start answer, the phone's browser
 * for a link inside a mail ([open]), and [walk], which walks a tapped mail sign-in inside the app, with a fingerprint.
 * [version] moves when mail was signed in or taken away elsewhere and when a mail alert arrives while the app is open,
 * so the place reads again. [hiddenIn]: how long until the offline
 * limit hides what is kept (0: now), so the gate is asked again at that moment, not up to a minute later (rule 7).
 */
class MailHere(
    val link: MailLink,
    val version: Int,
    val gate: () -> MailGate,
    val mailboxes: List<String>,
    val open: (String) -> Boolean,
    val walk: Walk,
    val hiddenIn: () -> Long = { Long.MAX_VALUE },
)

/** The mail sign-in button. */
const val SIGN_IN_TO_MAIL = "Sign in to mail"

/** Said over a kept list when the newest could not be read. */
const val KEPT_MAIL = "This is your mail as last read on this phone."

/** How often the open Mail place checks where it stands and reads again by itself (the plan's 60 s). */
private const val MAIL_RECHECK_MS = 60_000L

/** Never sooner than this: the limit's own moment is checked, then the next one. */
private const val MIN_WAKE_MS = 250L

private val zone: ZoneId get() = ZoneId.systemDefault()

private fun local(at: Instant) = LocalDateTime.ofInstant(at, zone)

private fun names(people: List<Person>) = people.joinToString(", ") { it.name }

/** "Inbox" is the approvals place (owner): the received mail is called Received. */
private fun folderName(role: String?, name: String) = if (role == "inbox") "Received" else name

/**
 * Mail with the person's own mailboxes: the gate's sentence, the mail sign-in, or the list, one mail and its
 * attachments. Nothing of mail is read or shown unless the gate says RUN, checked again every minute, after every
 * alert and on every visit: locked, past the offline hours or signed out of mail, what was on screen goes at once.
 * The mail's text is never kept on the phone; an attachment (a picture, a PDF or text only) lives in the folder of opened
 * files only while it is shown (`DriveOpen`: deleted on close, at lock, at every start and in every wipe).
 */
@Composable
fun ServerMailScreen(here: MailHere, settings: AppSettings, asked: String?, onOpened: () -> Unit, onLeave: () -> Unit, maxSide: Int, metered: () -> Boolean = rememberMetered(), room: (File) -> Long = roomIn(LocalContext.current)) {
    // Mail's own words, addresses and files: no screenshot, no picture in the recent apps (as HR's pay pages).
    KeepOffScreenshots()
    val link = here.link
    // The loop below lives on across recompositions: it always asks the newest gate, addresses and limit.
    val current by rememberUpdatedState(here)
    val context = LocalContext.current
    val company = settings.mailCompanyDomains.toSet()
    var tick by remember { mutableIntStateOf(0) }
    var gate by remember { mutableStateOf<MailGate?>(null) }
    var session by remember { mutableStateOf<MailSession?>(null) }
    var freshSession by remember { mutableStateOf(false) }
    var trouble by remember { mutableStateOf<MailTrouble?>(null) }
    var chosenAccount by remember { mutableStateOf<String?>(null) }
    var window by remember { mutableStateOf<MailWindow?>(null) }
    var chosenFolder by remember { mutableStateOf<String?>(null) }
    var openId by remember { mutableStateOf<String?>(null) }
    var note by remember { mutableStateOf<String?>(null) }
    // The loop below is asking or reading now; while it does, a recovery pass starts nothing (the trouble said stays until the answer).
    var reading by remember { mutableStateOf(false) }
    // The next start of the loop is a recovery pass's, not the person's.
    var byItself by remember { mutableStateOf(false) }

    fun clear() {
        session = null
        window = null
        openId = null
        trouble = null
    }

    // Every opened attachment goes when Mail goes (Back, the frame at lock or sign-out).
    DisposableEffect(Unit) { onDispose { DriveOpen.sweep(context) } }

    // Back in front (the owner, 24 Dec 2026): only the look at the gate, on this thread, so the mail goes before it is drawn
    // again. The loop below is left alone: starting it again would read mail, or stop a reading under way.
    var returned by remember { mutableIntStateOf(0) }
    fun look() {
        val now = if (gate == MailGate.RUN) current.gate() else return
        if (now != MailGate.RUN) {
            gate = now
            clear()
        }
    }
    OnReturn {
        look()
        returned++
    }
    // The loop's wait goes on where it stood when the phone fell asleep: a limit that ends sooner is waited for here.
    LaunchedEffect(returned) {
        while (returned > 0) {
            val left = withContext(Dispatchers.IO) { current.hiddenIn() }
            look() // after the question: a limit that ended just before it answers "nothing to wait for"
            if (left > MAIL_RECHECK_MS) break
            delay(left.coerceAtLeast(MIN_WAKE_MS))
        }
    }

    LaunchedEffect(here.version, tick, chosenAccount, link.signingIn) {
        // b80 (cleanup 3.50 b): the repeat every minute is a background read (lane 3, core `Lanes` L11): at most two at
        // once, none during the busy hold (the list on screen stays and is read again at the next minute). Opening Mail,
        // an alert and another mailbox are the person's reads (lane 2), as before. The gate is asked again once the place
        // is there: a repeat that waited never goes out after the lock or the offline limit (review of 18a9ea72).
        // The reading after a recovery pass is such a background read too: it waits while the phone is busy.
        var auto = byItself
        byItself = false
        fun <T> lane(held: T, read: () -> T): T = if (auto) APP_LANES.slot({ held }) { if (current.gate() == MailGate.RUN) read() else held } else read()
        while (true) {
            // Not put back when this loop is stopped: the one that takes its place says yes at once, and a late no would be wrong.
            reading = true
            // How long until the offline limit, as asked just before the gate that follows the reading.
            var before = Long.MAX_VALUE
            val now = withContext(Dispatchers.IO) { current.gate() }
            gate = now
            if (now != MailGate.RUN) {
                // Said until Mail is left: signing in again would open no mailbox either.
                val noMailbox = trouble.takeIf { it == MailTrouble.NO_MAILBOX }
                clear()
                trouble = noMailbox
                // What the last mail sign-in ended with, said once (cleanup 2.88 f).
                link.note?.let { note = it.sentence; link.note = null }
            } else {
                note = null
                // The gate first, always: only then is the kept copy read (and only the gate's RUN shows it).
                val got = withContext(Dispatchers.IO) { lane(MailResult.ReadAgain) { link.session(current.mailboxes, fresh = freshSession) } }
                when (got) {
                    is MailResult.Got -> {
                        freshSession = false
                        session = got.value
                        val account = got.value.accounts.firstOrNull { it.id == chosenAccount } ?: got.value.accounts.first()
                        if (window?.account != account.id) window = withContext(Dispatchers.IO) { link.kept(account.id) }
                        when (val read = withContext(Dispatchers.IO) { lane(MailResult.ReadAgain) { link.refresh(got.value, account.id) } }) {
                            is MailResult.Got -> {
                                window = read.value
                                trouble = null
                                if (read.sessionChanged) freshSession = true
                            }
                            is MailResult.Failed -> {
                                trouble = read.why
                                if (read.why == MailTrouble.BOX_GONE) {
                                    window = null
                                    freshSession = true // the kept session still lists it: the mail server is asked what is open now
                                }
                            }
                            MailResult.ReadAgain -> Unit
                        }
                    }
                    is MailResult.Failed -> {
                        trouble = got.why
                        // A session not read: what was kept is shown only for a lost connection (the gate said RUN).
                        if (got.why !in setOf(MailTrouble.NO_CONNECTION, MailTrouble.LATE, MailTrouble.FAILED)) window = null
                        else if (window == null) window = withContext(Dispatchers.IO) { chosenAccount?.let { link.kept(it) } }
                    }
                    MailResult.ReadAgain -> Unit
                }
                // The mail sign-in ended on the way (a refused renewal, another person's): the gate says so now.
                // How long until the limit is asked before this gate and after it: a limit that ends in between answers
                // "nothing to wait for" the second time, and the list then stayed for the whole minute (the owner, 23 Dec 2026).
                val after = withContext(Dispatchers.IO) {
                    before = current.hiddenIn()
                    current.gate()
                }
                if (after != MailGate.RUN) {
                    gate = after
                    val why = trouble
                    clear()
                    trouble = why
                }
            }
            reading = false
            // The next look at the gate: in a minute, or when the offline limit ends if that comes first.
            delay(minOf(MAIL_RECHECK_MS, before, withContext(Dispatchers.IO) { current.hiddenIn() }).coerceAtLeast(MIN_WAKE_MS))
            auto = true
        }
    }
    // Hidden by the offline limit: the app asks the server again at the recovery's passes, and this place looks after each.
    AutoRecover(gate == MailGate.OFFLINE_TOO_LONG) { tick++ }
    // The last reading failed for a reason that passes: read again at the recovery's passes, the gate first as always.
    AutoRecover(gate == MailGate.RUN && !reading && trouble in setOf(MailTrouble.NO_CONNECTION, MailTrouble.LATE, MailTrouble.FAILED)) {
        byItself = true
        tick++
    }
    // An alert for one mail opens it once the list is there.
    LaunchedEffect(asked, session != null) {
        if (asked != null && session != null) {
            openId = asked
            onOpened()
        }
    }

    Column(Modifier.fillMaxSize()) {
        when (val g = gate) {
            null -> Page(onLeave) { Status(StatusKind.WAIT, "Loading…") }
            MailGate.RUN -> {
                val s = session
                val w = window
                if (s == null && w == null) {
                    Page(onLeave) {
                        Title("Mail")
                        trouble?.let { Notice(StatusKind.WARN, it.sentence) } ?: Status(StatusKind.WAIT, "Loading…")
                        if (trouble != null) ReadAgain(null, { tick++ })
                    }
                } else {
                    Reading(
                        s, w, trouble, company, openId, chosenFolder, maxSide,
                        onLeave = onLeave, onAccount = { chosenAccount = it; chosenFolder = null; openId = null; window = null },
                        onFolder = { chosenFolder = it; openId = null }, onOpen = { openId = it }, onClose = { openId = null },
                        onAgain = { tick++ }, onLink = { here.open(it) }, link = link, metered = metered, room = room,
                    )
                }
            }
            MailGate.SIGN_IN, MailGate.ENDED -> Page(onLeave) {
                Title("Mail")
                g.sentence?.let { Notice(StatusKind.WARN, it) }
                trouble?.takeIf { it.sentence != g.sentence }?.let { Notice(StatusKind.WARN, it.sentence) }
                note?.let { Notice(StatusKind.WARN, it) }
                if (trouble != MailTrouble.NO_MAILBOX) MainButton(SIGN_IN_TO_MAIL, {
                    note = null
                    link.signIn(here.walk) { tick++ }
                }, enabled = !link.signingIn)
            }
            else -> Page(onLeave) {
                Title("Mail")
                g.sentence?.let { Notice(StatusKind.WARN, it) }
            }
        }
    }
}

@Composable
private fun Title(text: String) = Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)

@Composable
private fun Page(onLeave: (() -> Unit)?, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (onLeave != null) TopBar(onBack = onLeave)
        content()
    }
}

/** The list and one mail: side by side from 840 dp (40 / 60), else one after the other. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Reading(
    session: MailSession?,
    window: MailWindow?,
    trouble: MailTrouble?,
    company: Set<String>,
    openId: String?,
    chosenFolder: String?,
    maxSide: Int,
    onLeave: () -> Unit,
    onAccount: (String) -> Unit,
    onFolder: (String) -> Unit,
    onOpen: (String) -> Unit,
    onClose: () -> Unit,
    onAgain: () -> Unit,
    onLink: (String) -> Unit,
    link: MailLink,
    metered: () -> Boolean,
    room: (File) -> Long,
) {
    val now = LocalDateTime.now()
    val folder = window?.folders?.firstOrNull { it.id == chosenFolder } ?: window?.let(Jmap::firstFolder)
    val mails = if (window != null && folder != null) Jmap.inFolder(window, folder.id) else emptyList()
    val account = window?.account

    @Composable
    fun list(modifier: Modifier, back: (() -> Unit)?) = Page(back, modifier) {
        Title("Mail")
        ReadAgain(null, onAgain)
        if (trouble != null) {
            Notice(StatusKind.WARN, trouble.sentence)
            if (window != null) Text(KEPT_MAIL, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
        val accounts = session?.accounts.orEmpty()
        if (accounts.size > 1) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (a in accounts) ChoiceChip(a.name, a.id == account, { if (a.id != account) onAccount(a.id) })
        }
        if (window != null && window.folders.size > 1) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            for (f in window.folders) ChoiceChip(folderName(f.role, f.name) + if (f.unread > 0) " (${f.unread} new)" else "", f.id == folder?.id, { onFolder(f.id) })
        }
        when {
            window == null -> Status(StatusKind.WAIT, "Loading…")
            folder == null || mails.isEmpty() -> Text("Nothing in ${folder?.let { folderName(it.role, it.name) } ?: "this mailbox"}.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
            else -> for (mail in mails) MailRow(mail, company, now, mail.id == openId) { onOpen(mail.id) }
        }
    }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val opened = openId?.takeIf { session != null && account != null }
        when {
            wide -> Row(Modifier.fillMaxSize()) {
                list(Modifier.weight(0.4f).fillMaxSize(), onLeave)
                Box(Modifier.weight(0.6f).fillMaxSize()) {
                    if (opened != null) key(opened) { OneMail(link, session!!, account!!, opened, company, now, maxSide, null, onLink, metered, room) }
                    else Page(null) { Text("Choose a mail on the left.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted) }
                }
            }
            opened != null -> {
                BackHandler(onBack = onClose)
                key(opened) { OneMail(link, session!!, account!!, opened, company, now, maxSide, onClose, onLink, metered, room) }
            }
            else -> list(Modifier.fillMaxSize(), onLeave)
        }
    }
}

@Composable
private fun MailRow(mail: MailItem, company: Set<String>, now: LocalDateTime, selected: Boolean, onOpen: () -> Unit) {
    val from = mail.from.firstOrNull()
    val outside = from == null || Mails.outside(from.address, company)
    // What a pill cannot carry is said in words in the line, so nothing depends on colour.
    val flags = listOfNotNull("Outside".takeIf { outside && !mail.seen }, "Attachment".takeIf { mail.hasAttachment })
    RowCard(
        R.drawable.ic_mail,
        from?.name ?: "No sender",
        (flags + Format.dateTime(local(mail.receivedAt), now) + mail.subject.ifBlank { "No subject" }).joinToString(" · ") +
            if (mail.preview.isBlank()) "" else "\n" + Mails.firstLine(mail.preview),
        pill = when {
            !mail.seen -> StatusKind.INFO to "New"
            outside -> StatusKind.WARN to "Outside"
            else -> null
        },
        selected = selected,
        onClick = onOpen,
    )
}

/** One mail, read when opened and never kept; its attachments fetched only on a tap. */
@Composable
private fun OneMail(link: MailLink, session: MailSession, account: String, id: String, company: Set<String>, now: LocalDateTime, maxSide: Int, onClose: (() -> Unit)?, onLink: (String) -> Unit, metered: () -> Boolean, room: (File) -> Long) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var got by remember(id) { mutableStateOf<MailResult<OpenedMail>?>(null) }
    // J36 (R24): each text part's own file, once "Show the rest" fetched them: in their private folders only while this
    // mail is shown (read a page at a time, never whole in memory); deleted when it goes, and swept at every lock.
    var rest by remember(id) { mutableStateOf<MailResult<List<Pair<TextPart, File>>>?>(null) }
    // The files of the value this effect was made for (read at disposal, the state would already hold the next one).
    val held = (rest as? MailResult.Got)?.value
    DisposableEffect(held) { onDispose { held?.forEach { it.second.parentFile?.deleteRecursively() } } }
    var restAsked by remember(id) { mutableStateOf(false) }
    var restAsking by remember(id) { mutableStateOf(false) }
    var restTry by remember(id) { mutableIntStateOf(0) }
    var asking by remember(id) { mutableStateOf<MailAttachment?>(null) }
    var again by remember(id) { mutableIntStateOf(0) }
    var shown by remember(id) { mutableStateOf<Pair<File, MailAttachment>?>(null) }
    var fileNote by remember(id) { mutableStateOf<String?>(null) }
    var getting by remember(id) { mutableStateOf(false) }
    LaunchedEffect(id, again) {
        got = null
        got = withContext(Dispatchers.IO) { link.open(session, account, id) }
    }
    LaunchedEffect(id, restAsked, restTry, got) {
        val mail = (got as? MailResult.Got)?.value
        if (!restAsked || mail == null) return@LaunchedEffect
        rest = null
        val files = mutableListOf<Pair<TextPart, File>>()
        try {
            rest = withContext<MailResult<List<Pair<TextPart, File>>>>(Dispatchers.IO) {
                val root = DriveOpen.root(context).apply { mkdirs() }
                for (part in mail.parts) {
                    ensureActive() // Back or another mail: no further part is fetched
                    // A full phone is said as such, before and after a write failed (never "no connection").
                    if (room(root) < part.size) return@withContext MailResult.Failed(MailTrouble.NO_ROOM)
                    when (val one = link.restFile(session, account, part, root)) {
                        is MailResult.Got -> files += part to one.value
                        is MailResult.Failed -> return@withContext if (one.why == MailTrouble.NO_CONNECTION && room(root) < part.size) MailResult.Failed(MailTrouble.NO_ROOM) else one
                        MailResult.ReadAgain -> return@withContext MailResult.ReadAgain
                    }
                }
                MailResult.Got(files.toList())
            }
        } finally {
            // Left meanwhile, or one part failed: nothing of it stays.
            if (rest !is MailResult.Got) files.forEach { it.second.parentFile?.deleteRecursively() }
        }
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
            Title(file.first.name)
            Box(Modifier.fillMaxWidth().weight(1f)) { InsideView(file.first, Jmap.view(file.second), maxSide = maxSide, charset = Jmap.charset(file.second.charset)) }
            OutlineButton("Close", close)
        }
        return
    }

    fun fetch(attachment: MailAttachment) {
        fileNote = null
        getting = true
        scope.launch {
            // A file that comes after Back or another mail was chosen (this scope ended meanwhile) never stays.
            var came: File? = null
            val result = try {
                withContext(Dispatchers.IO) {
                    link.file(session, account, attachment, DriveOpen.root(context)).also {
                        came = (it as? MailResult.Got)?.value
                        // Checked here, on the thread that fetched it, whether or not the screen's side ever resumes.
                        if (!isActive) came?.parentFile?.deleteRecursively()
                    }
                }.also { ensureActive() }
            } catch (e: kotlinx.coroutines.CancellationException) {
                came?.parentFile?.deleteRecursively()
                throw e
            }
            getting = false
            when (result) {
                is MailResult.Got -> shown = result.value to attachment
                is MailResult.Failed -> fileNote = result.why.sentence
                MailResult.ReadAgain -> Unit
            }
        }
    }

    Page(onClose) {
        when (val read = got) {
            null -> Status(StatusKind.WAIT, "Loading…")
            is MailResult.Failed -> {
                Notice(StatusKind.WARN, read.why.sentence)
                if (read.why != MailTrouble.GONE) ReadAgain(null, { again++ })
            }
            MailResult.ReadAgain -> Unit
            is MailResult.Got -> {
                val mail = read.value
                Title(mail.subject.ifBlank { "No subject" })
                Panel {
                    val from = mail.from.firstOrNull()
                    Text(from?.let { "${it.name} <${it.address}>" } ?: "No sender", style = MaterialTheme.typography.titleMedium)
                    if (from == null || Mails.outside(from.address, company)) {
                        Pill(StatusKind.WARN, "Outside")
                        Text("This sender is not in the company. Be careful with links and attachments.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                    }
                    val copies = if (mail.cc.isEmpty()) "" else " · Copy: ${names(mail.cc)}"
                    Text("To: ${names(mail.to)}$copies · ${Format.dateTime(local(mail.receivedAt), now)}", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                    val files = (rest as? MailResult.Got)?.value
                    // Links are taken from the text as opened (its first 64 KB).
                    val text = mail.parts.joinToString("\n\n") { it.text }
                    if (files != null) {
                        // A long mail a page at a time (J36), part after part: the next part once this one has ended.
                        var upTo by remember(files) { mutableIntStateOf(0) }
                        for ((i, one) in files.withIndex()) if (i <= upTo) key(i) { RestPart(one.first, one.second) { if (upTo == i) upTo = i + 1 } }
                    } else Text(text.ifBlank { "This mail has no text." }, style = MaterialTheme.typography.bodyLarge)
                    if (mail.cut && files == null) when (val r = rest) {
                        null -> if (restAsked) Status(StatusKind.WAIT, "Getting the rest of the mail.")
                        else OutlineButton("Show the rest", { if (DriveFiles.askOnData(Jmap.restBytes(mail.parts), metered())) restAsking = true else restAsked = true })
                        // Try again only where it can help; a limit or an unreadable answer is said plainly.
                        is MailResult.Failed -> if (Jmap.againHelps(r.why)) ActionMessage(StatusKind.BAD, r.why.sentence, "Try again", onAct = { rest = null; restTry++ })
                        else Notice(StatusKind.WARN, r.why.sentence)
                        else -> Unit
                    }
                    for (attachment in mail.attachments) {
                        val why = Jmap.notFetched(attachment)
                        val size = DriveFiles.size(attachment.size)
                        if (why != null) RowCard(R.drawable.ic_clip, attachment.name, "$size · ${why.sentence}")
                        else RowCard(R.drawable.ic_clip, attachment.name, "$size · Tap to open it in the app.", onClick = {
                            if (!getting) if (DriveFiles.askOnData(attachment.size, metered())) asking = attachment else fetch(attachment)
                        })
                    }
                    if (getting) Status(StatusKind.WAIT, "Getting the file.")
                    fileNote?.let { Notice(StatusKind.WARN, it) }
                    MailLinks(text, onLink)
                }
            }
        }
    }
    if (restAsking) (got as? MailResult.Got)?.value?.let { mail ->
        AppAlertDialog(
            onDismissRequest = { restAsking = false },
            text = { Text(DriveFiles.dataQuestion(Jmap.restBytes(mail.parts)), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
            confirmButton = { SmallAction("Open now", { restAsking = false; restAsked = true }) },
            dismissButton = { SmallAction("Cancel", { restAsking = false }) },
        )
    }
    asking?.let { attachment ->
        AppAlertDialog(
            onDismissRequest = { asking = null },
            text = { Text(DriveFiles.dataQuestion(attachment.size), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
            confirmButton = { SmallAction("Open now", { asking = null; fetch(attachment) }) },
            dismissButton = { SmallAction("Cancel", { asking = null }) },
        )
    }
}

/**
 * One text part of a long mail from its file (J36): plain text a page at a time in its charset; HTML made plain text
 * from its first [Jmap.HTML_CAP] bytes, then [Jmap.HTML_CUT] when it was longer. [onEnd]: its last page is shown.
 */
@Composable
private fun RestPart(part: TextPart, file: File, onEnd: () -> Unit) {
    if (!part.html) return TextPages(file, Jmap.charset(part.charset), onEnd)
    val html by produceState<Pair<String?, Boolean>?>(null, file) { value = withContext(Dispatchers.IO) { htmlOf(file, part.charset) } }
    var ended by remember(file) { mutableStateOf(false) }
    when (val h = html) {
        null -> Status(StatusKind.WAIT, "Loading…")
        else -> {
            val text = h.first ?: return RefusalNotice(DriveFiles.CANNOT_SHOW)
            TextPages(file, { ended = true; onEnd() }) { n ->
                val end = DriveFiles.shownUpTo(text, n + 1)
                text.substring(DriveFiles.shownUpTo(text, n), end) to (end < text.length)
            }
            if (ended && h.second) Notice(StatusKind.INFO, Jmap.HTML_CUT)
        }
    }
}

/** The plain text of an HTML part's first [Jmap.HTML_CAP] bytes and whether it was longer; null text: it cannot be read. */
private fun htmlOf(file: File, charset: String?): Pair<String?, Boolean> = try {
    file.inputStream().use { input ->
        val bytes = ByteArray(minOf(file.length(), Jmap.HTML_CAP.toLong()).toInt())
        var have = 0
        while (have < bytes.size) {
            val n = input.read(bytes, have, bytes.size - have)
            if (n < 0) break
            have += n
        }
        Jmap.htmlText(bytes.copyOf(have), charset) to (file.length() > Jmap.HTML_CAP)
    }
} catch (e: java.io.IOException) {
    null to false
}
