package com.example.erp.app

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import com.example.erp.core.AppSettings
import com.example.erp.core.BackgroundSend
import com.example.erp.core.FinishedPage
import com.example.erp.core.LateSave
import com.example.erp.core.NewTask
import com.example.erp.core.Opened
import com.example.erp.core.Outbox
import com.example.erp.core.Pending
import com.example.erp.core.Recovery
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.TaskAction
import com.example.erp.core.TaskBook
import com.example.erp.core.TaskInput
import com.example.erp.core.TaskLists
import com.example.erp.core.TaskPerson
import com.example.erp.core.TaskResult
import com.example.erp.core.Tasks
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Tasks against the real server (`team_tasks.api`, #218 ead47fb; the rules, answers and path table in core `Tasks`):
 * [reader] for `mine`, `board`, `people` and `task` (GET), [writer] for `act` and `add`, each through the one [Saver]
 * with its trace and one request ID. Every function blocks: call it off the main thread. The screen's reads are kept for
 * reading offline (b34, core OfflineCopies); nothing else is kept beyond the screen that shows it.
 */
class ServerTasks(
    private val reader: Transport,
    writer: Transport,
    tracer: Tracer,
    /** L1 (core `Outbox`): a write without an answer is kept here as a late save and sent by itself; null: never kept. */
    private val outbox: OutboxStore? = null,
    /** `late_save_max_days` (B68). */
    private val lateDays: () -> Int = { AppSettings.DEFAULTS.lateSaveMaxDays },
    private val clock: () -> Long = System::currentTimeMillis,
) {
    // A refusal by the rules comes as HTTP 200 `ok: false`: read as a refusal before anything counts as saved (R78).
    private val codes = RefusalCodes(Tasks.okFirst(writer))
    private val saver = Saver(tracer, codes)

    /** One reading call and its fields, the lists and objects in them as plain values. */
    private fun read(method: String, args: Map<String, String?> = emptyMap()): Pair<Reply, Map<String, Any?>> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        val fields = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields.orEmpty()
        return reply to fields.mapValues { (name, value) -> if (name in Tasks.NESTED) ServerAttendance.nested(value) else value }
    }

    /**
     * `mine`, then `board` for supervisors and above, then `people`: the book, or null with why it cannot be read
     * (R85, `Tasks.unread`).
     */
    fun book(): Triple<TaskBook?, String, Boolean> {
        val replies = mutableListOf<Pair<Reply, Map<String, Any?>>>()
        fun take(method: String) = read(method).also { replies += it }.second
        val mine = take(Tasks.MINE)
        val leads = Tasks.level(mine)?.leads
        // ponytail: `board` has no limit or paging argument (#218 ead47fb); a board over HttpTransport's 1 MB answer cap is
        // unreadable (cleanup row). Use one when the owner adds it.
        val book = if (leads == null) null else Tasks.book(mine, if (leads) take(Tasks.BOARD) else null, take(Tasks.PEOPLE))
        if (book != null) return Triple(book, "", false)
        // b42 (R13): the third says whether a pass reads it again: no connection or a server failure, never a refusal.
        val bad = replies.firstOrNull { (reply, fields) -> reply !is Reply.Answer || reply.status !in 200..299 || fields["ok"] != "true" }?.first
        return Triple(null, Tasks.unread(replies), bad != null && Recovery.retries(bad))
    }

    /**
     * `mine` alone: the person's own lists and the server's day, which is all that the bar's number and Cockpit's
     * "Tasks Today" count (B51: overdue, due today, to confirm). Never `board` or `people`: the book it answers has no
     * team list and nobody to give a task to, so it is for counting only. Null: `mine` could not be read.
     */
    fun own(): TaskBook? = Tasks.book(read(Tasks.MINE).second, null, mapOf("ok" to "true", "people" to emptyList<Any?>()))

    /**
     * `finished` (R88): one page of the finished tasks, [scope] `mine` or `team`, from [start]; or null with why it cannot
     * be read and whether reading it again may help (as [book]).
     */
    fun finished(scope: String, start: Int): Triple<FinishedPage?, String, Boolean> {
        val (reply, fields) = read(Tasks.FINISHED, mapOf("scope" to scope, "start" to start.toString()))
        val page = Tasks.finished(fields)
        return if (page != null) Triple(page, "", false) else Triple(null, Tasks.unread(listOf(reply to fields)), Recovery.retries(reply))
    }

    /** `task`: the task's own page with its history and the actions allowed now (R86). */
    fun open(name: String): Opened = read(Tasks.TASK, mapOf("name" to name)).let { (reply, fields) -> Tasks.opened(reply, fields) }

    /**
     * `act`: one request ID per request (the same task, version, action and input), kept while the answer is missing,
     * so Try again is the same request and the server does it once (R80, R81).
     */
    fun act(name: String, revision: Int, action: TaskAction, input: TaskInput, names: Map<String, String>, own: Boolean = true, title: String? = null): TaskResult {
        val owner = WorkOwner(outbox)
        val key = Tasks.actKey(name, revision, action, input)
        // Kept already: the outbox sends it, never a second content under its ID (I3).
        if (outbox?.idOf(key) != null) return TaskResult.Lost(Outbox.KEPT, kept = true)
        val id = TaskIds.of(key)
        val args = Tasks.actArgs(name, revision, action, input, id)
        val signed = take(key)
        val result = saver.save(id, action.label, Tasks.ACT, args)
        val nested = ServerAttendance.nested(result.fields["task"])
        val answer = Tasks.fileRefused(Tasks.written(result, codes.take(id), nested) { Tasks.saved(action, it, names + it?.names.orEmpty()) }, input)
        return owner.ifStill {
            val late = if (Outbox.keeps(Tasks.ACT, action.wire, own)) later(answer, Tasks.ACT, id, args, "${action.label}: ${title ?: name}", Outbox.taskDoc(name), key, own, result.paused, signed) else answer
            late.also { if (!keeps(it)) TaskIds.forget(key) }
        }
    }

    /** `add`: the task's own request ID, the same for every try of it (the draft keeps it). */
    fun add(task: NewTask, names: Map<String, String>): TaskResult {
        val owner = WorkOwner(outbox)
        val key = "add|${task.requestId}"
        if (outbox?.idOf(key) != null) return TaskResult.Lost(Outbox.KEPT, kept = true)
        val args = Tasks.addArgs(task)
        val signed = take(key)
        val result = saver.save(task.requestId, "Add a task", Tasks.ADD, args)
        val answer = Tasks.written(result, codes.take(task.requestId), null) { Tasks.added(task, names) }
        return owner.ifStill {
            later(answer, Tasks.ADD, task.requestId, args, "New task: ${task.title}", Outbox.taskDoc("new|${task.requestId}"), key, paused = result.paused, signed = signed)
        }
    }

    /**
     * b97: what the fingerprint of an `act` signs as its late document (BG-S6), before it is sent: the late copy's exact
     * arguments with `made_at` (now) and `clock_offset_s`. Null where it would never be kept (`Outbox.keeps`), is kept
     * already, or cannot be stamped (no outbox, server time or person): then the plain question, and nothing signed.
     */
    fun planAct(name: String, revision: Int, action: TaskAction, input: TaskInput, own: Boolean): LatePlan? {
        if (!Outbox.keeps(Tasks.ACT, action.wire, own)) return null
        val kind = BackgroundSend.late(Tasks.ACT, action.wire) ?: return null
        val key = Tasks.actKey(name, revision, action, input)
        if (outbox?.idOf(key) != null) return null
        return plan(kind, key, Tasks.actArgs(name, revision, action, input, TaskIds.of(key)))
    }

    /** b97: as [planAct], for `add`. */
    fun planAdd(task: NewTask): LatePlan? {
        val key = "add|${task.requestId}"
        if (outbox?.idOf(key) != null) return null
        return plan(LateSave.TASK_ADD, key, Tasks.addArgs(task))
    }

    private fun plan(kind: LateSave, key: String, args: Map<String, String?>): LatePlan? {
        val box = outbox ?: return null
        if (box.unreadable) return null
        val offset = box.checked(Outbox.TASK_CLOCK_RESTARTED, Outbox.TASK_CLOCK_CHANGED, Outbox.TASK_CLOCK_RESTARTED).offsetS ?: return null
        val me = box.user() ?: return null
        val made = clock()
        val late = stamped(args, made, offset)
        val document = BackgroundSend.lateSigned(kind, late, me) ?: return null
        return LatePlan(kind, key, args, late, made, offset, me, document)
    }

    /**
     * b97: the late signature of [plan], made by the save's one fingerprint, held in memory for that save only (taken by
     * the next `act` or `add` of its key, whatever its answer). Never logged.
     */
    fun hold(plan: LatePlan, signature: ByteArray) = synchronized(held) { held[plan.key] = plan to signature }

    private fun take(key: String): Pair<LatePlan, ByteArray>? = synchronized(held) { held.remove(key) }

    private val held = HashMap<String, Pair<LatePlan, ByteArray>>()

    /**
     * L1: no answer (no signal, or lost on the way): kept in the outbox as a late save, with when it was made and the
     * last start answer's clock offset, so it is sent by itself and the server counts it at the time it was made.
     * Asked `request_status` first (`tried`): it may have arrived. Without an outbox, a server time or a sign-in: the
     * answer as it was (Try again).
     */
    /** [paused] (P216): the server does not take this app for now; kept the same way, and said so. */
    private fun later(answer: TaskResult, method: String, id: String, args: Map<String, String?>, what: String, doc: String, key: String, own: Boolean = true, paused: Boolean = false, signed: Pair<LatePlan, ByteArray>? = null): TaskResult {
        if (!keeps(answer)) return answer
        val box = outbox ?: return answer
        // Damaged and left as it is (never written over): said in its own words, not as a lost answer.
        if (box.unreadable) return TaskResult.Lost(Outbox.UNREADABLE)
        // The server time and the clock check from one reading (OB9). Without a server time yet: the answer as it was
        // (Try again). A phone clock changed or restarted since the last start answer would stamp `made_at` wrongly, so
        // nothing is kept and the person is told why.
        val check = box.checked(Outbox.TASK_CLOCK_RESTARTED, Outbox.TASK_CLOCK_CHANGED, Outbox.TASK_CLOCK_RESTARTED)
        if (check.noTime) return answer
        val offset = check.offsetS ?: return TaskResult.Lost(check.trouble ?: Outbox.TASK_CLOCK_RESTARTED)
        val me = box.user() ?: return answer
        // PP4: the phone's storage limit for waiting photos, said plainly; Try again sends the same request.
        if (args["photo"]?.let(box::photosFull) == true) return TaskResult.Lost(OutboxStore.PHOTOS_FULL)
        // b97: signed at the fingerprint (BG-S6): kept exactly as signed, with its two late fields, so the background job
        // may send it. Only while the same request, offset and person still hold; else kept as before, for the open app.
        val proof = signed?.takeIf { (plan, _) -> plan.args == args && plan.offset == offset && plan.user == me }
        val made = proof?.first?.made ?: clock()
        // I3's one accepted exception: the first try went now without a time; the late copy adds `made_at` and
        // `clock_offset_s` under the same ID, sent only after `request_status` said it never arrived (`tried`).
        val late = proof?.let { (plan, signature) -> plan.late + BackgroundSend.lateFields(plan.document, signature) }
            ?: stamped(args, made, offset)
        val item = Pending(id, method, late, what, doc, key, me, made, lateDays() * Outbox.ONE_DAY_MS, tried = true, own = own, offsetS = offset)
        return if (box.keep(item)) TaskResult.Lost(if (paused) Outbox.PAUSED_KEPT else Outbox.KEPT, kept = true) else answer
    }

    /** L1: a kept copy's arguments with when it was made: only ever for the outbox, never on a send made now. */
    private fun stamped(args: Map<String, String?>, made: Long, offset: Long) = args + Outbox.lateFields(made, ZoneId.systemDefault(), offset)

    /** I6: the task writes waiting on this phone. */
    fun waiting(): List<Pending> = outbox?.waiting.orEmpty().filter { it.method == Tasks.ADD || it.method == Tasks.ACT }

    /** The server's clock minus the phone's at the last start answer: "Send by" is said on the corrected time (I8). */
    fun clockOffsetS(): Long? = outbox?.clockOffsetS

    private fun keeps(result: TaskResult) = result is TaskResult.Lost || result == TaskResult.NoConnection
}

