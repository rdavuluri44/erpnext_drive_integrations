package com.example.erp.app

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.ConnectivityManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.example.erp.core.DriveDetails
import com.example.erp.core.DriveEntry
import com.example.erp.core.DriveFiles
import com.example.erp.core.DriveGot
import com.example.erp.core.DriveLink
import com.example.erp.core.DriveProject
import com.example.erp.core.DriveView
import com.example.erp.core.Format
import com.example.erp.core.LinkState
import com.example.erp.core.Outcome
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Requests
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.io.File
import java.security.MessageDigest
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** One file's bytes from the server into [part] (in a real build [Account.fetch]); [seen] gets its SHA-256 and length headers. */
fun interface FileFetch {
    fun fetch(method: String, args: Map<String, String?>, part: File, size: Long, progress: (Long) -> Unit, seen: (String?, Long) -> Unit): Fetched
}

/**
 * Project files through the ERP (core `DriveFiles`, its path table; the owner's `file_links` at ad5f1c32): [reader] for
 * `places`, a folder, `details` and `mine` (GET), [writer] for `make` and `revoke` through the one [Saver], each with
 * one request ID kept for Try again; [fetcher] for the file itself, into a random folder under [root]. Every function
 * blocks: call it off the main thread. Nothing read is kept beyond the screen that shows it.
 */
