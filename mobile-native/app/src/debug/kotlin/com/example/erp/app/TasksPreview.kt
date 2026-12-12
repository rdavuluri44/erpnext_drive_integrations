package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Level
import com.example.erp.core.NewTask
import com.example.erp.core.Opened
import com.example.erp.core.Proof
import com.example.erp.core.TaskAction
import com.example.erp.core.TaskInput
import com.example.erp.core.TaskPerson
import com.example.erp.core.TaskResult
import com.example.erp.core.TaskState
import com.example.erp.core.TaskStep
import com.example.erp.core.Tasks
import com.example.erp.core.TeamTask
import java.time.LocalDateTime

/** Test builds only: whose Tasks the stand-in shows. Each is a made-up person at one level of #169. */
enum class TasksAs(val person: TaskPerson) {
    SUPERVISOR(TaskPerson("supervisor-b", Level.SUPERVISOR, team = setOf("worker-a", "worker-c"))),
    WORKER(TaskPerson("worker-a", Level.MEMBER)),
    HEAD(TaskPerson("head-d", Level.HEAD, projects = setOf("Project 1"), departments = setOf("Civil"))),
    NEW(TaskPerson("engineer-e", Level.MEMBER)),
}

/** The made-up people and their names. All have a login, so all can be given a task. */
private val NAMES = mapOf(
    "worker-a" to "Worker A", "worker-c" to "Worker C", "supervisor-b" to "Supervisor B",
    "head-d" to "Department head D", "engineer-e" to "Engineer E",
)

/** This task plays "changed after you opened it" once: someone else moves its date just before the first action on it. */
private const val CHANGES = "TASK-00003"

/** The stand-in's one unsent new task, kept while the person is in another place (as HR's `StandInDraft`). */
internal val StandInTaskDraft = TaskDraft()

/** Sign-out, and a different person signing in: the unsent new task and its ID go. */
internal fun forgetTaskDraft() = StandInTaskDraft.done()

/**
 * Test builds only: Tasks against a stand-in, because there is no sign-in and no server answer yet. The tasks and
 * people are made up and live in memory only; the stand-in decides like the server's rules (#169) through the same
 * rules in `core`, so the buttons are the `can` the server would send. The fingerprint question is the real one.
 * "Signal" plays "no connection"; "Person" shows the place as another level sees it. Remove with the real Tasks
 * (cleanup list).
 *
 * @param sign the app's real fingerprint question.
 * @param onCount the number on the bar: my work that is overdue or due today, and what waits for my confirmation.
 * @param draft the unsent new task; held here, outside the place, so leaving Tasks keeps it and its request ID.
 */