/**
 * b97: Tasks' one question for a write that may be kept to send later: its late document planned here (on the main
 * thread, before the question opens, so a page left meanwhile has no question left open) and signed with that one
 * fingerprint through [keys] (MainActivity's guard); signed: held for that write ([ServerTasks.hold]). Nothing to plan:
 * the plain question [sign]. [own]: whether the task is the person's own.
 */
internal fun lateSign(
    server: ServerTasks, keys: KeyQuestions, sign: (String, (Boolean, String?) -> Unit) -> Unit, own: (String) -> Boolean,
): (String, TaskSave, (Boolean, String?) -> Unit) -> Unit = { what, save, done ->
    val plan = when (save) {
        is TaskSave.Act -> server.planAct(save.name, save.revision, save.action, save.input, own(save.name))
        is TaskSave.Add -> server.planAdd(save.task)
    }
    if (plan == null) sign(what, done)
    else keys.late(what, plan.kind, plan.document) { answer ->
        when (answer) {
            is LateAnswer.Signed -> { server.hold(plan, answer.signature); done(true, null) }
            LateAnswer.Confirmed -> done(true, null)
            is LateAnswer.No -> done(false, answer.why)
        }
    }
}

/** b97: a task write's late document as signed at its fingerprint ([ServerTasks.planAct], [ServerTasks.planAdd]). */
class LatePlan internal constructor(
    val kind: LateSave,
    internal val key: String,
    internal val args: Map<String, String?>,
    internal val late: Map<String, String?>,
    internal val made: Long,
    internal val offset: Long,
    internal val user: String,
    val document: String,
)