class ServerFiles(private val reader: Transport, writer: Transport, tracer: Tracer, private val fetcher: FileFetch, private val root: File) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    private fun read(method: String, args: Map<String, String?>) = reader.call(method, args, UUID.randomUUID().toString())

    fun places(): DriveGot<List<DriveProject>> = DriveFiles.read(read(DriveFiles.PLACES, emptyMap())) { DriveFiles.places(ServerAttendance.nested(it["projects"])) }

    fun folder(project: String, path: String): DriveGot<List<DriveEntry>> =
        DriveFiles.read(read(DriveFiles.FOLDER, mapOf("project" to project, "path" to path))) { DriveFiles.entries(ServerAttendance.nested(it["value"])) }

    fun details(project: String, path: String): DriveGot<DriveDetails> = DriveFiles.read(read(DriveFiles.DETAILS, mapOf("project" to project, "path" to path)), DriveFiles::details)

    /**
     * DF5, DF6: the file, whole and checked (its length and the SHA-256 the server sent) before anything shows it;
     * otherwise its folder is deleted at once. Never asked for a file `details` called too large.
     */
    fun fetch(file: DriveDetails, progress: (Long) -> Unit = {}): DriveGot<File> {
        if (file.tooLarge) return DriveGot.No(DriveFiles.TOO_BIG, again = false)
        val folder = DriveOpen.folder(root)
        val part = File(folder, DriveFiles.cleanName(file.name))
        var sha: String? = null
        var length = -1L
        val got = fetcher.fetch(DriveFiles.FETCH, mapOf("project" to file.project, "path" to file.path), part, file.size, progress) { s, l -> sha = s; length = l }
        val result = when (got) {
            // The folder swept meanwhile (a lock, leaving Files): the file is gone, never a crash.
            Fetched.Whole -> when (val digest = sha256(part)) {
                null -> DriveGot.No(DriveFiles.LOST)
                else -> if (DriveFiles.sameFile(sha, file.size, digest, length)) DriveGot.Yes(part) else DriveGot.No(DriveFiles.DAMAGED)
            }
            Fetched.Damaged, Fetched.RangeRefused -> DriveGot.No(DriveFiles.DAMAGED)
            // The server's length was shorter than the file's: other bytes than `details` described.
            is Fetched.Lost -> DriveGot.No(if (got.reason == "cut short") DriveFiles.DAMAGED else DriveFiles.LOST)
            is Fetched.Refused -> DriveFiles.refused(got.status, got.code, null)
            // DF21: not safe (or the phone's date wrong); the part goes with its folder like any other failure.
            is Fetched.Unsafe -> DriveGot.No(got.sentence)
        }
        if (result !is DriveGot.Yes) folder.deleteRecursively()
        return result
    }

    /** DF12: `make`, one request ID per request (the file, for whom, the mail), the same for every Try again. */
    fun make(file: DriveDetails, forWhom: String, email: String): DriveGot<DriveLink> {
        val key = listOf("make", file.project, file.path, forWhom.trim(), email.trim()).joinToString("\u0000")
        val id = DriveIds.of(key)
        val result = saver.save(id, "Make a link", DriveFiles.MAKE, DriveFiles.makeArgs(file.project, file.path, forWhom, email, id))
        return written(key, result, codes.take(id)) { DriveFiles.link(it) }
    }

    /** DF18: `revoke`, with its own request ID. */
    fun revoke(link: String): DriveGot<Unit> {
        val key = "revoke\u0000$link"
        val id = DriveIds.of(key)
        val result = saver.save(id, "Withdraw a link", DriveFiles.REVOKE, mapOf("link" to link, "request_id" to id))
        return written(key, result, codes.take(id)) { fields -> Unit.takeIf { fields["state"] == LinkState.REVOKED.wire } }
    }

    /** `mine`: 30 links a page, newest first. */
    fun mine(start: Int): DriveGot<Pair<List<DriveLink>, Boolean>> =
        DriveFiles.read(read(DriveFiles.MINE, mapOf("start" to start.toString()))) { DriveFiles.mine(ServerAttendance.nested(it["links"]), it["more"]) }

    /** A write's answer; its request ID is forgotten once the answer is final (kept while it may still have been done). */
    private fun <T> written(key: String, result: SaveResult, code: String?, parse: (Map<String, String?>) -> T?): DriveGot<T> {
        val got: DriveGot<T> = when (result.outcome) {
            // Done: a damaged answer is read again with the same ID, which answers the first answer again.
            Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> parse(result.fields)?.let { DriveGot.Yes(it) } ?: DriveGot.No(DriveFiles.UNREADABLE)
            Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> DriveGot.No(result.sentence)
            Outcome.NOT_SIGNED_IN -> DriveGot.No(DriveFiles.SIGNED_OUT, again = false)
            Outcome.REFUSED, Outcome.NOT_ALLOWED -> DriveGot.No(DriveFiles.sentence(code) ?: result.sentence, again = code in RETRY, code = code)
        }
        if (got is DriveGot.Yes || (got is DriveGot.No && !got.again && got.sentence != DriveFiles.UNREADABLE) || Requests.newIdNeeded(code)) DriveIds.forget(key)
        return got
    }

    private companion object {
        val RETRY = setOf("drive_unavailable", "rate_limited", "in_progress")

        /** Null: the file could not be read (deleted by a sweep while it came). */
        fun sha256(file: File): String? {
            val digest = MessageDigest.getInstance("SHA-256")
            try {
                file.inputStream().use { input ->
                    val buffer = ByteArray(1 shl 16)
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        digest.update(buffer, 0, n)
                    }
                }
            } catch (e: java.io.IOException) {
                return null
            }
            return digest.digest().joinToString("") { "%02x".format(it) }
        }
    }
}

/** The request IDs of links not yet answered for good, in memory only; wiped at sign-out. */
internal object DriveIds {
    private val ids = HashMap<String, String>()

    @Synchronized
    fun of(key: String): String = ids.getOrPut(key) { UUID.randomUUID().toString() }

    @Synchronized
    fun forget(key: String) {
        ids.remove(key)
    }

    @Synchronized
    fun clear() = ids.clear()
}


/** Sign-out, and a different person signing in: the request IDs of links go, and every file opened (DF14). */
internal fun forgetServerFiles(context: android.content.Context) {
    DriveIds.clear()
    DriveOpen.sweep(context)
}

