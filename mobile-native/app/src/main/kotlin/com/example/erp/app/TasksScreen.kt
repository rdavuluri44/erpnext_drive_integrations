package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.FinishedPage
import com.example.erp.core.Recovery
import com.example.erp.core.Format
import com.example.erp.core.NO_ANSWER
import com.example.erp.core.NewTask
import com.example.erp.core.Opened
import com.example.erp.core.Proof
import com.example.erp.core.RefusalCode
import com.example.erp.core.TaskAction
import com.example.erp.core.TaskInput
import com.example.erp.core.TaskLists
import com.example.erp.core.TaskPerson
import com.example.erp.core.TaskResult
import com.example.erp.core.TaskState
import com.example.erp.core.Outbox
import com.example.erp.core.Pending
import com.example.erp.core.Tasks
import com.example.erp.core.TeamTask
import com.example.erp.core.Tone
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.UUID

/** Every tap in Tasks that reaches outside the screen. All are required; each answers through its `done`, on the main thread. */
class TasksActions(
    /** Asks for the fingerprint, showing [what] is signed; [done] gets true only after a real match. Nothing is sent without it. */
    val sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit,
    /**
     * `act`: [revision] is the version the screen showed, so the server refuses an action on an older one. The same
     * task, version, action and input is one request with one request ID, so Try again is done once.
     */
    val act: (name: String, revision: Int, action: TaskAction, input: TaskInput, done: (TaskResult) -> Unit) -> Unit,
    /** `add`: the task carries its request ID; Try again sends the same task with the same ID. */
    val add: (NewTask, done: (TaskResult) -> Unit) -> Unit,
    /** `task`: the task's own page, with its history and the actions the server allows now. */
    val open: (name: String, done: (Opened) -> Boolean) -> Unit,
    /** I6 (core `Outbox`): the task writes kept on this phone, waiting to send (a late save, L1). */
    val waiting: () -> List<Pending> = { emptyList() },
    /** The server's clock minus the phone's at the last start answer, for "Send by" (core `Outbox.deadline`). */
    val clockOffsetS: () -> Long? = { null },
    /** The proof photo for finishing (2.63a): the in-app camera, [done] with the photo as a data URL, or null on Back. Null: no camera here. */
    val photo: ((done: (String?) -> Unit) -> Unit)? = null,
    /** R7 (core R91): a file chosen with the system's file picker as the proof, [done] with it, or null on Back. Null: no picker here. */
    val file: ((done: (ChosenFile?) -> Unit) -> Unit)? = null,
    /**
     * `finished` (2.63b, core R88): one page from [start], the team's ([team]) or one's own; [done] with the page, or
     * null with why and whether reading again may help. Null: no list of finished tasks here.
     */
    val finished: ((team: Boolean, start: Int, done: (Triple<FinishedPage?, String, Boolean>) -> Unit) -> Unit)? = null,
    /**
     * b97: the one fingerprint of a write that may be kept to send later ([save]): it also signs that write's late
     * document (BG-S6), so the background job may send it; where it cannot, it is [sign]'s question. Never two
     * questions. Null: [sign] only.
     */
    val signLate: ((what: String, save: TaskSave, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit)? = null,
)

/** R7 (core R91): a chosen proof file: its name as shown and the data URL sent, or why it cannot go ([problem]). In memory only. */
class ChosenFile(val name: String, val dataUrl: String?, val problem: String? = null)

/** b97: the task write a fingerprint is asked for, so its late document can be signed with it. */
sealed interface TaskSave {
    class Act(val name: String, val revision: Int, val action: TaskAction, val input: TaskInput) : TaskSave
    class Add(val task: NewTask) : TaskSave
}

/**
 * The unsent new task and its request ID, held outside the Tasks screens by whoever shows them (like HR's [HrDraft]),
 * so leaving the page or the place and coming back keeps both. A send locks the task exactly as it was sent from the
 * moment it leaves until the server answered (also when the place is left meanwhile and the answer never read): it can
 * only be tried again (the same content with the same ID, which the server does once, P157) or
 * discarded, so one ID never goes with two contents. A new ID is made only after the server answered: saved, or
 * refused (then nothing was made with it). In memory only, wiped at sign-out.
 */
class TaskDraft(private val newId: () -> String = { UUID.randomUUID().toString() }) {
    /** What is typed on the New task page; its title and description as typed. Null: nothing typed yet. */
    var form by mutableStateOf<NewTask?>(null)

    /** Sent without an answer: it may exist on the server already. */
    var unanswered by mutableStateOf<NewTask?>(null)
        private set

    /** Why the last send got no answer, said on the locked page. */
    var why by mutableStateOf<String?>(null)
        private set
    var requestId by mutableStateOf(newId())
        private set

    /** A send of it is still running (its answer may never be read): Discard waits, as the server may be adding it now. */
    var inFlight by mutableStateOf(false)

    fun lost(sent: NewTask, sentence: String) {
        unanswered = sent
        why = sentence
    }

    /** The server answered without making it: what was typed stays, with a new ID. */
    fun refused() {
        requestId = newId()
        unanswered = null
        why = null
    }

    /** Saved, or discarded by the person: start again empty, with a new ID. */
    fun done() {
        refused()
        form = null
    }
}

private enum class TasksView(val word: String) { MINE("Mine"), TEAM("Team") }

private enum class TasksStep { LIST, TASK, ACTION, ADD, RESULT, FINISHED }

/**
 * The design's filter chips over the list (D1). Each keeps the tasks it names, in Mine (its groups) and in Team alike;
 * "Done" is not here, since the server sends open work only (finished tasks are not in the app yet). [empty] is said
 * when the chip keeps nothing.
 */
private enum class TaskChip(val label: String, val empty: String, private val keeps: (TeamTask, LocalDate) -> Boolean) {
    ALL("All", "", { _, _ -> true }),
    OVERDUE("Overdue", "Nothing here is overdue.", { task, today -> Tasks.daysLate(task, today) > 0 }),
    TODAY("Today", "Nothing here is due today.", { task, today -> task.state.pending && task.dueDate == today }),
    TO_CONFIRM("To confirm", "Nothing here waits for confirmation.", { task, _ -> Tasks.waitsForCheck(task) }),
    ;

    companion object {
        /** No chip could narrow [tasks] (the tasks the list draws): each one keeps all of them or none (also: no task at all). */
        fun oneBucket(tasks: List<TeamTask>, today: LocalDate): Boolean = entries.all { chip -> tasks.count { chip.keeps(it, today) }.let { it == 0 || it == tasks.size } }
    }

    fun cut(lists: TaskLists, today: LocalDate): TaskLists = if (this == ALL) lists else TaskLists(
        lists.mine.filter { keeps(it, today) }, lists.toConfirm.filter { keeps(it, today) }, lists.givenByMe.filter { keeps(it, today) }, lists.team?.filter { keeps(it, today) },
    )
}

private fun kind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

/** The kinds of small step of B50. A step is small only on the person's own task (they are its responsible person): on anyone else's it is a step for someone else and is always signed (A7). */
private val SMALL_STEPS = setOf(TaskAction.START, TaskAction.WAIT)

private const val NO_CONNECTION = "No connection. This is the last copy. Changing a task needs a connection."
private const val TASK_SENDING = "Sending. Wait for the answer."

/** A refusal's sentence, saying once that nothing was done. */
private fun nothingDone(sentence: String, words: String = "Nothing was changed.") = if (sentence.contains("nothing was", ignoreCase = true)) sentence else "$sentence $words"

/** One action as it was sent, for Try again: exactly the same again. */
private class Sent(val task: TeamTask, val action: TaskAction, val input: TaskInput)

/**
 * Tasks: the work given to the person, and for supervisors and above their team's work (Mine | Team), as the
 * server's design defines it (#218 `team_tasks`). The buttons on a task are exactly the server's `can` for this person,
 * read when the task is opened (`task`); every action and every new task is signed with the fingerprint, whose question
 * says what is signed. What is missing (a reason, the note a task asks for) is said before the fingerprint. Without a
 * connection nothing is changed; nothing is shown as saved before the server said so; a lost answer is tried again as
 * the same request; a task changed since it was opened is refused and looked at again.
 *
 * Drawn to the owner's design of 5 December 2026 (group D): the title with the "New task" capsule beside it, the Mine |
 * Team switch, the filter chips, the tasks as cards with a status pill, the task's page in one grouped card with its
 * pills, and the design's sizes ([CockpitType]). From 840 dp of width the list stays at the left (40%) and the open
 * page is at the right.
 *
 * @param me the person's user, level and scope as the server sends them (`mine` and `board`).
 * @param names each user's name as people know it.
 * @param people the users this person may give a task to (`people`).
 * @param onReload reads the lists again (the real server); null for the stand-in.
 */
@Composable
fun TasksScreen(
    me: TaskPerson, lists: TaskLists, names: Map<String, String>, people: List<String>, now: LocalDateTime, online: Boolean, actions: TasksActions,
    draft: TaskDraft = remember { TaskDraft() },
    settings: AppSettings = AppSettings.DEFAULTS,
    onReload: (() -> Unit)? = null,
) = CockpitType {
    val today = now.toLocalDate()
    var view by rememberSaveable { mutableStateOf(TasksView.MINE) }
    var chip by rememberSaveable { mutableStateOf(TaskChip.ALL) }
    var step by rememberSaveable { mutableStateOf(TasksStep.LIST) }
    var openName by rememberSaveable { mutableStateOf<String?>(null) }
    var action by rememberSaveable { mutableStateOf<TaskAction?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<TaskResult?>(null) }
    var resultTitle by remember { mutableStateOf("") }
    // The open task's page as `task` answered it, and a count that reads it again.
    var detail by remember { mutableStateOf<Opened?>(null) }
    var detailVersion by remember { mutableIntStateOf(0) }
    var sent by remember { mutableStateOf<Sent?>(null) }
    // A fingerprint question is open: a second tap asks and sends nothing, and the button shows it (same words, switched off).
    var busy by remember { mutableStateOf(false) }
    DisposableEffect(Unit) { onDispose { FingerprintQuestion.left(busy) } } // b78: its open fingerprint question is closed when the page goes
    // A request is on its way: nothing else is sent, and Back waits for the answer.
    var sending by remember { mutableStateOf(false) }
    // The list of finished tasks (2.63b): the pages read so far, why the last reading failed, whether it is being read.
    var finishedRead by remember { mutableStateOf<FinishedPage?>(null) }
    var finishedWhy by remember { mutableStateOf<Pair<String, Boolean>?>(null) }
    var finishedReading by remember { mutableStateOf(false) }
    // Whose: the team's (from the Team view) or one's own, fixed when the list is opened.
    var finishedTeam by remember { mutableStateOf(false) }
    // Each reading's number: only the answer to the newest is taken (should-fix 3). Where the next page starts, and
    // whether the last page came back empty (nothing more to show, whatever `total` says).
    var finishedAsk by remember { mutableIntStateOf(0) }
    var finishedNext by remember { mutableIntStateOf(0) }
    var finishedEnd by remember { mutableStateOf(false) }
    // A task opened from that list goes back to it.
    var fromFinished by remember { mutableStateOf(false) }

    // Small steps (start, waiting, a task for oneself) are signed only where the setting asks for it (B50); every other
    // step, and every one for someone else, always is.
    val signs = { small: Boolean -> !small || settings.tasksSmallStepFingerprint }
    fun signed(what: String, small: Boolean, save: TaskSave, go: () -> Unit) {
        if (busy || sending) return
        if (!signs(small)) return go()
        busy = true
        val answered = { signed: Boolean, why: String? -> busy = false; if (signed) go() else trouble = why }
        // b97: one question either way: the late signature's where the screen has it, else the plain one.
        val late = actions.signLate
        if (late != null) late(what, save, answered) else actions.sign(what, answered)
    }
    val forMe = { new: NewTask -> me.user.isNotEmpty() && new.responsible != null && new.responsible == me.user }
    val smallStep = { target: TeamTask, step: TaskAction -> step in SMALL_STEPS && me.user.isNotEmpty() && target.responsible != null && target.responsible == me.user }

    // b34 (second review of ff253f9a): a page read without a connection (a kept copy) offers what the copy said. Once
    // the screen is live again it is not shown (from the first frame) and is read again: no button works before that answer.
    var wasOnline by remember { mutableStateOf(online) }
    LaunchedEffect(online) {
        if (online && !wasOnline) {
            detail = null
            detailVersion++
        }
        wasOnline = online
    }
    val task = (detail as? Opened.Task)?.task?.takeIf { it.name == openName && online == wasOnline }
    LaunchedEffect(openName, detailVersion) {
        val name = openName ?: return@LaunchedEffect
        detail = null
        // Opened twice quickly: only the answer to the last reading is shown, never an older one that came later.
        val asked = detailVersion
        // [done] says whether the answer was taken: an older one changes nothing on the screen (b34: nor its as-of).
        actions.open(name) { opened -> (openName == name && detailVersion == asked).also { if (it) detail = opened } }
    }
    // On a tablet the list stays beside the open page, so these are reachable while a request is on its way or the
    // fingerprint is asked: then they do nothing, so the answer always lands on the page it was sent from.
    val toAdd = { if (!busy && !sending) { trouble = null; step = TasksStep.ADD } }
    val toList = { if (!sending) { step = TasksStep.LIST; openName = null; action = null; result = null; trouble = null; fromFinished = false } }
    val toTask = { if (!sending) { step = TasksStep.TASK; action = null; trouble = null } }
    // The task's page read again: after an answer, its version and its buttons may have changed.
    val reread = { if (!sending) { toTask(); result = null; detailVersion++ } }
    val open = { name: String -> if (!busy && !sending) { openName = name; toTask(); detailVersion++ } }

    /** Reads the finished tasks from [start] (0: from the newest again), adding the page to what is shown. */
    fun readFinished(start: Int) {
        val read = actions.finished ?: return
        if (finishedReading && start > 0) return
        val ask = ++finishedAsk
        finishedReading = true
        read(finishedTeam, start) { (page, why, retry) ->
            // An answer to an older reading (the list opened again meanwhile) changes nothing.
            if (ask != finishedAsk) return@read
            finishedReading = false
            finishedWhy = if (page == null) why to retry else null
            if (page == null) return@read
            // A later page is added under the ones shown (a task that moved up meanwhile is shown once); the next one
            // starts after this page, as the server counted it (later 4).
            finishedRead = finishedRead?.takeIf { start > 0 }?.let { it.copy(tasks = (it.tasks + page.tasks).distinctBy { t -> t.name }, total = page.total) } ?: page
            finishedNext = start + page.tasks.size
            finishedEnd = page.tasks.isEmpty()
        }
    }
    val toFinished = {
        if (!busy && !sending) {
            step = TasksStep.FINISHED; openName = null; fromFinished = false; finishedRead = null; finishedWhy = null; finishedNext = 0; finishedEnd = false
            finishedTeam = view == TasksView.TEAM && lists.team != null
            readFinished(0)
        }
    }
    val backFromTask = { if (fromFinished && !sending) { step = TasksStep.FINISHED; openName = null; action = null; trouble = null } else toList() }

    // "Try again" of a request without its answer: a second tap close to the last one, or to the lost answer, is the same
    // tap twice, also when no fingerprint is asked (B50 off), so it is never sent twice (second review, 30 Nov).
    val gap = remember { RetryGap() }
    // What waits on this phone to be sent (read here, so the pages are drawn again when the outbox changes).
    val waiting = actions.waiting()

    fun go(each: Sent) {
        sent = each
        resultTitle = each.task.title
        sending = true
        actions.act(each.task.name, each.task.revision, each.action, each.input) { answer ->
            sending = false
            if (answer is TaskResult.Lost || answer == TaskResult.NoConnection) gap.mark()
            result = answer
            step = TasksStep.RESULT
        }
    }

    fun send(target: TeamTask, chosen: TaskAction, input: TaskInput) {
        // A second tap that was already on its way when the first one was answered: the page it came from is gone.
        if (busy || sending || step != TasksStep.ACTION) return
        val missing = Tasks.missing(chosen, target, input)
        if (missing != null) { trouble = missing.sentence; return }
        trouble = null
        signed(Tasks.question(chosen, target, input, names), small = smallStep(target, chosen), TaskSave.Act(target.name, target.revision, chosen, input)) { go(Sent(target, chosen, input)) }
    }

    /** Try again: exactly what was sent, so the server knows it by its request ID and does it once. */
    fun again() {
        val each = sent ?: return
        if (busy || sending || step != TasksStep.RESULT || gap.tooSoon()) return
        signed(Tasks.question(each.action, each.task, each.input, names), small = smallStep(each.task, each.action), TaskSave.Act(each.task.name, each.task.revision, each.action, each.input)) { gap.mark(); go(each) }
    }

    fun add(new: NewTask, again: Boolean = false) {
        // A second tap: while the fingerprint is asked, after the page was left, or on "Add" once the task is locked as sent.
        // Also while a send from before the place was left still runs: a second one beside it would clear its flag early.
        if (busy || sending || draft.inFlight || step != TasksStep.ADD || (draft.unanswered != null && !again)) return
        if (again && gap.tooSoon()) return
        // "Try again" sends what was sent, unchecked: a task due "today" retried after midnight is the server's to answer.
        val missing = if (again) null else Tasks.missingNew(me.level, new, today)
        if (missing != null) { trouble = missing.sentence; return }
        trouble = null
        signed(Tasks.questionNew(new, names), small = forMe(new), TaskSave.Add(new)) {
            gap.mark()
            sending = true
            // Locked as sent before it leaves: leaving the place ends the screen's work with it, and the answer is then
            // never read. Back in the place, the task comes back locked, so only the same content with the same ID can
            // follow. The lock is in memory only: after a crash or kill, retyping it makes a second task (cleanup 2.69).
            draft.lost(new, NO_ANSWER)
            actions.add(new) { answer ->
                sending = false
                when (answer) {
                    is TaskResult.Saved -> {
                        draft.done()
                        resultTitle = new.title
                        result = answer
                        step = TasksStep.RESULT
                    }
                    is TaskResult.Refused -> {
                        draft.refused()
                        trouble = nothingDone(answer.refusal.sentence, "Nothing was added.")
                    }
                    // No answer (a timeout too): it may exist. The page locks it as sent until it is tried again or discarded.
                    // Kept on this phone (a late save): it is sent by itself, so nothing is locked here.
                    is TaskResult.Lost -> if (answer.kept) {
                        draft.done()
                        resultTitle = new.title
                        result = answer
                        step = TasksStep.RESULT
                    } else {
                        draft.lost(new, answer.sentence); gap.mark(); trouble = null
                    }
                    TaskResult.NoConnection -> { draft.lost(new, NOT_SENT); gap.mark(); trouble = null }
                }
            }
        }
    }

    val chosen = action
    val shown = result
    // The page over the list: a result, an action, the new task, a task. Null: nothing is open, the list alone.
    val page: (@Composable () -> Unit)? = when {
        step == TasksStep.RESULT && shown != null -> ({
            BackHandler(onBack = toList)
            val each = sent
            ResultPage(
                resultTitle, shown, signs(each != null && smallStep(each.task, each.action)), busy || sending, online,
                onBack = toList, onTask = reread, onRetry = ::again,
            )
        })
        // Without a connection an open action falls back to the task, which says that nothing can be changed now.
        step == TasksStep.ACTION && task != null && chosen != null && online && chosen in task.can -> ({
            BackHandler(onBack = toTask)
            ActionPage(task, chosen, people, names, today, trouble, signs(smallStep(task, chosen)), busy, sending, actions.photo, actions.file, onBack = toTask) { send(task, chosen, it) }
        })
        // The page stays without a connection too; what was typed and its request ID are in the draft.
        step == TasksStep.ADD -> ({
            BackHandler(onBack = toList)
            val unanswered = draft.unanswered
            // A send still running after the place was left counts as sending: read here, so the page redraws when it ends.
            val adding = sending || draft.inFlight
            if (unanswered != null) {
                UnansweredPage(unanswered, draft.why ?: NO_ANSWER, me, names, online, trouble, signs(forMe(unanswered)), busy, adding, onBack = toList, onRetry = { add(unanswered, again = true) }, onDiscard = { if (!adding) { draft.done(); toList() } })
            } else {
                AddPage(me, people, names, today, online, draft, trouble, busy, adding, signs = { signs(forMe(it)) }, onBack = toList) { add(it) }
            }
        })
        (step == TasksStep.TASK || step == TasksStep.ACTION) && openName != null -> ({
            BackHandler(onBack = backFromTask)
            when (val opened = detail.takeIf { online == wasOnline }) {
                null -> TasksPage {
                    TopBar(onBack = backFromTask)
                    Status(StatusKind.WAIT, "Reading the task.")
                }
                is Opened.Failed -> TasksPage {
                    TopBar(onBack = toList)
                    Notice(StatusKind.NONE, opened.sentence)
                    // b42: a task lost to the connection is read again by itself; the quiet "Try again" once the tries slowed down.
                    AutoRecover(opened.retry) { detailVersion++ }
                    if (opened.retry) QuietRetry { detailVersion++ }

                    OutlineButton("Back to the list", toList)
                }
                is Opened.Task -> TaskPage(
                    opened.task, names + opened.task.names, now, online, onBack = backFromTask,
                    waiting = waiting.filter { it.doc == Outbox.taskDoc(opened.task.name) }.map { Outbox.waitingWords(it, ZoneId.systemDefault(), now, actions.clockOffsetS()) },
                ) { trouble = null; action = it; step = TasksStep.ACTION }
            }
        })
        step == TasksStep.FINISHED -> ({
            BackHandler(onBack = toList)
            val more = { readFinished(finishedNext) }
            FinishedList(finishedRead, finishedTeam, finishedWhy, finishedReading, !finishedEnd, today, names, me.user, onBack = toList, onMore = more) { name ->
                if (!busy && !sending) { openName = name; toTask(); fromFinished = true; detailVersion++ }
            }
        })
        else -> null
    }
    val list = @Composable {
        TasksPage {
            // The design's first row: the title and, while there is a connection, the "New task" capsule at its right.
            FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                Text("Tasks", Modifier.padding(end = 12.dp).semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                if (online) CapsuleButton("New task", toAdd, icon = R.drawable.ic_add, filled = true)
            }
            val team = lists.team
            if (team != null) ViewSwitch(view) { view = it }
            // The delta of 5 Dec: the chips go only when they could not narrow anything (every task is in one bucket).
            // What the list draws, each task once: the team's rows, or the sections' (my pending work, to confirm, given by me).
            fun drawn(of: TaskLists) = (if (view == TasksView.TEAM && team != null) of.team.orEmpty() else Tasks.sections(of, today, settings.tasksSoonDays.toLong()).flatMap { it.tasks }).distinctBy { it.name }
            val inView = drawn(lists)
            if (chip != TaskChip.ALL || !TaskChip.oneBucket(inView, today)) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (each in TaskChip.entries) ChoiceChip(each.label, each == chip, { chip = each })
                }
            }
            if (!online) Notice(StatusKind.NONE, NO_CONNECTION)
            for (each in waiting.filter { it.method == Tasks.ADD }) Status(StatusKind.WAIT, Outbox.waitingWords(each, ZoneId.systemDefault(), now, actions.clockOffsetS()))
            val kept = chip.cut(lists, today)
            if (view == TasksView.TEAM && team != null) {
                Notice(StatusKind.INFO, "As ${me.level.label.lowercase()} you see ${me.level.sees}, besides your own.")
                val rows = kept.team.orEmpty()
                if (rows.isEmpty()) Notice(StatusKind.OK, if (chip == TaskChip.ALL) "Nothing is open in your team." else chip.empty)
                for (row in rows) TaskCard(row, today, names, withPerson = true, selected = row.name == openName) { open(row.name) }
            } else {
                val sections = Tasks.sections(kept, today, settings.tasksSoonDays.toLong())
                if (sections.isEmpty()) Notice(StatusKind.OK, if (chip == TaskChip.ALL) "Nothing is given to you now. Work given to you appears here, overdue first." else chip.empty)
                // Sections 20 apart (the header's own top space makes up the difference), the cards of one section 12.
                for (section in sections) {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        SectionHeader(section.heading, bucket = true)
                        for (row in section.tasks) TaskCard(row, today, names, withPerson = row.responsible != me.user, selected = row.name == openName) { open(row.name) }
                    }
                }
            }
            // 2.63b: what was finished, the team's in the Team view.
            if (actions.finished != null) OutlineButton(if (view == TasksView.TEAM && team != null) FINISHED_TEAM else FINISHED_MINE, toFinished)
            // The foot counts the tasks shown above it, so it follows the chosen chip and never differs from the headings.
            onReload?.let { ReadAgain(drawn(kept).size.takeIf { n -> n > 0 }?.let { n -> if (n == 1) "1 open task." else "$n open tasks." }, it) }
        }
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        if (maxWidth >= 840.dp) {
            // A tablet: the list at the left, what is open at the right (the design's 40 / 60).
            Row(Modifier.fillMaxSize()) {
                Box(Modifier.weight(0.4f).fillMaxHeight()) { list() }
                VerticalDivider(color = Look.Line, thickness = Look.LineWidth)
                Box(Modifier.weight(0.6f).fillMaxHeight()) {
                    if (page != null) page() else TasksPage { Text("A task you open is shown here.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted) }
                }
            }
        } else if (page != null) {
            page()
        } else {
            list()
        }
    }
}