/**
 * The request ID of each task action not yet answered for good, in memory only: a retry after a lost answer, or after
 * "still being carried out", is the same request, so the server does it once. Wiped at sign-out.
 */
internal object TaskIds {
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

/** The real build's unsent new task, kept while the person is in another place; wiped at sign-out. */
internal val ServerTaskDraft = TaskDraft()

/** Sign-out, and a different person signing in: every unsent task request and its ID go. */
internal fun forgetServerTasks() {
    TaskIds.clear()
    ServerTaskDraft.done()
}

/**
 * Tasks in a real build: the lists from the server, a task's page, its actions and new tasks, each signed with the
 * fingerprint where the handbook says. Dates follow the phone's clock moved to the server's day (`today` of `mine`),
 * so "overdue" turns at midnight and a phone set to the wrong day does not change it.
 *
 * @param user the signed-in person's user (never shown).
 * @param onCount the number on the bar (B51), from the lists the server sent.
 */
@Composable
fun ServerTasksScreen(
    server: ServerTasks, user: String, sign: (String, (Boolean, String?) -> Unit) -> Unit, settings: AppSettings, keys: KeyQuestions? = null,
    /** b120: no live number from this reading: true, from the kept copy (the bar's number stays, as last read); false, none (hidden, or no book). */
    onCountLost: (asLastRead: Boolean) -> Unit = {},
    onCount: (Int) -> Unit,
) {
    var version by remember { mutableIntStateOf(0) }
    var loaded by remember { mutableStateOf(false) }
    // The last book read stays on screen while it is read again; [online] says whether the last reading worked.
    var book by remember { mutableStateOf<TaskBook?>(null) }
    var online by remember { mutableStateOf(false) }
    var why by remember { mutableStateOf("") }
    var days by remember { mutableStateOf(0L) }
    var tick by remember { mutableIntStateOf(0) }
    // b34: the book (or a task's page) came from the copy kept on the phone: its time; read-only, the actions need a connection.
    var asOf by remember { mutableStateOf<Long?>(null) }
    var reading by remember { mutableStateOf(false) }
    // b42: the last reading failed for the connection or the server (read again by itself), not for a refusal.
    var retry by remember { mutableStateOf(false) }
    LaunchedEffect(version) {
        reading = true
        val kept = OfflineReads.read({ it.first != null }) { server.book() }
        reading = false
        val (read, failed) = kept.value
        retry = kept.value.third
        why = failed
        if (read != null) {
            book = read
            // The server's day only from a live read: a copy's day is the day it was kept (b34, second review of ff253f9a).
            if (kept.asOf == null) days = ChronoUnit.DAYS.between(LocalDate.now(), read.today)
            asOf = kept.asOf
        }
        online = read != null && kept.asOf == null
        // b120: the same path to the bar as Inbox's: a copy keeps the number as last read; nothing read, no number.
        if (read == null) onCountLost(false) else if (kept.asOf != null) onCountLost(true)
        loaded = true
    }
    // The clock moves on while the place is open: "due today" turns into "late" at midnight without a new reading.
    LaunchedEffect(Unit) {
        while (true) {
            delay(60_000)
            tick++
        }
    }
    // ponytail: the server's day is taken at each reading; a phone and server on two sides of midnight at that moment
    // are one day apart until the next reading. Read the server's time (`bootstrap.server_now`) if that ever matters.
    val now = remember(tick, days) { LocalDateTime.now().plusDays(days) }
    val shown = book
    // The bar's number never from a kept copy (the frame's rule: never an older number). [asOf] is a key too: a live
    // read equal to the kept copy leaves [shown] equal, and the bar must still turn live (b120, Opus review).
    LaunchedEffect(shown, now.toLocalDate(), settings.tasksCount, asOf) { if (shown != null && asOf == null) onCount(Tasks.count(shown.lists, now.toLocalDate(), settings.tasksCount)) }
    val scope = rememberCoroutineScope()
    // The proof photo's camera (2.63a): one ask at a time; its answer goes on once, to the page that asked.
    var asking by remember { mutableStateOf<((String?) -> Unit)?>(null) }
    asking?.let { ask -> ProofCamera { photo -> if (asking === ask) { asking = null; ask(photo) } } }
    val chooseFile = rememberFilePicker(scope)
    when {
        !loaded -> Column(Modifier.fillMaxSize().padding(Look.Gap)) { Status(StatusKind.WAIT, "Reading your tasks.") }
        // The design's sizes, as the screen itself has them.
        shown == null -> CockpitType {
            Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Tasks", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                // b42: no connection or a server failure is read again by itself, with the quiet "Try again" once the
                // tries slowed down; a refusal or a damaged answer keeps its own sentence and its "Try again".
                if (retry) {
                    AutoRecover(true) { loaded = false; version++ }
                    Notice(StatusKind.NONE, "$why ${byItselfNow(if (why == Tasks.NO_CONNECTION) Why.NO_CONNECTION else Why.SERVER_FAILED)}")
                    QuietRetry { loaded = false; version++ }
                } else {
                    Notice(StatusKind.NONE, why)
                    MainButton("Try again", { loaded = false; version++ })
                }

            }
        }
        else -> {
            val names = shown.names
            val actions = TasksActions(
                sign = sign,
                // b97: the write's one fingerprint signs its late document too (BG-S6), so the job may send it if kept.
                signLate = keys?.let { lateSign(server, it, sign) { name -> ownTask(shown.lists, name, user) } },
                act = { name, revision, action, input, done ->
                    val task = shown.lists.all().firstOrNull { it.name == name }
                    scope.launch {
                        val answer = withContext(Dispatchers.IO) { server.act(name, revision, action, input, names, own = ownTask(shown.lists, name, user), title = task?.title) }
                        done(answer)
                        // Saved or refused: the lists and the task's version may have changed.
                        if (answer is TaskResult.Saved || answer is TaskResult.Refused) version++
                    }
                },
                add = { task, done ->
                    scope.launch {
                        val answer = withContext(Dispatchers.IO) {
                            // Set until the call itself ends, also when the place was left and its answer will never be read.
                            ServerTaskDraft.inFlight = true
                            try { server.add(task, names) } finally { ServerTaskDraft.inFlight = false }
                        }
                        done(answer)
                        if (answer is TaskResult.Saved) version++
                    }
                },
                open = { name, done ->
                    scope.launch {
                        val kept = OfflineReads.read({ it is Opened.Task }) { server.open(name) }
                        // A task's page from the kept copy, when the screen takes it (never an older answer that came
                        // late): the screen is read-only from here, with the copy's time.
                        if (done(kept.value)) kept.asOf?.let { at -> online = false; asOf = minOf(asOf ?: at, at) }
                    }
                },
                waiting = server::waiting,
                clockOffsetS = server::clockOffsetS,
                photo = { done -> if (asking == null) asking = done },
                file = chooseFile,
                finished = { team, start, done ->
                    scope.launch { done(withContext(Dispatchers.IO) { server.finished(if (team) "team" else "mine", start) }) }
                },
            )
            // b42: the lists on screen are from an earlier reading (the last one failed): read again by itself.
            AutoRecover(!online && !reading && (retry || asOf != null)) { version++ }
            KeptCopy(asOf, { version++ }, fill = true) {
                TasksScreen(
                    TaskPerson(user, shown.level, shown.projects, shown.departments), shown.lists, names, shown.people, now, online, actions,
                    ServerTaskDraft, settings, onReload = { version++ },
                )
            }
        }
    }
}