/** One page of Files: the places, a folder, a file, My links. */
private sealed interface FilesPage {
    data object Places : FilesPage
    data class Folder(val project: DriveProject, val path: String) : FilesPage
    data class OneFile(val project: DriveProject, val entry: DriveEntry) : FilesPage
    data object Links : FilesPage
}

/** A file being shown inside the app (DF9); its folder goes when it closes. */
private class OpenedFile(val file: File, val view: DriveView)

/** Whether the phone is on mobile data now; unknown counts as mobile data, so a big file is asked about (DF19). */
@Composable
internal fun rememberMetered(): () -> Boolean {
    val context = LocalContext.current
    return remember(context) { { context.getSystemService(ConnectivityManager::class.java)?.isActiveNetworkMetered ?: true } }
}

/**
 * Files (More, Work; module `drive`): the project folders of the person's own sites, read through the ERP; a file
 * opened inside the app (pictures, PDFs) or, if it is not marked private, in another app the person picks; links for
 * someone outside shared as text. Nothing is kept: every file opened is deleted when it closes, when Files is left,
 * at lock and at sign-out.
 *
 * @param maxSide the longest side a picture is drawn at (the photo setting x 2).
 * @param metered whether the phone is on mobile data now (DF19).
 */
@Composable
fun FilesScreen(server: ServerFiles, onLeave: () -> Unit, maxSide: Int, metered: () -> Boolean = rememberMetered()) {
    val context = LocalContext.current
    val pages = remember { mutableStateListOf<FilesPage>(FilesPage.Places) }
    // A file left behind by a page that went (Back during a download) never stays: leaving Files deletes them all.
    DisposableEffect(Unit) { onDispose { DriveOpen.sweep(context) } }
    // Who may not make links (DF13): known from the server's refusal; the button goes for this visit.
    var noLinks by remember { mutableStateOf(false) }
    val back: () -> Unit = { if (pages.size > 1) pages.removeAt(pages.lastIndex) else onLeave() }
    // First, so a page's own Back (an open picture or PDF) comes before it.
    BackHandler(onBack = back)
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val page = pages.last()
        val folder = pages.getOrNull(pages.lastIndex - 1) as? FilesPage.Folder
        // A tablet from 840 dp: the folder on the left (40 %), the file on the right (60 %); another file replaces it.
        if (maxWidth >= 840.dp && page is FilesPage.OneFile && folder != null) Row(Modifier.fillMaxSize()) {
            Box(Modifier.weight(0.4f)) {
                FolderPage(server, folder, back) { next -> if (next is FilesPage.OneFile) pages[pages.lastIndex] = next else pages += next }
            }
            Box(Modifier.weight(0.6f)) { key(page) { FilePage(server, page, back, maxSide, metered, noLinks) { noLinks = true } } }
        } else when (page) {
            FilesPage.Places -> PlacesPage(server, back, open = { pages += it }, links = { pages += FilesPage.Links })
            is FilesPage.Folder -> key(page) { FolderPage(server, page, back) { pages += it } }
            is FilesPage.OneFile -> key(page) { FilePage(server, page, back, maxSide, metered, noLinks) { noLinks = true } }
            FilesPage.Links -> LinksPage(server, back)
        }
    }
}

/** One page of Files, scrolling, as wide as a phone on a tablet. */
@Composable
private fun Scrolling(content: @Composable () -> Unit) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) { content() }
    }
}

/** A reading's sentence: Try again where it can help, else the refusal. */
@Composable
private fun Missing(no: DriveGot.No, again: () -> Unit) {
    if (no.again) ActionMessage(if (no.sentence == DriveFiles.OFFLINE) StatusKind.NONE else StatusKind.BAD, no.sentence, "Try again", onAct = again)
    else RefusalNotice(no.sentence)
}

@Composable
private fun Heading(text: String) = Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)

