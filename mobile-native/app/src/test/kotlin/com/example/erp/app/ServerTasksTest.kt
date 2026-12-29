package com.example.erp.app

import androidx.activity.ComponentActivity
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.NO_ANSWER
import com.example.erp.core.Palettes
import com.example.erp.core.RefusalCode
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.Tasks
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDate
import java.util.concurrent.CancellationException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Tasks of a real build against a pretend server shaped from #218 ead47fb (`team_tasks/api.py`; path table R76-R87 in
 * core `Tasks`): the lists, a task's page with its history, the actions the server allows, signed where the handbook
 * says, one request ID per request kept for Try again, refusals by their code, and damaged answers never shown as empty.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ServerTasksTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val T0 = 1_800_000_000_000L
        const val ME = "sup@example.com"
        const val WORKER = "worker@example.com"
    }

    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val signed = mutableListOf<String>()
    private val today = LocalDate.now()

    private class Call(val method: String, val args: Map<String, String?>, val trackingId: String)

    private val read = java.util.concurrent.CopyOnWriteArrayList<Call>()
    private val sent = java.util.concurrent.CopyOnWriteArrayList<Call>()
    private val answers = java.util.concurrent.ConcurrentLinkedQueue<Reply>()

    /** Set: the answer to `mine` (null: the two tasks). */
    @Volatile
    private var mineReply: Reply? = null

    @Volatile
    private var revision = 3

    private fun task(name: String, title: String, responsible: String, due: LocalDate, can: List<String>, extra: String = "") = """
        {"name": "$name", "title": "$title", "state": "Open", "due_date": "$due", "project": null, "department": "Civil",
         "responsible": "$responsible", "responsible_name": ${if (responsible == ME) "\"Supervisor B\"" else "\"Worker A\""},
         "assigned_by": "$ME", "assigned_by_name": "$ME", "needs_proof": "", "needs_check": false, "completed_by": null,
         "completed_by_name": null, "checked_by": null, "checked_by_name": null, "revision": $revision, "kind": "Request",
         "priority": "Medium", "waiting_reason": null, "completion_note": null, "description": null, "proof_file": null,
         "days_late": 0, "due_soon": true, "waits_for_check": false, "can": [${can.joinToString { "\"$it\"" }}] $extra}"""

    private fun drain(extra: String = "") = task("TASK-1", "Clear the drain at the gate", WORKER, today.minusDays(2), listOf("start", "wait", "done", "cancel", "assign", "move_due"), extra)
    private fun helmets(extra: String = "") = task("TASK-2", "Order safety helmets", ME, today, listOf("start", "wait", "done"), extra)

    private val reader = Transport { method, args, id ->
        read += Call(method, args, id)
        when (method) {
            Tasks.MINE -> mineReply ?: Reply.Answer(200, fields = mapOf(
                "ok" to "true", "level" to "supervisor", "today" to "$today", "counts" to "{}",
                "groups" to """{"overdue": [], "today": [${helmets()}], "this_week": [], "later": [], "to_confirm": []}""",
                "given_by_me" to "[${drain()}]",
            ))
            Tasks.BOARD -> Reply.Answer(200, fields = mapOf("ok" to "true", "today" to "$today", "tasks" to "[${drain()}, ${helmets()}]", "scope" to """{"projects": [], "departments": []}"""))
            Tasks.PEOPLE -> Reply.Answer(200, fields = mapOf("ok" to "true", "people" to """[{"user": "$ME", "label": "Supervisor B", "department": "Civil"}, {"user": "$WORKER", "label": "Worker A", "department": "Civil"}]"""))
            Tasks.TASK -> when (args["name"]) {
                "TASK-1" -> Reply.Answer(200, fields = mapOf("ok" to "true", "task" to drain(""", "trail_hidden": false, "trail": [
                    {"step": "added", "by": "$ME", "by_name": "Supervisor B", "at": "${today.minusDays(3)} 09:00:00.000001", "reason": null, "from_value": null, "to_value": null},
                    {"step": "assign", "by": "$ME", "by_name": "Supervisor B", "at": "${today.minusDays(3)} 09:00:01", "reason": null, "from_value": null, "to_value": "$WORKER"}]""")))
                "TASK-2" -> Reply.Answer(200, fields = mapOf("ok" to "true", "task" to helmets(""", "trail_hidden": true, "trail": []""")))
                else -> Reply.Answer(200, fields = mapOf("ok" to "false", "code" to "not_allowed", "message" to "You do not have access to this task."))
            }
            // 2.63b: `finished` answers its tasks without `can`, with `completed_on` (made-up data).
            Tasks.FINISHED -> Reply.Answer(200, fields = mapOf(
                "ok" to "true", "today" to "$today", "scope" to args["scope"], "days" to "30", "start" to args["start"], "limit" to "50", "total" to "1",
                "tasks" to "[${drain().replace("\"state\": \"Open\"", "\"state\": \"Done\"").replace(", \"can\": [\"start\", \"wait\", \"done\", \"cancel\", \"assign\", \"move_due\"]", ", \"completed_on\": \"${today.minusDays(1)} 16:05:00\"")}]",
            ))
            else -> Reply.Answer(404)
        }
    }

    /** Set: the next write waits until the test lets it go (a request still on its way). */
    @Volatile
    private var hold: java.util.concurrent.CountDownLatch? = null

    private val writer = Transport { method, args, id ->
        sent += Call(method, args, id)
        hold?.let { hold = null; it.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS) }
        answers.poll() ?: Reply.Answer(200, fields = mapOf("ok" to "true", "request_id" to id, "task" to drain().replace("\"state\": \"Open\"", "\"state\": \"In progress\""), "name" to "TASK-9"))
    }

    /** Whether someone is signed in: the frame gets the server's Tasks only then. */
    private var signedIn by androidx.compose.runtime.mutableStateOf(true)

    private fun show() {
        // The draft is one object for all tests: a send an earlier (failed) test left running ends first (its hold ends by itself).
        while (ServerTaskDraft.inFlight) Thread.sleep(10)
        forgetServerTasks()
        val server = ServerTasks(reader, writer, Tracer())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, tasks = if (signedIn) server to ME else null),
                    { what, done -> signed += what; done(true, null) },
                    AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun type(label: String, text: String) = reach(compose.onNode(hasSetTextAction() and hasText(label))).performTextInput(text)
    private fun waitSent(n: Int) = compose.waitUntil(WAIT_MS) { sent.size >= n }
    private fun pastTheGap() = org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3))

    @Test
    fun aRealBuildHasTasksOnlyWhenSignedIn() {
        signedIn = false
        show()
        compose.waitForIdle()
        absent("Tasks")
        compose.runOnUiThread { signedIn = true }
        compose.waitForIdle()
        // Signed in: Tasks is in the bar (the frame stays where it was, on More), and the frame reads the person's own
        // tasks once for the bar's number (`mine` alone).
        compose.waitUntil(WAIT_MS) { read.isNotEmpty() }
        compose.waitForIdle()
        assertEquals(listOf(Tasks.MINE), read.map { it.method })
        tap("Tasks")
        shown("Order safety helmets")
        // R87: names, never the mail address a user ID is.
        shown("Worker A")
        absent("@example.com")
        // The Tasks screen's book: `mine`, `board`, `people`, once each. The frame's own light reading for the bar's
        // number (`mine` alone, made at sign-in while More was shown) is the only other call.
        assertEquals(listOf(Tasks.MINE, Tasks.MINE, Tasks.BOARD, Tasks.PEOPLE), read.map { it.method })
    }

    @Test
    fun theTeamIsTheBoardAndATasksPageHasItsHistoryAndOnlyTheServersButtons() {
        show()
        tap("Team")
        shown("As site supervisor or engineer you see")
        tap("Clear the drain at the gate")
        shown("Given to Worker A by Supervisor B")
        assertEquals("TASK-1", read.last { it.method == Tasks.TASK }.args["name"])
        for (label in listOf("Start", "Set to waiting", "Mark as done", "Cancel the task", "Give to a person", "Move the due date")) shown(label)
        absent("Reopen")
        absent("Confirm it is done")
    }

    /** 2.63b, R88: the finished tasks through the server: the Team view asks for the team's, from the first. */
    @Test
    fun theFinishedTasksAreReadFromTheServer() {
        show()
        tap("Team")
        tap("Finished in your team")
        shown("Finished in the last 30 days, newest first: 1.")
        shown("Clear the drain at the gate")
        shown("Finished ${com.example.erp.core.Format.date(today.minusDays(1))}")
        val asked = read.last { it.method == Tasks.FINISHED }
        assertEquals(mapOf("scope" to "team", "start" to "0"), asked.args)
        absent("Show more")
    }

    /** R74 through the server: whom `trace_visible_to` leaves out reads that the history is not shown. */
    @Test
    fun aHiddenHistoryIsSaid() {
        show()
        tap("Order safety helmets")
        shown(Tasks.TRAIL_HIDDEN)
        absent("Nothing yet.")
    }

    /** R76, R80, R77: a step for someone else is signed, carries its request ID as argument and header, and Try again is the same request. */
    @Test
    fun aLostAnswerIsTriedAgainWithTheSameRequestIdAndIsDoneOnce() {
        answers += Reply.NoConnection("SocketTimeoutException", sent = true)
        show()
        tap("Clear the drain at the gate")
        tap("Start")
        tap("Start with your fingerprint")
        shown(NO_ANSWER)
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "repeated" to "true", "task" to drain().replace("\"state\": \"Open\"", "\"state\": \"In progress\"")))
        pastTheGap()
        tap("Try again with your fingerprint")
        shown(SAVED_BEFORE)
        val (first, second) = sent.toList()
        assertEquals(Tasks.ACT, first.method)
        assertEquals(mapOf("name" to "TASK-1", "action" to "start", "revision" to "3", "reason" to null, "note" to null, "to_user" to null, "due_date" to null, "request_id" to first.trackingId), first.args)
        assertEquals("the same request", first.args, second.args)
        assertEquals("header and argument never differ", first.trackingId, second.trackingId)
        assertTrue(Requests.valid(first.trackingId))
        assertEquals(listOf("Start: Clear the drain at the gate", "Start: Clear the drain at the gate"), signed)
        // Saved: the lists are read again.
        compose.waitUntil(WAIT_MS) { read.count { it.method == Tasks.MINE } >= 2 }
    }

    /** R81: still being done: the same ID again. R82: an ID spent on something else: the next try is a new request. */
    @Test
    fun stillBeingDoneKeepsTheIdAndAnIdUsedElsewhereMakesANewOne() {
        answers += Reply.Answer(409, fields = mapOf("code" to "in_progress"))
        answers += Reply.Answer(417, fields = mapOf("code" to "request_id_mismatch"))
        show()
        tap("Clear the drain at the gate")
        tap("Start")
        tap("Start with your fingerprint")
        shown(Requests.sentence("in_progress")!!)
        pastTheGap()
        tap("Try again with your fingerprint")
        shown(Requests.sentence("request_id_mismatch")!!)
        absent("Try again")
        assertEquals(sent[0].trackingId, sent[1].trackingId)
        tap("Back to the task")
        tap("Start")
        tap("Start with your fingerprint")
        waitSent(3)
        assertNotEquals("a new request after the refusal", sent[1].trackingId, sent[2].trackingId)
    }

    /** R78: a rule's refusal comes as HTTP 200 `ok: false`: refused by its code, never saved. */
    @Test
    fun aRefusalByTheRulesIsNeverShownAsSaved() {
        answers += Reply.Answer(200, fields = mapOf("ok" to "false", "code" to "wrong_state", "message" to "A task that is \"Done\" cannot take this step."))
        show()
        tap("Clear the drain at the gate")
        tap("Start")
        tap("Start with your fingerprint")
        shown(RefusalCode.WRONG_STATE.sentence + " Nothing was changed.")
        absent("Saved")
        // The task changed, so the lists are read again.
        compose.waitUntil(WAIT_MS) { read.count { it.method == Tasks.MINE } >= 2 }
    }

    /** `changed`: the task is read again from the server, with its new version. */
    @Test
    fun aChangedTaskIsLookedAtAgain() {
        answers += Reply.Answer(200, fields = mapOf("ok" to "false", "code" to "changed"))
        show()
        tap("Clear the drain at the gate")
        tap("Cancel the task")
        type("Reason (needed)", "Cleared already")
        tap("Cancel the task with your fingerprint")
        shown(RefusalCode.CHANGED.sentence)
        revision = 4
        val before = read.count { it.method == Tasks.TASK }
        tap("Look at it again")
        compose.waitUntil(WAIT_MS) { read.count { it.method == Tasks.TASK } > before }
        tap("Cancel the task")
        type("Reason (needed)", "Cleared already")
        tap("Cancel the task with your fingerprint")
        waitSent(2)
        assertEquals("4", sent[1].args["revision"])
        assertEquals("Cleared already", sent[1].args["reason"])
    }

    /** R85: a damaged `mine` is unreadable, never an empty list; Try again reads it again. */
    @Test
    fun aDamagedListIsUnreadableNeverEmpty() {
        mineReply = Reply.Answer(200, fields = mapOf("ok" to "true", "level" to "member", "today" to "$today", "groups" to "{\"overdue\": [{\"name\": \"TASK-1\"}]}", "given_by_me" to "[]"))
        show()
        shown(Tasks.UNREADABLE)
        absent("Nothing is given to you now")
        mineReply = null
        // b42 (R13): a damaged answer is not read again by itself; its Try again stays.
        tap("Try again")
        shown("Order safety helmets")
    }

    /** N1 (second review of 45a5384): a list the server refused says why, never "no connection". */
    @Test
    fun aRefusedListSaysWhyNotNoConnection() {
        mineReply = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        show()
        shown("Tasks are not open to you. Ask your admin.")
        absent("No connection")
        mineReply = Reply.NoConnection("UnknownHostException")
        // b42 (R13): a refusal is never read again by a pass; its own sentence and Try again stay.
        val before = read.size
        passNow()
        compose.waitForIdle()
        assertEquals(before, read.size)
        shown("Tasks are not open to you. Ask your admin.")
        absent(com.example.erp.core.Recovery.BY_ITSELF)
        tap("Try again")
        shown("No connection. Nothing could be read.")
        shown(com.example.erp.core.Recovery.BY_ITSELF)
    }

    /** S2 (b): while an action is on its way, a second tap sends nothing and Back waits for the answer. */
    @Test
    fun whileAnActionIsOnItsWayNothingMoreIsSentAndBackWaits() {
        val release = java.util.concurrent.CountDownLatch(1).also { hold = it }
        show()
        tap("Clear the drain at the gate")
        tap("Start")
        tap("Start with your fingerprint")
        waitSent(1)
        shown("Sending. Wait for the answer.")
        tap("Start with your fingerprint")
        compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
        tap("Back to the task")
        compose.waitForIdle()
        // Still on the action's page, still waiting.
        shown("Sending. Wait for the answer.")
        shown("Start with your fingerprint")
        release.countDown()
        shown("Saved. The task is now In progress.")
        assertEquals(1, sent.size)
        assertEquals(listOf("Start: Clear the drain at the gate"), signed)
    }

    /**
     * S1 (second review of 45a5384): the place is left while a new task is on its way, so its answer is never read.
     * Back again, the task is locked as it was sent: nothing can be edited, and only the same request can follow.
     */
    @Test
    fun aNewTaskLeftWhileOnItsWayComesBackLockedAsSent() {
        val release = java.util.concurrent.CountDownLatch(1).also { hold = it }
        show()
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Worker A")
        tap("Add with your fingerprint")
        waitSent(1)
        tap("More")
        // The place is gone (and its work with it) before the answer comes.
        compose.waitForIdle()
        absent("Sending. Wait for the answer.")
        assertTrue("locked before the answer", ServerTaskDraft.unanswered != null)
        tap("Tasks")
        tap("New task")
        // The first request is still on its way: the page says so, and neither Try again nor Discard does anything.
        shown("Sending. Wait for the answer.")
        absent(NO_ANSWER)
        assertEquals("nothing to type in", 0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        absent("Add with your fingerprint")
        pastTheGap()
        tap("Try again with your fingerprint")
        tap("Discard")
        compose.waitForIdle()
        assertEquals("no second send beside the first", 1, sent.size)
        assertEquals("no fingerprint asked for it", 1, signed.size)
        assertTrue("not discarded while on its way", ServerTaskDraft.unanswered != null)
        shown("Sending. Wait for the answer.")
        release.countDown()
        // The send ends: the page turns by itself to "no answer", and Try again is the same request.
        shown(NO_ANSWER)
        absent("Sending. Wait for the answer.")
        assertTrue("the send ended", !ServerTaskDraft.inFlight)
        pastTheGap()
        tap("Try again with your fingerprint")
        shown("Added. It is in the list of Worker A.")
        assertEquals(2, sent.size)
        val (first, second) = sent.toList()
        assertEquals("Sweep the store room", first.args["title"])
        assertEquals("the same request", first.args, second.args)
        assertEquals(first.trackingId, second.trackingId)
    }

    /** R86: a task the person may no longer see says so, with no buttons. */
    @Test
    fun aTaskNoLongerVisibleSaysSo() {
        mineReply = Reply.Answer(200, fields = mapOf(
            "ok" to "true", "level" to "member", "today" to "$today", "given_by_me" to "[]",
            "groups" to """{"overdue": [], "today": [${task("TASK-7", "Fix the gate", ME, today, listOf("start"))}], "this_week": [], "later": [], "to_confirm": []}""",
        ))
        show()
        tap("Fix the gate")
        shown(RefusalCode.NOT_ALLOWED.sentence)
        absent("Start")
    }

    /** A new task carries its request ID; a lost answer is tried again as the same request, then the lists are read again. */
    @Test
    fun aNewTaskIsAddedOnceAfterALostAnswer() {
        answers += Reply.NoConnection("SocketTimeoutException", sent = true)
        show()
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Worker A")
        tap("Add with your fingerprint")
        shown(NO_ANSWER)
        pastTheGap()
        tap("Try again with your fingerprint")
        shown("Added. It is in the list of Worker A.")
        val (first, second) = sent.toList()
        assertEquals(Tasks.ADD, first.method)
        assertEquals("Sweep the store room", first.args["title"])
        assertEquals(WORKER, first.args["responsible"])
        assertEquals(today.plusDays(Tasks.SOON_DAYS).toString(), first.args["due_date"])
        assertEquals(first.trackingId, first.args["request_id"])
        assertEquals(first.args, second.args)
        assertEquals(first.trackingId, second.trackingId)
        compose.waitUntil(WAIT_MS) { read.count { it.method == Tasks.MINE } >= 2 }
    }

    /** Sign-out: an unsent task and the IDs of unanswered actions go. */
    @Test
    fun signOutForgetsTheUnsentTaskAndItsIds() {
        answers += Reply.NoConnection("SocketTimeoutException", sent = true)
        show()
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        // A task for oneself is a small step: not signed by default (B50).
        tap("Add")
        shown(NO_ANSWER)
        assertEquals(emptyList<String>(), signed)
        val id = ServerTaskDraft.requestId
        forgetServerTasks()
        compose.waitForIdle()
        assertEquals(null, ServerTaskDraft.unanswered)
        assertNotEquals(id, ServerTaskDraft.requestId)
        assertEquals(TaskIds.of("x"), TaskIds.of("x"))
        val kept = TaskIds.of("x")
        forgetServerTasks()
        assertNotEquals(kept, TaskIds.of("x"))
    }

    // ---- Answers matched to the work their call began with (WorkOwner).

    private val app get() = org.robolectric.RuntimeEnvironment.getApplication()
    private var person = "a@example.com"

    private fun openBox(key: Byte = 7): OutboxStore {
        Session.open(ByteArray(32) { key })
        app.getSharedPreferences("lock", 0).edit().putString("wrapped", "key $key").commit() // PhoneLock.keyId
        return OutboxStore.of(app).also {
            it.user = { person }
            it.phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, 3) }
            it.keepClock(0)
        }
    }

    /** The outbox, new for this test; left empty and locked after it. */
    private fun withBox(run: (OutboxStore) -> Unit) {
        OutboxStoreTest.newStore()
        person = "a@example.com"
        try {
            run(openBox())
        } finally {
            OutboxStore.of(app).forgetMemory()
            Safe.wipe(app)
            Session.lock()
        }
    }

    /** The stores made anew for [next], with a new key. */
    private fun newStoresFor(next: String) {
        Safe.wipe(app)
        Session.lock()
        OutboxStore.of(app).forgetMemory()
        person = next
        openBox(key = 8)
    }

    private val noAnswer = Reply.NoConnection("SocketTimeoutException", sent = true)

    private val newTask = com.example.erp.core.NewTask("Sweep the store room", LocalDate.of(2026, 12, 9), "a@example.com", requestId = "req-0000000000000003")
    private val withPhoto = com.example.erp.core.TaskInput(hasFile = true, photo = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ==")

    private fun tasksCall(box: OutboxStore, reply: Reply = noAnswer, during: () -> Unit) =
        ServerTasks({ _, _, _ -> noAnswer }, { _, _, _ -> during(); reply }, Tracer(), box, clock = { T0 })

    private fun photos() = java.io.File(app.noBackupFilesDir, "proof-photos").list().orEmpty().size

    @Test
    fun aTaskAnswerIsMatchedToTheWorkItBeganWith() {
        // Whoever [person] names then: nothing is kept.
        for (next in listOf("b@example.com", "a@example.com")) for (photo in listOf(false, true)) withBox { box ->
            val tasks = tasksCall(box) { newStoresFor(next) }
            assertThrows(CancellationException::class.java) {
                if (photo) tasks.act("TASK-2", 3, com.example.erp.core.TaskAction.DONE, withPhoto, emptyMap()) else tasks.add(newTask, emptyMap())
            }
            assertEquals("$next, photo $photo", emptyList<com.example.erp.core.Pending>(), box.waiting)
            assertEquals("$next, photo $photo", 0, photos())
        }
    }

    /** A refusal ends only the request ID it is about. */
    @Test
    fun aRefusalIsMatchedToItsRequestId() = withBox { box ->
        val key = Tasks.actKey("TASK-2", 3, com.example.erp.core.TaskAction.START, com.example.erp.core.TaskInput())
        var made = ""
        val tasks = tasksCall(box, Reply.Answer(200, fields = mapOf("ok" to "false", "code" to "not_allowed"))) {
            newStoresFor("b@example.com")
            forgetServerTasks()
            made = TaskIds.of(key)
        }
        assertThrows(CancellationException::class.java) { tasks.act("TASK-2", 3, com.example.erp.core.TaskAction.START, com.example.erp.core.TaskInput(), emptyMap()) }
        assertEquals(made, TaskIds.of(key))
        forgetServerTasks()
    }

    /** No change of person, also with a lock and unlock during the call: kept as before, a step with its photo. */
    @Test
    fun aTaskAnswerThatMatchesIsKept() {
        val kept = com.example.erp.core.TaskResult.Lost(com.example.erp.core.Outbox.KEPT, kept = true)
        for (during in listOf({}, { Session.lock(); Session.open(ByteArray(32) { 7 }) })) withBox { box ->
            val tasks = tasksCall(box, during = during)
            assertEquals(kept, tasks.add(newTask, emptyMap()))
            assertEquals(kept, tasks.act("TASK-2", 3, com.example.erp.core.TaskAction.DONE, withPhoto, emptyMap()))
            assertEquals(listOf("a@example.com", "a@example.com"), box.waiting.map { it.user })
            assertEquals(1, photos())
        }
        forgetServerTasks()
    }
}