@Composable
fun TasksPreviewScreen(
    sign: (String, (Boolean, String?) -> Unit) -> Unit, onCount: (Int) -> Unit, now: LocalDateTime = LocalDateTime.now(), draft: TaskDraft = StandInTaskDraft,
    settings: AppSettings = AppSettings.DEFAULTS,
) {
    var all by remember { mutableStateOf(sampleTasks(now)) }
    var online by remember { mutableStateOf(true) }
    var who by remember { mutableStateOf(TasksAs.SUPERVISOR) }
    var changedOnce by remember { mutableStateOf(false) }
    var added by remember { mutableIntStateOf(0) }
    var seen by remember { mutableStateOf(setOf<String>()) }
    val me = who.person
    val assignable = NAMES.keys
    val lists = standInLists(me, all, now)
    val count = Tasks.count(lists, now.toLocalDate(), settings.tasksCount)
    LaunchedEffect(count) { onCount(count) }
    val people = assignable.filter { Tasks.mayAssignTo(me, TeamTask("", "", TaskState.OPEN, null, assignedBy = me.user), it, assignable) }.sortedBy { NAMES[it] }
    val actions = TasksActions(
        sign = sign,
        act = { name, revision, action, input, done ->
            done(if (!online) TaskResult.NoConnection else {
                if (name == CHANGES && !changedOnce) {
                    changedOnce = true
                    all = all.map { if (it.name == name) moved(it, now) else it }
                }
                val task = all.first { it.name == name }
                val refusal = Tasks.check(me, task, action, input, revision, assignable)
                if (refusal != null) TaskResult.Refused(refusal) else {
                    val after = apply(task, action, input, me.user, now)
                    all = all.map { if (it.name == name) after else it }
                    TaskResult.Saved(after, Tasks.saved(action, after, NAMES))
                }
            })
        },
        add = { new, done ->
            val saved = TaskResult.Saved(null, Tasks.added(new, NAMES))
            done(when {
                !online -> TaskResult.NoConnection
                // As the server's `add` does (P157): the same request ID twice is one task, the first.
                new.requestId in seen -> saved
                else -> Tasks.checkNew(me, new, assignable, now.toLocalDate())?.let { TaskResult.Refused(it) } ?: run {
                    added += 1
                    seen = seen + new.requestId
                    all = all + created("TASK-1" + added.toString().padStart(4, '0'), new, me.user, now)
                    saved
                }
            })
        },
        // The stand-in's `task`: the task as this person sees it now, with its history.
        open = { name, done ->
            done(standInLists(me, all, now).all().firstOrNull { it.name == name }?.let { Opened.Task(it) } ?: Opened.Failed("That task is no longer in your list.", retry = false))
        },
    )
    Column(Modifier.fillMaxSize()) {
        OutlineButton(if (online) "Signal: on (stand-in)" else "Signal: off (stand-in)", { online = !online }, Modifier.padding(horizontal = Look.Gap, vertical = 4.dp))
        OutlineButton("Person: ${NAMES[me.user]} (stand-in)", { who = TasksAs.entries[(who.ordinal + 1) % TasksAs.entries.size] }, Modifier.padding(horizontal = Look.Gap, vertical = 4.dp))
        // Another person starts on their own list.
        Box(Modifier.weight(1f)) { key(who) { TasksScreen(me, lists, NAMES, people, now, online, actions, draft, settings) } }
    }
}

/** The number the bar shows for Tasks before the stand-in was opened. */
internal fun standInTasksWaiting(now: LocalDateTime, parts: List<String> = AppSettings.DEFAULTS.tasksCount): Int =
    Tasks.count(standInLists(TasksAs.SUPERVISOR.person, sampleTasks(now), now), now.toLocalDate(), parts)

/** The lists as the server's `mine` and `board` would send them, each task with its `can` for this person. */
private fun standInLists(me: TaskPerson, all: List<TeamTask>, now: LocalDateTime) =
    Tasks.lists(me, all.map { it.copy(can = Tasks.allowed(me, it, NAMES.keys)) }, now.toLocalDate())

/** What the server's `act` does to the record (#169 `service.act`), for the stand-in only. */
private fun apply(task: TeamTask, action: TaskAction, input: TaskInput, by: String, now: LocalDateTime): TeamTask {
    val state = Tasks.next(action, task)
    val step = when (action) {
        TaskAction.ASSIGN -> TaskStep(action.wire, by, now, input.reason, task.responsible, input.toUser)
        TaskAction.MOVE_DUE -> TaskStep(action.wire, by, now, input.reason, task.dueDate?.toString(), input.dueDate?.toString())
        else -> TaskStep(action.wire, by, now, input.reason ?: input.note, task.state.wire, state.wire)
    }
    val after = task.copy(state = state, revision = task.revision + 1, trail = task.trail + step)
    return when (action) {
        TaskAction.ASSIGN -> after.copy(responsible = input.toUser)
        TaskAction.MOVE_DUE -> after.copy(dueDate = input.dueDate)
        TaskAction.WAIT -> after.copy(waitingReason = input.reason)
        TaskAction.START -> after.copy(waitingReason = null)
        TaskAction.DONE -> after.copy(completedBy = by, completionNote = input.note)
        TaskAction.CONFIRM -> after.copy(checkedBy = by)
        TaskAction.REOPEN -> after.copy(waitingReason = null, completedBy = null, completionNote = null, checkedBy = null)
        TaskAction.CANCEL -> after
    }
}