/**
 * R7 (core R91): the system's file picker (no permission: the person picks one file, read once through its address),
 * one pick at a time; [done] with the file read into memory off the main thread, or null when nothing was picked.
 */
@Composable
internal fun rememberFilePicker(scope: kotlinx.coroutines.CoroutineScope): (done: (ChosenFile?) -> Unit) -> Unit {
    val context = LocalContext.current.applicationContext
    var waiting by remember { mutableStateOf<((ChosenFile?) -> Unit)?>(null) }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        val done = waiting ?: return@rememberLauncherForActivityResult
        waiting = null
        if (uri == null) done(null) else scope.launch { done(withContext(Dispatchers.IO) { chosenFile(context, uri) }) }
    }
    return { done -> if (waiting == null) { waiting = done; pick.launch(PICKED_TYPES) } }
}

/**
 * R91: what the picker offers: the pictures today's server takes as proof.
 * OWNER-AGENT: add "application/pdf" once `act` takes a PDF as proof (plan "web-only gaps" 5.7).
 * With it, change core Outbox.proofNotPicture too: it holds that a proof in its sealed file is always a picture, which a
 * kept PDF would no longer be (its late `bad_value` words).
 */
internal val PICKED_TYPES = arrayOf("image/jpeg", "image/png", "image/webp")