/** 2.63a, R7: said on "Mark as done" of a task that needs a file. */
internal const val PHOTO_NEEDED = "Finishing this task needs a photo or a file of the work. It is sent with this step."
internal const val PHOTO_TAKEN = "Photo taken. It is sent with this step."
/** R7: a chosen picture too large to show here is still sent (the server makes it smaller). */
internal const val PROOF_NOT_SHOWN = "This picture is too large to show here. It is still sent with this step."
internal fun fileChosen(name: String) = "Chosen: $name. It is sent with this step."
private const val FINISHED_MINE = "Finished tasks"
private const val FINISHED_TEAM = "Finished in your team"

/**
 * 2.63b: the finished tasks of the last days the server counts (`finished`), newest first, a page at a time. Read only:
 * a task opened from here shows what the server allows on it now (Reopen, for the people who may).
 */
@Composable
private fun FinishedList(
    page: FinishedPage?, team: Boolean, why: Pair<String, Boolean>?, reading: Boolean, more: Boolean, today: LocalDate, names: Map<String, String>, me: String,
    onBack: () -> Unit, onMore: () -> Unit, onOpen: (String) -> Unit,
) = TasksPage {
    TopBar(onBack = onBack)
    Text(if (team) FINISHED_TEAM else FINISHED_MINE, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (page != null) {
        Notice(StatusKind.INFO, if (page.total == 0) "Nothing was finished in the last ${page.days} days." else "Finished in the last ${page.days} days, newest first: ${page.total}.")
        for (row in page.tasks) TaskCard(row, today, names + row.names, withPerson = row.responsible != me, selected = false) { onOpen(row.name) }
    }
    when {
        reading -> Status(StatusKind.WAIT, "Reading the finished tasks.")
        why != null -> {
            // b42: a reading lost to the connection is read again by itself, with the quiet "Try again"; a refusal keeps its own.
            if (why.second) {
                AutoRecover(true, onMore)
                Notice(StatusKind.NONE, "${why.first} ${Recovery.BY_ITSELF}")
                QuietRetry(onMore)
            } else {
                Notice(StatusKind.NONE, why.first)
                MainButton("Try again", onMore)
            }
        }
        more && page != null && page.tasks.size < page.total -> OutlineButton("Show more", onMore)
    }
    OutlineButton("Back to the list", onBack)
}

/** A new task that could not be sent because no connection opened. */
private const val NOT_SENT = "No connection, so it was not sent. Try again when you have signal: it is the same request, so it is added once."
/**
 * Every Tasks screen is one scrolling page in one readable column, so nothing is squeezed at any size. The design's
 * margin: 16 on a phone, 24 from a tablet's width (600 dp) on.
 */
@Composable
private fun TasksPage(content: @Composable ColumnScope.() -> Unit) = BoxWithConstraints {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(if (maxWidth >= 600.dp) 24.dp else Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

/**
 * Mine | Team as the design's segmented switch: one capsule in two halves, the chosen half filled with the accent and
 * carrying the mark (never colour alone), each half 48 dp high and read out as a tab.
 */
@Composable
private fun ViewSwitch(current: TasksView, onChoose: (TasksView) -> Unit) = Segmented(TasksView.entries.map { it.word }, current.ordinal, { onChoose(TasksView.entries[it]) })

/**
 * One task in the list (the design's ledger row, 56 dp or more): the title on up to two lines with the status pill at
 * its right, and under it the project, when the task has one, with the due date and the person. With large text the
 * pill moves under the title. The whole card is one tap; the open one is marked.
 */
@Composable
private fun TaskCard(task: TeamTask, today: LocalDate, names: Map<String, String>, withPerson: Boolean, selected: Boolean, onOpen: () -> Unit) {
    val (tone, word) = Tasks.badge(task, today)
    val line = listOfNotNull(task.project, Tasks.rowLine(task, today, names, withPerson).ifEmpty { null }).joinToString(" · ")
    val pillBelow = LocalDensity.current.fontScale > 1.3f
    Surface(
        onOpen, Modifier.fillMaxWidth().heightIn(min = 76.dp), shape = RoundedCornerShape(Look.Corner),
        border = BorderStroke(if (selected) 2.dp else Look.LineWidth, if (selected) Look.Accent else Look.Line),
        color = if (selected) Look.Soft else Look.Surface, contentColor = Look.Ink, shadowElevation = Look.Shadow,
    ) {
        Row(Modifier.padding(Look.Gap), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
          // With large text the tile goes, so the words keep the row's width.
          if (!pillBelow) IconTile(R.drawable.ic_tasks, ground = if (selected) Look.Surface else Look.Soft)
          Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            val title = @Composable { modifier: Modifier -> Text(task.title, modifier, style = MaterialTheme.typography.titleMedium, fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis) }
            if (pillBelow) title(Modifier) else Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
                title(Modifier.weight(1f))
                Pill(kind(tone), word)
            }
            if (line.isNotEmpty()) Text(line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            if (pillBelow) Pill(kind(tone), word)
          }
        }
    }
}

@Composable
internal fun Fact(label: String, value: String) {
    Text(label, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    Text(value, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
}

@Composable
private fun TaskPage(task: TeamTask, names: Map<String, String>, now: LocalDateTime, online: Boolean, onBack: () -> Unit, waiting: List<String> = emptyList(), onAction: (TaskAction) -> Unit) = TasksPage {
    val today = now.toLocalDate()
    TopBar(onBack = onBack)
    val (tone, word) = Tasks.badge(task, today)
    // The design's task card: the pills (how urgent it is, with its state where that says more; its kind; its
    // priority), the title, who gave it to whom, where and when, then what it is about and what finishing it needs.
    Panel {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Pill(kind(tone), word)
            if (task.state.wire != word) Tag(task.state.wire)
            Tag(task.kind)
            Tag("${task.priority} priority")
        }
        Text(task.title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        Text("Given by ${Tasks.name(task.assignedBy, names)} → ${Tasks.name(task.responsible, names)}", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        // The pill already says "Due today": the line does not say it again.
        Text(
            listOfNotNull(task.project ?: "No project (head-office work)", task.department, Tasks.dueLine(task, today).takeIf { it != word }).joinToString(" · "),
            style = MaterialTheme.typography.bodyMedium, color = Look.Muted,
        )
        HorizontalDivider(color = Look.Line, thickness = Look.LineWidth)
        task.description?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
        task.waitingReason?.takeIf { task.state == TaskState.WAITING }?.let { Notice(StatusKind.WAIT, "Waiting for: $it") }
        Text("To finish it: " + listOfNotNull(task.needsProof.words ?: "Nothing more is needed.", "A second person confirms it.".takeIf { task.needsCheck }).joinToString(" "), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        task.completedBy?.let { Text("Finished by " + Tasks.name(it, names) + task.completionNote?.let { note -> ": $note" }.orEmpty(), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
        task.checkedBy?.let { Text("Confirmed by ${Tasks.name(it, names)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    }
    for (line in waiting) Status(StatusKind.WAIT, line)
    SectionHeader("What happened so far")
    Panel {
        Tasks.historyNote(task)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Muted) }
        if (!task.trailHidden) for (line in task.trail) {
            Text(Tasks.stepLine(line, names, now), style = MaterialTheme.typography.bodyLarge)
            line.reason?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
        }
    }
    // The buttons are the server's list for this person now, in a fixed order; a task that needs a file is finished with
    // a photo taken in the app (2.63a) or a file chosen on the phone (R7), on its step's page.
    val can = TaskAction.entries.filter { it in task.can }
    when {
        !online -> Notice(StatusKind.NONE, "Needs a connection. Nothing can be changed now.")
        else -> {
            if (can.isEmpty()) Notice(StatusKind.INFO, "You can follow this task. Its person and the people who manage it change it.")
            val main = can.firstOrNull { it != TaskAction.CANCEL }
            for (each in can) {
                when (each) {
                    main -> MainButton(each.label, { onAction(each) })
                    TaskAction.CANCEL -> OutlineButton(each.label, { onAction(each) }, danger = true)
                    else -> OutlineButton(each.label, { onAction(each) })
                }
            }
        }
    }
}

@Composable
private fun ActionPage(
    task: TeamTask, action: TaskAction, people: List<String>, names: Map<String, String>, today: LocalDate, trouble: String?, signs: Boolean, busy: Boolean, sending: Boolean,
    takePhoto: ((done: (String?) -> Unit) -> Unit)?, chooseFile: ((done: (ChosenFile?) -> Unit) -> Unit)?, onBack: () -> Unit, onSend: (TaskInput) -> Unit,
) {
    // In memory only, like everything a person types; the proof photo or file too (never saveable state: it would be written out).
    var text by remember(task.name, action) { mutableStateOf("") }
    var photo by remember(task.name, action) { mutableStateOf<String?>(null) }
    // R7: the chosen file's name (null for a photo taken here), and why the last chosen one cannot go.
    var fileName by remember(task.name, action) { mutableStateOf<String?>(null) }
    var fileProblem by remember(task.name, action) { mutableStateOf<String?>(null) }
    val needsPhoto = action == TaskAction.DONE && task.needsProof == Proof.FILE
    var toUser by remember(task.name, action) { mutableStateOf<String?>(null) }
    var due by remember(task.name, action) { mutableStateOf(maxOf(task.dueDate ?: today, today)) }
    // The person who has it now is not a choice, so "nobody" is said of what is left, and then nothing can be signed.
    val choices = people.filter { it != task.responsible }
    val nothingToSign = action == TaskAction.ASSIGN && choices.isEmpty()
    // What the step asks for, in one grouped card as the design has it; a step that asks for nothing has none.
    val asks = action == TaskAction.DONE || action == TaskAction.ASSIGN || action == TaskAction.MOVE_DUE || action.needsReason
    TasksPage {
        TopBar(onBack = onBack)
        Text(action.label, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        Text(task.title, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Notice(StatusKind.INFO, Tasks.explain(action))
        if (asks) Panel {
            when (action) {
                TaskAction.DONE -> {
                    ReasonField(text, { text = it.take(Tasks.MAX_TEXT) }, if (task.needsProof == Proof.NOTE) "What was done (needed)" else "What was done (optional)")
                    if (needsPhoto) {
                        val taken = photo
                        val chosenName = fileName
                        // Should-fix 2 (second review of a2b1354a): the picture itself, so the person sees what is sent; a
                        // file that is no picture by its name.
                        if (taken != null && Tasks.picture(taken)) Photo(taken, "The proof of the work", PROOF_NOT_SHOWN)
                        when {
                            taken == null -> Text(PHOTO_NEEDED, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                            chosenName != null -> Status(StatusKind.OK, fileChosen(chosenName))
                            else -> Status(StatusKind.OK, PHOTO_TAKEN)
                        }
                        fileProblem?.let { Notice(StatusKind.WARN, it) }
                        if (takePhoto != null) OutlineButton(if (taken == null) "Take a photo" else "Take a new photo", {
                            if (!busy && !sending) takePhoto { got -> if (got != null) { photo = got; fileName = null; fileProblem = null } }
                        })
                        if (chooseFile != null) OutlineButton(if (taken == null) "Choose a file" else "Choose another file", {
                            if (!busy && !sending) chooseFile { got ->
                                when {
                                    got == null -> Unit
                                    got.dataUrl != null -> { photo = got.dataUrl; fileName = got.name; fileProblem = null }
                                    else -> fileProblem = got.problem
                                }
                            }
                        })
                    }
                }
                TaskAction.ASSIGN -> {
                    SectionHeader("Who will do it")
                    if (choices.isEmpty()) Notice(StatusKind.INFO, "There is nobody else you may give this task to.")
                    for (user in choices) Choice(Tasks.name(user, names), user == toUser, { toUser = user })
                }
                TaskAction.MOVE_DUE -> Stepper("New due date", Format.date(due), "1 day earlier", "1 day later", { if (due.isAfter(today)) due = due.minusDays(1) }, { due = due.plusDays(1) })
                else -> Unit
            }
            if (action.needsReason) ReasonField(text, { text = it.take(Tasks.MAX_TEXT) }, "Reason (needed)")
        }
        if (trouble != null) Notice(StatusKind.WARN, trouble)
        if (sending) Status(StatusKind.WAIT, TASK_SENDING)
        if (!nothingToSign) MainButton(if (signs) "${action.label} with your fingerprint" else action.label, {
            val typed = Tasks.clean(text)
            onSend(
                TaskInput(
                    reason = typed.takeIf { action.needsReason },
                    note = typed.takeIf { action == TaskAction.DONE },
                    hasFile = photo != null && needsPhoto,
                    photo = photo.takeIf { needsPhoto },
                    toUser = toUser.takeIf { action == TaskAction.ASSIGN },
                    dueDate = due.takeIf { action == TaskAction.MOVE_DUE },
                ),
            )
        }, enabled = !busy && !sending)
        OutlineButton("Back to the task", onBack)
    }
}

@Composable
private fun AddPage(
    me: TaskPerson, people: List<String>, names: Map<String, String>, today: LocalDate, online: Boolean, draft: TaskDraft, trouble: String?, busy: Boolean, sending: Boolean,
    signs: (NewTask) -> Boolean, onBack: () -> Unit, onAdd: (NewTask) -> Unit,
) {
    // What is typed lives in the draft, so it survives leaving the page; title and description are kept as typed.
    val form = draft.form ?: NewTask("", today.plusDays(SettingsInUse.now.tasksSoonDays.toLong()), me.user.takeIf { it in people } ?: people.firstOrNull(), requestId = draft.requestId)
    val edit = { changed: NewTask -> draft.form = changed }
    val places = me.projects.isNotEmpty() || me.departments.isNotEmpty()
    // A new task always has a due date, today or later: the server's rule (#169 `check_due_for_new`), not a setting.
    val due = form.dueDate ?: today
    TasksPage {
        TopBar(onBack = onBack)
        Text("New task", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        // The form in one grouped card, as the design has it.
        Panel {
            OutlinedTextField(form.title, { edit(form.copy(title = it.take(140))) }, Modifier.fillMaxWidth(), label = { Text("What is to be done (needed)") }, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
            ReasonField(form.description.orEmpty(), { edit(form.copy(description = it.take(Tasks.MAX_TEXT))) }, "Notes (optional)")
            // The design's date chips, then a day at a time either way; the date itself under them.
            Text("Due date", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                ChoiceChip("Today", due == today, { edit(form.copy(dueDate = today)) })
                ChoiceChip("Tomorrow", due == today.plusDays(1), { edit(form.copy(dueDate = today.plusDays(1))) })
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlineButton("1 day earlier", { if (due.isAfter(today)) edit(form.copy(dueDate = due.minusDays(1))) }, Modifier.weight(1f))
                OutlineButton("1 day later", { edit(form.copy(dueDate = due.plusDays(1))) }, Modifier.weight(1f))
            }
            Text(Format.date(due), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            SectionHeader("Who will do it")
            for (user in people) Choice(if (user == me.user) "You" else Tasks.name(user, names), form.responsible == user, { edit(form.copy(responsible = user)) })
            // Only supervisors and above leave a task without a person, and then it needs a place where someone sees it.
            if (me.level.leads && places) Choice("No person yet", form.responsible == null, { edit(form.copy(responsible = null)) })
            if (me.projects.isNotEmpty()) {
                SectionHeader("Project")
                Choice("None (head-office work)", form.project == null, { edit(form.copy(project = null)) })
                for (each in me.projects.sorted()) Choice(each, form.project == each, { edit(form.copy(project = each)) })
            }
            if (me.departments.isNotEmpty()) {
                SectionHeader("Department")
                Choice("None", form.department == null, { edit(form.copy(department = null)) })
                for (each in me.departments.sorted()) Choice(each, form.department == each, { edit(form.copy(department = each)) })
            }
            SectionHeader("To finish it")
            Choice("Nothing more", form.needsProof == Proof.NONE, { edit(form.copy(needsProof = Proof.NONE)) })
            Choice("A note of what was done", form.needsProof == Proof.NOTE, { edit(form.copy(needsProof = Proof.NOTE)) })
            Choice("A file or a photo", form.needsProof == Proof.FILE, { edit(form.copy(needsProof = Proof.FILE)) })
            SwitchRow("A second person confirms it", "Someone who manages the task checks it after it is done.", form.needsCheck, { edit(form.copy(needsCheck = it)) })
        }
        if (trouble != null) Notice(StatusKind.WARN, trouble)
        if (sending) Status(StatusKind.WAIT, TASK_SENDING)
        if (online) {
            MainButton(if (signs(form)) "Add with your fingerprint" else "Add", {
                onAdd(form.copy(title = Tasks.clean(form.title).orEmpty(), description = form.description?.let { Tasks.clean(it) }, dueDate = due, requestId = draft.requestId))
            }, enabled = !busy && !sending)
        } else {
            Notice(StatusKind.NONE, "No connection: you can add it when you have signal.")
        }
        OutlineButton("Do not add", onBack)
    }
}

/** A new task sent without an answer: shown as it was sent, locked, so Try again sends exactly it with its request ID. */
@Composable
private fun UnansweredPage(sent: NewTask, why: String, me: TaskPerson, names: Map<String, String>, online: Boolean, trouble: String?, signs: Boolean, busy: Boolean, sending: Boolean, onBack: () -> Unit, onRetry: () -> Unit, onDiscard: () -> Unit) = TasksPage {
    TopBar(onBack = onBack)
    Text("New task", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (!sending) Notice(StatusKind.WARN, why)
    // The task as it was sent, frozen, with the request ID the server knows it by (the design's D5).
    Panel {
        Fact("What is to be done", sent.title)
        Fact("Who will do it", if (sent.responsible == me.user) "You" else Tasks.name(sent.responsible, names))
        Fact("Due date", sent.dueDate?.let { Format.date(it) } ?: "No due date")
        Fact("Request ID", sent.requestId)
    }
    if (trouble != null) Notice(StatusKind.WARN, trouble)
    if (sending) Status(StatusKind.WAIT, TASK_SENDING)
    if (online) MainButton(if (signs) "Try again with your fingerprint" else "Try again", onRetry, enabled = !busy && !sending) else Notice(StatusKind.NONE, "No connection: you can try again when you have signal.")
    Text("Discarding drops it from this phone only. The first try may already have added it: look in your list before you add it again.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    OutlineButton("Discard", onDiscard, danger = true)
}

@Composable
private fun ResultPage(title: String, result: TaskResult, signs: Boolean, busy: Boolean, online: Boolean, onBack: () -> Unit, onTask: () -> Unit, onRetry: () -> Unit) = TasksPage {
    TopBar(onBack = onBack)
    Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    val changed = result is TaskResult.Refused && result.refusal.code == RefusalCode.CHANGED
    when (result) {
        is TaskResult.Saved -> Notice(StatusKind.OK, result.sentence)
        // "Changed" may follow a step taken again after a lost answer, so it never claims that nothing was saved.
        is TaskResult.Refused -> if (changed) Notice(StatusKind.WARN, result.refusal.sentence) else RefusalNotice(nothingDone(result.refusal.sentence))
        is TaskResult.Lost -> Notice(if (result.kept) StatusKind.WAIT else StatusKind.WARN, result.sentence)
        TaskResult.NoConnection -> Notice(StatusKind.NONE, "No connection, so it was not sent. Try again when you have signal: it is the same request, so it is done once.")
    }
    if ((result is TaskResult.Lost && !result.kept) || result == TaskResult.NoConnection) {
        if (busy) Status(StatusKind.WAIT, TASK_SENDING)
        if (online) MainButton(if (signs) "Try again with your fingerprint" else "Try again", onRetry, enabled = !busy)
    }
    if (changed) MainButton("Look at it again", onTask) else OutlineButton("Back to the task", onTask)
    OutlineButton("Back to the list", onBack)
}