private fun moved(task: TeamTask, now: LocalDateTime): TeamTask {
    val due = task.dueDate?.plusDays(2)
    return task.copy(dueDate = due, revision = task.revision + 1, trail = task.trail + TaskStep("move_due", "head-d", now.minusMinutes(1), "The supplier asked for two more days", task.dueDate?.toString(), due?.toString()))
}

private fun created(name: String, new: NewTask, by: String, now: LocalDateTime): TeamTask {
    val trail = listOfNotNull(TaskStep("added", by, now), new.responsible?.let { TaskStep("assign", by, now, toValue = it) })
    return TeamTask(name, new.title, TaskState.OPEN, new.dueDate, new.project, new.department, new.responsible, by, new.needsProof, new.needsCheck, description = new.description, trail = trail)
}

private fun sampleTasks(now: LocalDateTime): List<TeamTask> {
    val today = now.toLocalDate()
    val b = "supervisor-b"
    val d = "head-d"
    fun given(by: String, to: String?, hours: Long) = listOfNotNull(TaskStep("added", by, now.minusHours(hours)), to?.let { TaskStep("assign", by, now.minusHours(hours), toValue = it) })
    return listOf(
        TeamTask("TASK-00001", "Clear the drain at the Site A gate", TaskState.OPEN, today.minusDays(2), "Project 1", "Civil", "worker-a", b, revision = 1, priority = "High", trail = given(b, "worker-a", 80)),
        TeamTask(
            "TASK-00002", "Send the cement stock count", TaskState.WORKING, today, "Project 1", "Civil", "worker-a", b, Proof.NOTE, revision = 2,
            trail = given(b, "worker-a", 30) + TaskStep("start", "worker-a", now.minusHours(2), fromValue = "Open", toValue = "In progress"),
        ),
        TeamTask(
            CHANGES, "Renew the generator service contract", TaskState.WAITING, today.plusDays(3), "Project 1", "Civil", "worker-a", d, needsCheck = true, revision = 2,
            kind = "Renewal", waitingReason = "The supplier's quote", description = "The contract ends on the 15th.",
            trail = given(d, "worker-a", 50) + TaskStep("wait", "worker-a", now.minusHours(5), "The supplier's quote", "Open", "Waiting"),
        ),
        TeamTask("TASK-00004", "Photograph the column shuttering", TaskState.OPEN, today.plusDays(12), "Project 1", "Civil", "worker-a", b, Proof.FILE, trail = given(b, "worker-a", 4)),
        TeamTask(
            "TASK-00005", "Fix the site office door", TaskState.DONE, today.minusDays(1), "Project 1", "Civil", "worker-c", b, needsCheck = true, completedBy = "worker-c",
            revision = 2, completionNote = "New hinges fitted", trail = given(b, "worker-c", 70) + TaskStep("done", "worker-c", now.minusHours(3), "New hinges fitted", "Open", "Done"),
        ),
        TeamTask("TASK-00006", "Check the fire extinguishers", TaskState.OPEN, today.plusDays(5), "Project 1", "Civil", null, d, kind = "Maintenance", trail = given(d, null, 20)),
        TeamTask("TASK-00007", "File the monthly safety report", TaskState.OPEN, today.minusDays(5), "Project 1", "Civil", "worker-c", d, needsCheck = true, kind = "Filing", priority = "Urgent", trail = given(d, "worker-c", 200)),
        TeamTask("TASK-00008", "Order safety helmets", TaskState.OPEN, today, "Project 1", "Civil", b, d, revision = 0, trail = given(d, b, 10)),
    )
}