@Composable
private fun PlacesPage(server: ServerFiles, back: () -> Unit, open: (FilesPage) -> Unit, links: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    var got by remember { mutableStateOf<DriveGot<List<DriveProject>>?>(null) }
    LaunchedEffect(version) {
        got = null
        got = withContext(Dispatchers.IO) { server.places() }
    }
    Scrolling {
        TopBar(onBack = back)
        Heading("Files")
        Notice(StatusKind.INFO, DriveFiles.NOTHING_KEPT)
        when (val now = got) {
            null -> Status(StatusKind.WAIT, "Reading your project files.")
            is DriveGot.No -> Missing(now) { version++ }
            is DriveGot.Yes -> {
                if (now.value.isEmpty()) {
                    Notice(StatusKind.NONE, DriveFiles.NO_PROJECTS)
                    ReadAgain(null, { version++ })
                }
                for (project in now.value) {
                    SectionHeader(project.label)
                    if (!project.hasFiles || project.folders.isEmpty()) Notice(StatusKind.INFO, DriveFiles.NO_SPACE)
                    else GroupCard(rows = project.folders.map { folder -> { GroupRow(R.drawable.ic_folder, folder, "Your site's folder.") { open(FilesPage.Folder(project, folder)) } } })
                }
            }
        }
        SectionHeader("Links")
        GroupCard(rows = listOf { GroupRow(R.drawable.ic_link, "My links", "Links you made for people outside: open, ended or withdrawn.", onClick = links) })
    }
}