/** R91: the picked file, at most [Tasks.FILE_MAX_BYTES] read (a bigger one is said, never cut); its name as the phone shows it. */
internal fun chosenFile(context: Context, uri: Uri): ChosenFile {
    val resolver = context.contentResolver
    val name = try {
        resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
    } catch (e: RuntimeException) {
        null
    }?.trim()?.takeIf { it.isNotEmpty() }?.take(80) ?: "The file"
    val bytes = try {
        resolver.openInputStream(uri)?.use { upTo(it, Tasks.FILE_MAX_BYTES + 1) }
    } catch (e: java.io.IOException) {
        null
    } catch (e: SecurityException) {
        null
    } ?: return ChosenFile(name, null, Tasks.FILE_EMPTY)
    Tasks.chosenProblem(bytes.size.toLong())?.let { return ChosenFile(name, null, it) }
    // R92: refused here, before any fingerprint, when it is not a picture the server takes.
    val url = Tasks.fileUrl(resolver.getType(uri), bytes)
    return if (Tasks.picture(url)) ChosenFile(name, url) else ChosenFile(name, null, Tasks.FILE_NOT_TAKEN)
}

/** At most [most] bytes of [input] (InputStream.readNBytes is Android 13 and later only). */
internal fun upTo(input: java.io.InputStream, most: Int): ByteArray {
    val out = java.io.ByteArrayOutputStream()
    val part = ByteArray(64 * 1024)
    while (out.size() < most) {
        val got = input.read(part, 0, minOf(part.size, most - out.size()))
        if (got < 0) break
        out.write(part, 0, got)
    }
    return out.toByteArray()
}

/** I1 (re-review 4): a step is on one's own task only when the signed-in person is the task's responsible. Unknown: not own. */
internal fun ownTask(lists: TaskLists, name: String, user: String?): Boolean =
    user != null && lists.all().firstOrNull { it.name == name }?.responsible == user