@Composable
private fun FolderPage(server: ServerFiles, page: FilesPage.Folder, back: () -> Unit, open: (FilesPage) -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    var got by remember(page) { mutableStateOf<DriveGot<List<DriveEntry>>?>(null) }
    LaunchedEffect(page, version) {
        got = null
        got = withContext(Dispatchers.IO) { server.folder(page.project.project, page.path) }
    }
    Scrolling {
        TopBar(onBack = back)
        Heading(page.path.substringAfterLast('/'))
        Text(page.project.label, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        when (val now = got) {
            null -> Status(StatusKind.WAIT, "Loading…")
            is DriveGot.No -> Missing(now) { version++ }
            is DriveGot.Yes -> if (now.value.isEmpty()) Notice(StatusKind.INFO, DriveFiles.EMPTY_FOLDER) else GroupCard(rows = now.value.map { entry ->
                {
                    if (entry.folder) GroupRow(R.drawable.ic_folder, entry.name, "Folder") { open(FilesPage.Folder(page.project, entry.path)) }
                    else GroupRow(R.drawable.ic_doc, entry.name, fileLine(entry.size, entry.modified)) { open(FilesPage.OneFile(page.project, entry)) }
                }
            })
        }
    }
}

/** "2.4 MB · Changed 5 Dec, 16:20" (the design's R9 file row). */
private fun fileLine(size: Long, modified: LocalDateTime?): String =
    DriveFiles.size(size) + (modified?.let { " · Changed " + Format.inSentence(it, LocalDateTime.now()) } ?: "")

@Composable
private fun FilePage(server: ServerFiles, page: FilesPage.OneFile, back: () -> Unit, maxSide: Int, metered: () -> Boolean, noLinks: Boolean, onNoLinks: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    // Taken when the page opens: a refusal on this page stays readable here; the next file has no Share.
    val linksAllowed = remember(page) { !noLinks }
    var version by remember { mutableIntStateOf(0) }
    var got by remember(page) { mutableStateOf<DriveGot<DriveDetails>?>(null) }
    // b78: counts the reads that came back, so a read equal to the one before (the same details) still starts the
    // fetch Try again asked for; keyed on [got] alone it was missed when the null between was never drawn.
    var reads by remember(page) { mutableIntStateOf(0) }
    LaunchedEffect(page, version) {
        got = null
        got = withContext(Dispatchers.IO) { server.details(page.project.project, page.entry.path) }
        reads++
    }
    var getting by remember { mutableStateOf<String?>(null) }
    // Try again after a failed fetch: the file's details are read again first (it may have changed), then it is fetched.
    var refetch by remember(page) { mutableStateOf(false) }
    var said by remember { mutableStateOf<DriveGot.No?>(null) }
    var asking by remember { mutableStateOf<DriveDetails?>(null) }
    var opened by remember { mutableStateOf<OpenedFile?>(null) }
    // DF14: the file shown goes when this page goes (Back, the frame at lock or sign-out).
    DisposableEffect(Unit) { onDispose { opened?.file?.parentFile?.deleteRecursively() } }
    // DF10: the file handed to another app, revoked and deleted when the person comes back from it.
    var handed by remember { mutableStateOf<Pair<android.net.Uri, File>?>(null) }
    val viewer = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        handed?.let { (uri, folder) ->
            context.revokeUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            folder.deleteRecursively()
        }
        handed = null
    }

    fun handOver(file: File, details: DriveDetails) {
        val folder = file.parentFile ?: return
        val uri = try {
            FileProvider.getUriForFile(context, DriveOpen.authority(context), file)
        } catch (e: IllegalArgumentException) {
            folder.deleteRecursively()
            said = DriveGot.No(DriveFiles.CANNOT_SHOW, again = false)
            return
        }
        // Read only, for this one opening; never write, never kept by the other app (no persistable grant).
        val view = Intent(Intent.ACTION_VIEW).setDataAndType(uri, DriveFiles.viewType(details.type)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        handed = uri to folder
        try {
            viewer.launch(Intent.createChooser(view, "Open with"))
        } catch (e: ActivityNotFoundException) {
            context.revokeUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            folder.deleteRecursively()
            handed = null
            said = DriveGot.No(DriveFiles.NO_APP, again = false)
        }
    }

    fun fetch(details: DriveDetails) {
        said = null
        getting = "Getting the file."
        scope.launch {
            var kept: File? = null
            try {
                val result = withContext(Dispatchers.IO) {
                    server.fetch(details) { done -> getting = "Getting the file: ${DriveFiles.size(done)} of ${DriveFiles.size(details.size)}." }.also { if (it is DriveGot.Yes) kept = it.value }
                }
                getting = null
                when (result) {
                    is DriveGot.No -> said = result
                    is DriveGot.Yes -> when (val view = DriveFiles.view(details)) {
                        DriveView.PICTURE, DriveView.PDF -> opened = OpenedFile(result.value, view)
                        DriveView.OTHER_APP -> handOver(result.value, details)
                        // Never fetched (no Open button); deleted all the same.
                        DriveView.COMPUTER_ONLY -> result.value.parentFile?.deleteRecursively()
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                // The page went while the file came: it never stays.
                kept?.parentFile?.deleteRecursively()
                throw e
            }
        }
    }

    LaunchedEffect(reads) {
        val details = (got as? DriveGot.Yes)?.value ?: return@LaunchedEffect
        if (!refetch) return@LaunchedEffect
        refetch = false
        if (details.tooLarge || DriveFiles.view(details) == DriveView.COMPUTER_ONLY) return@LaunchedEffect
        if (DriveFiles.askOnData(details.size, metered())) asking = details else fetch(details)
    }

    val shown = opened
    if (shown != null) {
        val close = {
            shown.file.parentFile?.deleteRecursively()
            opened = null
        }
        BackHandler(onBack = close)
        Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = close)
            Heading(shown.file.name)
            Box(Modifier.fillMaxWidth().weight(1f)) { InsideView(shown.file, pdf = shown.view == DriveView.PDF, maxSide = maxSide) }
            OutlineButton("Close", close)
        }
        return
    }

    Scrolling {
        TopBar(onBack = back)
        Heading(page.entry.name)
        when (val now = got) {
            null -> Status(StatusKind.WAIT, "Loading…")
            is DriveGot.No -> Missing(now) { version++ }
            is DriveGot.Yes -> {
                val details = now.value
                Text(fileLine(details.size, details.modified), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (details.sensitive) Status(StatusKind.INFO, DriveFiles.PRIVATE_NOTE)
                val view = DriveFiles.view(details)
                when {
                    details.tooLarge -> Notice(StatusKind.WARN, DriveFiles.TOO_BIG)
                    view == DriveView.COMPUTER_ONLY -> Notice(StatusKind.INFO, DriveFiles.COMPUTER_ONLY)
                    handed != null -> Status(StatusKind.WAIT, "The file is open in another app. It is deleted from this phone when you come back.")
                    getting != null -> Status(StatusKind.WAIT, getting.orEmpty())
                    else -> MainButton("Open", { if (DriveFiles.askOnData(details.size, metered())) asking = details else fetch(details) })
                }
                said?.let { if (it.again) ActionMessage(StatusKind.BAD, it.sentence, "Try again", onAct = { said = null; refetch = true; version++ }) else RefusalNotice(it.sentence) }
                if (linksAllowed) ShareLink(server, details, onNoLinks)
            }
        }
    }
    asking?.let { details ->
        AlertDialog(
            onDismissRequest = { asking = null },
            text = { Text(DriveFiles.dataQuestion(details.size), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
            confirmButton = { SmallAction("Open now", { asking = null; fetch(details) }) },
            dismissButton = { SmallAction("Cancel", { asking = null }) },
        )
    }
}

/** DF12, DF13: a link for someone outside, made once per request and sent as text only. */
@Composable
private fun ShareLink(server: ServerFiles, details: DriveDetails, onNoLinks: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var open by remember { mutableStateOf(false) }
    var forWhom by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    var answer by remember { mutableStateOf<DriveGot<DriveLink>?>(null) }
    var sendProblem by remember { mutableStateOf<String?>(null) }
    SectionHeader("Share a link")
    if (!open) return OutlineButton("Share a link", { open = true })
    val made = (answer as? DriveGot.Yes)?.value
    if (made != null) {
        Notice(StatusKind.OK, listOf("The link is made.", made.validText).filter { it.isNotEmpty() }.joinToString(" "))
        DriveFiles.shareText(made)?.let { text -> MainButton("Send the link", { sendProblem = sendText(context, text) }) } ?: RefusalNotice(DriveFiles.NOT_SHARED)
        sendProblem?.let { RefusalNotice(it) }
        return
    }
    Text("The person gets a link, never the file. Openings are recorded.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    OutlinedTextField(forWhom, { forWhom = it.take(140) }, Modifier.fillMaxWidth(), label = { Text("For whom") }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
    OutlinedTextField(email, { email = it.take(254) }, Modifier.fillMaxWidth(), label = { Text(if (details.sensitive) "Their mail address" else "Their mail address (if you want)") }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
    (answer as? DriveGot.No)?.let { RefusalNotice(it.sentence) }
    if (sending) Status(StatusKind.WAIT, "Sending. Wait for the answer.")
    else MainButton(if ((answer as? DriveGot.No)?.again == true) "Try again" else "Make the link", {
        sending = true
        scope.launch {
            try {
                val got = withContext(Dispatchers.IO) { server.make(details, forWhom, email) }
                answer = got
                if (got is DriveGot.No && got.code == "not_allowed") onNoLinks()
            } finally {
                sending = false
            }
        }
    })
}

/** The share sheet with text only (the file's name, the address, how long it is valid); never the file. Null: it opened. */
private fun sendText(context: android.content.Context, text: String): String? {
    val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
    return try {
        context.startActivity(Intent.createChooser(send, "Send the link"))
        null
    } catch (e: ActivityNotFoundException) {
        NO_SENDER
    }
}

private const val NO_SENDER = "No app on this phone can send the link."

private fun LinkState.kind() = when (this) {
    LinkState.OPEN -> StatusKind.OK
    LinkState.LOCKED -> StatusKind.WARN
    LinkState.ENDED, LinkState.REVOKED -> StatusKind.NONE
}

/** DF18: My links, newest first, 30 a page; an open one can be sent again or withdrawn (asked once). */
@Composable
private fun LinksPage(server: ServerFiles, back: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    val links = remember { mutableStateListOf<DriveLink>() }
    var more by remember { mutableStateOf(false) }
    var reading by remember { mutableStateOf(true) }
    var failed by remember { mutableStateOf<DriveGot.No?>(null) }
    var start by remember { mutableIntStateOf(0) }
    LaunchedEffect(version, start) {
        reading = true
        failed = null
        when (val got = withContext(Dispatchers.IO) { server.mine(start) }) {
            is DriveGot.Yes -> {
                if (start == 0) links.clear()
                links += got.value.first
                more = got.value.second
            }
            is DriveGot.No -> failed = got
        }
        reading = false
    }
    var withdrawing by remember { mutableStateOf<DriveLink?>(null) }
    var busy by remember { mutableStateOf<String?>(null) }
    val problems = remember { mutableStateOf(mapOf<String, String>()) }
    Scrolling {
        TopBar(onBack = back)
        Heading("My links")
        Text("Links you made for people outside. They end by themselves; you can withdraw an open one.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        if (!reading && failed == null && links.isEmpty()) Notice(StatusKind.NONE, DriveFiles.NO_LINKS)
        // DF23: links put in chat are not for people outside: their own short group below, never sent on from here.
        val outside = links.filter { !it.inside }
        val inChat = links.filter { it.inside }
        if (!reading && failed == null && outside.isEmpty() && inChat.isNotEmpty()) Notice(StatusKind.NONE, DriveFiles.NO_OUTSIDE_LINKS)
        for (link in outside) Panel {
            Text(link.fileName, style = MaterialTheme.typography.titleMedium)
            if (link.forWhom.isNotEmpty()) Text("For ${link.forWhom}", style = MaterialTheme.typography.bodyMedium)
            Pill(link.state.kind(), link.state.word)
            if (link.state == LinkState.OPEN && link.validText.isNotEmpty()) Text(link.validText, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            Text(DriveFiles.downloads(link), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            problems.value[link.link]?.let { RefusalNotice(it) }
            when {
                busy == link.link -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
                link.state == LinkState.OPEN -> {
                    DriveFiles.shareText(link)?.let { text -> SmallAction("Send the link", { sendText(context, text)?.let { problems.value += link.link to it } }) }
                    SmallAction("Withdraw", { withdrawing = link }, danger = true)
                }
            }
        }
        if (inChat.isNotEmpty()) {
            SectionHeader("Links in chat")
            Text("Links you put in a chat. They are not for people outside.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            for (link in inChat) Panel {
                Text(link.fileName, style = MaterialTheme.typography.titleMedium)
                Pill(link.state.kind(), link.state.word)
                Text(DriveFiles.downloads(link), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            }
        }
        when {
            reading -> Status(StatusKind.WAIT, "Reading your links.")
            failed != null -> failed?.let { Missing(it) { version++ } }
            more -> OutlineButton("Show more links", { start = links.size })
        }
    }
    withdrawing?.let { link ->
        AlertDialog(
            onDismissRequest = { withdrawing = null },
            text = { Text("Withdraw this link? Nobody can open the file with it after this. It cannot be undone.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
            confirmButton = {
                SmallAction("Withdraw", {
                    withdrawing = null
                    busy = link.link
                    scope.launch {
                        try {
                            when (val got = withContext(Dispatchers.IO) { server.revoke(link.link) }) {
                                is DriveGot.Yes -> {
                                    val at = links.indexOfFirst { it.link == link.link }
                                    if (at >= 0) links[at] = link.copy(state = LinkState.REVOKED, address = null)
                                    problems.value -= link.link
                                }
                                is DriveGot.No -> problems.value += link.link to got.sentence
                            }
                        } finally {
                            busy = null
                        }
                    }
                }, danger = true)
            },
            dismissButton = { SmallAction("Cancel", { withdrawing = null }) },
        )
    }
}
