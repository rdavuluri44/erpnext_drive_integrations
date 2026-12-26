package com.example.erp.app

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.LockRules
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.erp.core.Level
import com.example.erp.core.NO_ANSWER
import com.example.erp.core.Opened
import com.example.erp.core.TaskAction
import com.example.erp.core.TaskLists
import com.example.erp.core.TaskPerson
import com.example.erp.core.TaskResult
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Tasks against its stand-in: every look, phone and tablet width, double font; every task, every action and the
 * new-task page open and lead back; and what each person may do, signed with the fingerprint.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class TasksScreensTest {
    @get:Rule
    val compose = createComposeRule()

    private val now = LocalDateTime.of(2026, 11, 30, 9, 15)

    /** The time the screen is shown at; a test may move it on (past midnight) while the screen stays. */
    private var shownNow by mutableStateOf(now)

    /** Every new task the screen sent, as it was sent. */
    private val sentTasks = mutableListOf<com.example.erp.core.NewTask>()
    private val signed = mutableListOf<String>()
    private var fingerprintMatches = true
    private val counts = mutableListOf<Int>()

    /** Each test has its own draft; the stand-in's file-level one would carry a draft from one test into the next. */
    private val standInDraft = TaskDraft()

    /** These tests follow the signed path: the fingerprint on small steps switched on (B50; off by default). */
    private val smallStepsSigned = com.example.erp.core.AppSettings.DEFAULTS.with(com.example.erp.core.AppSettings.TASKS_SMALL_STEP_FINGERPRINT, true)!!

    private fun show(palette: Palette = Palettes.LIGHT, settings: com.example.erp.core.AppSettings = smallStepsSigned) = compose.setContent {
        ErpTheme(palette) {
            TasksPreviewScreen(
                settings = settings,
                sign = { what, done -> signed += what; done(fingerprintMatches, if (fingerprintMatches) null else LockRules.missWords(1)) },
                onCount = { counts += it },
                now = now,
                draft = standInDraft,
            )
        }
    }

    /** The request IDs a pretend server received for new tasks, and its answers in order (then "Saved"). */
    private val ids = mutableListOf<String>()
    private val answers = ArrayDeque<TaskResult>()
    private var here by mutableStateOf(true)

    /** With [holdFingerprint], the fingerprint question stays open until the test answers it through [held]. */
    private var holdFingerprint = false
    private var held: ((Boolean, String?) -> Unit)? = null

    /** Tasks against a pretend server that is online but can lose answers; [here] false plays "in another place". */
    /** Each action the pretend server received, as it was sent (task, version, action, input). */
    private val acts = mutableListOf<List<Any?>>()
    private val actAnswers = ArrayDeque<TaskResult>()

    /** With [holdAct], the pretend server keeps the action's answer until the test gives it through [heldAct]. */
    private var holdAct = false
    private var heldAct: ((TaskResult) -> Unit)? = null

    /** b97: set, the save's one fingerprint goes through `signLate` (what it was asked for, and for which save). */
    private var lateSigns: MutableList<Pair<String, TaskSave>>? = null

    private fun direct(
        draft: TaskDraft, lists: TaskLists = TaskLists(emptyList(), emptyList(), emptyList(), null), act: TaskResult = TaskResult.NoConnection, reload: (() -> Unit)? = null,
        photo: ((done: (String?) -> Unit) -> Unit)? = null,
        file: ((done: (ChosenFile?) -> Unit) -> Unit)? = null,
        finished: ((Boolean, Int, (Triple<com.example.erp.core.FinishedPage?, String, Boolean>) -> Unit) -> Unit)? = null,
    ) = compose.setContent {
        ErpTheme(Palettes.LIGHT) {
            if (here) {
                TasksScreen(
                    TaskPerson("worker-a", Level.MEMBER), lists, mapOf("worker-a" to "Worker A"), listOf("worker-a"), shownNow, online = true,
                    TasksActions(
                        sign = { what, done -> signed += what; if (holdFingerprint) held = done else done(true, null) },
                        act = { name, revision, action, input, done -> acts += listOf(name, revision, action, input); if (holdAct) heldAct = done else done(actAnswers.removeFirstOrNull() ?: act) },
                        add = { new, done -> ids += new.requestId; sentTasks += new; done(answers.removeFirstOrNull() ?: TaskResult.Saved(null, "Added.")) },
                        open = { name, done -> done(lists.all().firstOrNull { it.name == name }?.let { Opened.Task(it) } ?: Opened.Failed("That task is no longer in your list.", retry = false)) },
                        photo = photo,
                        file = file,
                        finished = finished,
                        signLate = lateSigns?.let { list -> { what, save, done -> list += what to save; done(true, null) } },
                    ),
                    draft,
                    smallStepsSigned,
                    onReload = reload,
                )
            } else {
                Text("Another place")
            }
        }
    }

    /** b35 follow-up 1: a new task kept on this phone says "Send by" on the server's time (the offset moves the date). */
    @Test
    fun l1_sendByMovesWithTheServersTime() {
        val made = now.atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli()
        val item = com.example.erp.core.Pending(
            "req-0000000000000009", com.example.erp.core.Tasks.ADD, emptyMap(), "New task: Fix the gate", com.example.erp.core.Outbox.taskDoc("new|req-0000000000000009"),
            "add|req-0000000000000009", "worker-a", made, 7 * com.example.erp.core.Outbox.ONE_DAY_MS, tried = true, offsetS = 0,
        )
        // The server's clock is a day ahead of the phone's now: the phone's clock was set back after the task was made.
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                TasksScreen(
                    TaskPerson("worker-a", Level.MEMBER), TaskLists(emptyList(), emptyList(), emptyList(), null), mapOf("worker-a" to "Worker A"), listOf("worker-a"), shownNow, online = true,
                    TasksActions(sign = { _, done -> done(true, null) }, act = { _, _, _, _, _ -> }, add = { _, _ -> }, open = { _, _ -> }, waiting = { listOf(item) }, clockOffsetS = { 86_400L }),
                    TaskDraft(), smallStepsSigned,
                )
            }
        }
        shown("Waiting to send: New task: Fix the gate. Send by " + com.example.erp.core.Format.dateTime(now.plusDays(6), now) + ".")
    }

    private fun sequenced(): TaskDraft {
        var next = 0
        return TaskDraft { "request-id-${next++}" }
    }

    private val oneTask = com.example.erp.core.TeamTask("TASK-A", "Clear the drain", com.example.erp.core.TaskState.OPEN, now.toLocalDate(), responsible = "worker-a", assignedBy = "worker-a", can = setOf(TaskAction.START))

    /**
     * b34 (re-check of 4e26dd2c): a page's answer that comes after a newer reading began is not taken, and says so to
     * the caller ([TasksActions.open]'s done is false), so a slow answer from a kept copy cannot mark a live page.
     */
    @Test
    fun anOlderPageAnswerThatComesLateIsNotTaken() {
        var online by mutableStateOf(true)
        val asked = mutableListOf<(Opened) -> Boolean>()
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                TasksScreen(
                    TaskPerson("worker-a", Level.MEMBER), TaskLists(listOf(oneTask), emptyList(), emptyList(), null), mapOf("worker-a" to "Worker A"), listOf("worker-a"), shownNow, online,
                    TasksActions(sign = { _, done -> done(true, null) }, act = { _, _, _, _, _ -> }, add = { _, _ -> }, open = { _, done -> asked += done }),
                    TaskDraft { "request-id" }, smallStepsSigned, onReload = null,
                )
            }
        }
        tap("Clear the drain")
        compose.waitForIdle()
        assertEquals("one reading of the page", 1, asked.size)
        // Off and on again: the page is read anew while the first answer is still on its way.
        compose.runOnIdle { online = false }
        compose.runOnIdle { online = true }
        compose.waitForIdle()
        assertEquals("a second reading of the page", 2, asked.size)
        var first = true
        var second = false
        compose.runOnIdle {
            first = asked[0](Opened.Task(oneTask))
            second = asked[1](Opened.Task(oneTask))
        }
        assertEquals(listOf(false, true), listOf(first, second))
    }

    /** The delta of 5 Dec: the filter chips go when they could not narrow anything (every task is in one bucket). */
    @Test
    fun theChipsHideWhenEveryTaskIsInOneBucket() {
        direct(sequenced(), TaskLists(listOf(oneTask), emptyList(), emptyList(), null))
        shown("Clear the drain")
        assertEquals(0, buttons("Overdue") + buttons("To confirm") + buttons("All"))
        // "New task" stays a button of 48 dp or more beside the title.
        assertTrue(compose.onNode(hasText("New task") and hasClickAction()).fetchSemanticsNode().boundsInRoot.height >= 48 * compose.density.density - 1)
    }

    /** A long title is read in full in the list, however many lines it needs, with the pill's words whole beside or under it. */
    private fun aLongTitleIsReadInFull(scale: Float) {
        val title = "Clear the drain at the Site A gate before the evening shift, then check the pump and tell the store what is missing"
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, scale)) {
                    TasksScreen(
                        TaskPerson("worker-a", Level.MEMBER), TaskLists(listOf(oneTask.copy(title = title)), emptyList(), emptyList(), null), mapOf("worker-a" to "Worker A"), listOf("worker-a"), shownNow, online = true,
                        TasksActions(sign = { _, done -> done(true, null) }, act = { _, _, _, _, _ -> }, add = { _, _ -> }, open = { _, _ -> }),
                        TaskDraft(), smallStepsSigned,
                    )
                }
            }
        }
        val node = compose.onNodeWithText(title, useUnmergedTree = true).fetchSemanticsNode()
        val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
        node.config[SemanticsActions.GetTextLayoutResult].action!!(layouts)
        val laid = layouts.single()
        val last = laid.lineCount - 1
        assertTrue("the title is cut after ${last + 1} lines",
            (0..last).none { laid.isLineEllipsized(it) || laid.getLineRight(it) > laid.size.width + 1 } && laid.size.height >= laid.getLineBottom(last) - 1 && laid.getLineEnd(last) == title.length)
        val card = compose.onNode(hasText(title) and hasClickAction()).fetchSemanticsNode().boundsInRoot
        assertTrue("$card ${node.boundsInRoot}", card.height >= 48 * compose.density.density - 1 && node.boundsInRoot.bottom <= card.bottom && node.boundsInRoot.right <= card.right)
    }

    @Test @Config(qualifiers = "w360dp-h640dp") fun aLongTitleIsReadInFullOn360() = aLongTitleIsReadInFull(1f)

    @Test @Config(qualifiers = "w360dp-h640dp") fun aLongTitleIsReadInFullAtDoubleFontSizeOn360() = aLongTitleIsReadInFull(2f)

    @Test @Config(qualifiers = "w840dp-h1200dp") fun aLongTitleIsReadInFullOnATablet() = aLongTitleIsReadInFull(1f)

    /** A second task due another day: "Today" narrows the list, so the chips are there. */
    @Test
    fun theChipsStayWhenTheyNarrowTheList() {
        direct(sequenced(), TaskLists(listOf(oneTask, oneTask.copy(name = "TASK-B", title = "Order helmets", dueDate = now.toLocalDate().plusDays(3))), emptyList(), emptyList(), null))
        assertEquals(3, buttons("Overdue") + buttons("To confirm") + buttons("All"))
        tap("Today")
        shown("Clear the drain")
        absent("Order helmets")
        // A chip that keeps nothing says so, in words, and stays to lead back.
        tap("Overdue")
        shown("Nothing here is overdue.")
        absent("Nothing is given to you now.")
        tap("All")
        shown("Order helmets")
    }

    /** Review of 5 Dec: the foot counts the tasks drawn above it, each once, and follows the chip; a finished task of mine is not drawn, so not counted. */
    @Test
    fun theFootCountsTheTasksShown() {
        val finished = oneTask.copy(name = "TASK-D", title = "Old work", state = com.example.erp.core.TaskState.DONE)
        val toConfirm = oneTask.copy(name = "TASK-C", title = "Check the pump", state = com.example.erp.core.TaskState.DONE, needsCheck = true, responsible = "worker-b")
        direct(sequenced(), TaskLists(listOf(oneTask, finished), listOf(toConfirm), listOf(toConfirm), null), reload = {})
        shown("Clear the drain")
        shown("Check the pump")
        absent("Old work")
        shown("2 open tasks.")
        compose.onAllNodes(hasText("To confirm") and hasClickAction())[0].performClick() // the chip (the card under it has the same words)
        shown("1 open task.")
    }

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun buttons(label: String) = compose.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().size
    private fun type(label: String, text: String) = reach(compose.onNode(hasSetTextAction() and hasText(label))).performTextInput(text)
    private fun back() = reach(compose.onNodeWithContentDescription("Back")).performClick()
    private fun heading(text: String) = reach(compose.onNode(hasText(text) and !hasClickAction() and SemanticsMatcher.keyIsDefined(SemanticsProperties.Heading))).assertIsDisplayed()

    /** Words that are not a heading and not a button (a tag, a line). */
    private fun words(text: String) = reach(compose.onNode(hasText(text) and !hasClickAction())).assertIsDisplayed()

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the screen's side. */
    private fun checkLayout(where: String) {
        val root = compose.onRoot().fetchSemanticsNode()
        val min = with(root.layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" has no size", node.size.width > 0 && node.size.height > 0)
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
    }

    /** Opens a task, every action it offers and leads back from each, then back to the list. */
    private fun everyAction(title: String, where: String) {
        tap(title)
        heading(title)
        checkLayout("$where / $title")
        for (action in TaskAction.entries) {
            if (buttons(action.label) == 0) continue
            tap(action.label)
            shown("${action.label} with your fingerprint")
            checkLayout("$where / $title / ${action.label}")
            tap("Back to the task")
            heading(title)
        }
        back()
        heading("Tasks")
    }

    private fun walk(palette: Palette) {
        show(palette)
        val name = palette.name
        heading("Tasks")
        checkLayout("$name / mine")
        for (title in listOf("Order safety helmets", "Fix the site office door", "Clear the drain at the Site A gate", "Send the cement stock count", "Photograph the column shuttering")) {
            everyAction(title, "$name / mine")
        }
        tap("Team")
        checkLayout("$name / team")
        for (title in listOf("Renew the generator service contract", "File the monthly safety report", "Order safety helmets")) everyAction(title, "$name / team")
        tap("Mine")
        tap("New task")
        heading("New task")
        checkLayout("$name / new task")
        tap("Do not add")
        heading("Tasks")
        // The other people of the stand-in, ending with the one who has nothing, and back to the first.
        for (person in listOf("Worker A", "Department head D", "Engineer E", "Supervisor B")) {
            tap("Person: ", substring = true)
            shown("Person: $person")
            heading("Tasks")
            checkLayout("$name / as $person")
        }
        // The result of an action and both ways back, as the department head.
        tap("Person: Supervisor B (stand-in)")
        tap("Person: Worker A (stand-in)")
        tap("Team")
        tap("Check the fire extinguishers")
        tap("Give to a person")
        tap("Worker A")
        tap("Give to a person with your fingerprint")
        shown("Given to Worker A.")
        checkLayout("$name / result")
        tap("Back to the task")
        heading("Check the fire extinguishers")
        back()
        heading("Tasks")
        tap("Signal: on (stand-in)")
        shown("No connection. This is the last copy.")
        checkLayout("$name / no connection")
    }

    private fun tap(label: String, substring: Boolean) = reach(compose.onNode(hasText(label, substring = substring) and hasClickAction())).performClick()

    @Test fun everyLinkLight() = walk(Palettes.LIGHT)

    @Test fun everyLinkDark() = walk(Palettes.DARK)

    @Test fun everyLinkOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyLinkOnATablet() = walk(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f) fun everyLinkAtDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f) fun everyLinkOutdoorAtDoubleFontSize() = walk(Palettes.OUTDOOR)

    /** The design's filter chips (D1): each keeps only what it names, in Mine and in Team, and says when that is nothing. */
    @Test
    fun theChipsCutTheListToWhatTheyNameAndSayWhenThatIsNothing() {
        show()
        heading("Today (1)")
        heading("Given by you (3)")
        // Nothing of the supervisor's own is late; one task they gave is.
        tap("Overdue")
        heading("Given by you (1)")
        shown("Clear the drain at the Site A gate")
        absent("Today (1)")
        absent("Order safety helmets")
        compose.onAllNodes(hasText("To confirm") and hasClickAction())[0].performClick() // the chip (the card under it has the same words)
        heading("To confirm (1)")
        absent("Given by you (1)")
        shown("Fix the site office door")
        tap("Today")
        heading("Today (1)")
        heading("Given by you (1)")
        shown("Send the cement stock count")
        absent("To confirm (1)")
        tap("Team")
        shown("Order safety helmets")
        shown("Send the cement stock count")
        absent("Clear the drain at the Site A gate")
        tap("Overdue")
        shown("Clear the drain at the Site A gate")
        absent("Send the cement stock count")
        tap("All")
        shown("Fix the site office door")
        // Someone with nothing: no chip could narrow anything, so there are none (the delta of 5 Dec); the page says it in words.
        for (person in listOf("Supervisor B", "Worker A", "Department head D")) tap("Person: $person (stand-in)")
        assertEquals(0, buttons("Overdue") + buttons("To confirm") + buttons("All"))
        shown("Nothing is given to you now.")
        checkLayout("chips")
    }

    /** From 840 dp the list stays at the left and the open task is at its right (D1 on a tablet). */
    @Test @Config(qualifiers = "w1100dp-h800dp")
    fun onATabletTheListStaysBesideTheOpenTask() {
        show()
        shown("A task you open is shown here.")
        tap("Order safety helmets")
        heading("Order safety helmets")
        heading("Tasks")
        tap("Fix the site office door")
        heading("Fix the site office door")
        absent("A task you open is shown here.")
        back()
        shown("A task you open is shown here.")
        checkLayout("tablet")
    }

    /** b97: a step's one fingerprint is the late signature's question (with the step it is for), never a second one. */
    @Test
    fun b97_aStepsOneFingerprintAlsoSignsItsLateDocument() {
        val a = com.example.erp.core.TeamTask("TASK-A", "Clear the drain", com.example.erp.core.TaskState.OPEN, now.toLocalDate(), responsible = "worker-a", assignedBy = "worker-a", can = setOf(TaskAction.START))
        val asked = mutableListOf<Pair<String, TaskSave>>()
        lateSigns = asked
        direct(sequenced(), TaskLists(listOf(a), emptyList(), emptyList(), null))
        tap("Clear the drain")
        tap("Start")
        tap("Start with your fingerprint")
        compose.waitUntil(5_000) { acts.size == 1 }
        assertEquals("exactly one fingerprint question", 1, asked.size)
        assertEquals("never the plain question beside it", 0, signed.size)
        val save = asked.single().second as TaskSave.Act
        assertEquals(listOf<Any?>(save.name, save.revision, save.action, save.input), acts.single())
    }

    /** On a tablet the list stays beside the page: while an answer is awaited or the fingerprint is asked, a tap on another card or on New task does nothing. */
    @Test @Config(qualifiers = "w1100dp-h800dp")
    fun onATabletNothingElseOpensWhileARequestIsOnItsWay() {
        val a = com.example.erp.core.TeamTask("TASK-A", "Clear the drain", com.example.erp.core.TaskState.OPEN, now.toLocalDate(), responsible = "worker-a", assignedBy = "worker-a", can = setOf(TaskAction.START))
        val b = a.copy(name = "TASK-B", title = "Order helmets")
        holdAct = true
        direct(sequenced(), TaskLists(listOf(a, b), emptyList(), emptyList(), null))
        tap("Clear the drain")
        tap("Start")
        tap("Start with your fingerprint")
        shown("Sending. Wait for the answer.")
        // The second card and New task are reachable at the left, and do nothing.
        tap("Order helmets")
        tap("New task")
        heading("Start")
        shown("Sending. Wait for the answer.")
        assertEquals(0, compose.onAllNodes(hasText("Order helmets") and !hasClickAction()).fetchSemanticsNodes().size)
        assertEquals(1, acts.size)
        compose.runOnUiThread { heldAct!!(TaskResult.Saved(a.copy(state = com.example.erp.core.TaskState.WORKING), "Saved. The task is now In progress.")) }
        // The answer lands on the page it was sent from, and Back to the task opens that task.
        heading("Clear the drain")
        shown("Saved. The task is now In progress.")
        tap("Back to the task")
        heading("Clear the drain")
        // The same while the fingerprint is asked.
        holdFingerprint = true
        tap("Start")
        tap("Start with your fingerprint")
        tap("Order helmets")
        heading("Start")
        assertEquals(0, compose.onAllNodes(hasText("Order helmets") and !hasClickAction()).fetchSemanticsNodes().size)
        compose.runOnUiThread { held!!(false, LockRules.missWords(1)) }
        shown("Not signed. 4 tries left.")
        tap("Order helmets")
        heading("Order helmets")
    }

    @Test
    fun finishingAsksForTheNoteFirstAndTheFingerprintSaysWhatIsSigned() {
        show()
        tap("Send the cement stock count")
        tap("Mark as done")
        tap("Mark as done with your fingerprint")
        shown("Finishing this task needs a note of what was done.")
        assertEquals("nothing incomplete is signed", emptyList<String>(), signed)
        type("What was done (needed)", "Counted 420 bags")
        tap("Mark as done with your fingerprint")
        assertEquals(listOf("Mark as done: Send the cement stock count"), signed)
        shown("Saved. The task is now Done.")
        tap("Back to the list")
        absent("Send the cement stock count")
    }

    @Test
    fun aFingerprintThatDoesNotMatchChangesNothing() {
        show()
        tap("Order safety helmets")
        tap("Start")
        fingerprintMatches = false
        tap("Start with your fingerprint")
        shown("Not signed. 4 tries left.")
        shown("Start with your fingerprint")
        back()
        heading("Order safety helmets")
        // Nothing reached the task: it is still Open, nothing was started on its history, and Start is still offered.
        words("Open")
        absent("Started")
        assertEquals(1, buttons("Start"))
    }

    @Test
    fun withoutAConnectionNothingCanBeChangedOrAdded() {
        show()
        tap("Signal: on (stand-in)")
        shown("No connection. This is the last copy. Changing a task needs a connection.")
        assertEquals(0, buttons("New task"))
        tap("Order safety helmets")
        shown("Needs a connection. Nothing can be changed now.")
        for (action in TaskAction.entries) assertEquals(action.label, 0, buttons(action.label))
    }

    /** R74 (#218 1dd261c8): a task whose trail the server keeps from this person says so, never "Nothing yet". */
    @Test
    fun aHiddenHistoryIsSaidAndNeverShownAsEmpty() {
        val hidden = com.example.erp.core.TeamTask(
            "TASK-00009", "Clear the drain at the Site A gate", com.example.erp.core.TaskState.OPEN, now.toLocalDate().plusDays(2),
            responsible = "worker-a", assignedBy = "worker-a", trailHidden = com.example.erp.core.Tasks.trailHidden("true"),
        )
        direct(TaskDraft(), TaskLists(listOf(hidden), emptyList(), emptyList(), null))
        tap("Clear the drain at the Site A gate")
        shown("The history of this task is not shown to you.")
        absent("Nothing yet.")
    }

    @Test
    fun aTaskChangedSinceItWasOpenedIsRefusedAndLookedAtAgain() {
        show()
        tap("Person: Supervisor B (stand-in)")
        tap("Renew the generator service contract")
        tap("Start")
        tap("Start with your fingerprint")
        // A retry after a lost answer lands here too, so the words never say that nothing was saved.
        shown("This task changed since you opened it; your own step may already have been saved. Look at it again.")
        absent("Nothing was changed")
        assertEquals(0, buttons("Back to the task"))
        tap("Look at it again")
        shown("Due date moved")
        shown("The supplier asked for two more days")
        tap("Start")
        tap("Start with your fingerprint")
        shown("Saved. The task is now In progress.")
        assertEquals(2, signed.size)
    }

    @Test
    fun theResponsiblePersonWorksTheTaskButCannotMoveItsDateGiveItAwayOrCancelIt() {
        show()
        tap("Person: Supervisor B (stand-in)")
        shown("Person: Worker A")
        assertEquals("a team member has no Team view", 0, buttons("Team"))
        heading("Overdue (1)")
        tap("Clear the drain at the Site A gate")
        shown("2 days late")
        for (allowed in listOf("Start", "Set to waiting", "Mark as done")) assertEquals(allowed, 1, buttons(allowed))
        for (refused in listOf("Move the due date", "Give to a person", "Cancel the task", "Confirm it is done", "Reopen")) assertEquals(refused, 0, buttons(refused))
        back()
        // R7: a task that needs a file is finished in the app too (its step's page asks for the proof); never "on the web".
        tap("Photograph the column shuttering")
        absent("on the web")
        assertEquals(1, buttons("Mark as done"))
    }

    @Test
    fun anotherPersonConfirmsWhatWasFinishedAndTheNumberFollows() {
        show()
        compose.waitForIdle()
        assertEquals(2, counts.last())
        assertEquals(2, standInTasksWaiting(now))
        heading("To confirm (1)")
        tap("Fix the site office door")
        shown("Worker C: New hinges fitted")
        tap("Confirm it is done")
        shown("This cannot be taken back here")
        tap("Confirm it is done with your fingerprint")
        assertEquals(listOf("Confirm it is done: Fix the site office door"), signed)
        shown("Confirmed.")
        tap("Back to the list")
        absent("Fix the site office door")
        compose.waitForIdle()
        assertEquals(1, counts.last())
    }

    @Test
    fun cancellingNeedsAReasonAndSaysTheTaskIsKept() {
        show()
        tap("Team")
        tap("Clear the drain at the Site A gate")
        tap("Cancel the task")
        shown("It is kept, never deleted")
        tap("Cancel the task with your fingerprint")
        shown("Please give the reason.")
        assertEquals(emptyList<String>(), signed)
        type("Reason (needed)", "Cleared by the plumber already")
        tap("Cancel the task with your fingerprint")
        assertEquals(listOf("Cancel the task: Clear the drain at the Site A gate"), signed)
        shown("Saved. The task is now Cancelled.")
    }

    @Test
    fun aManagerGivesATaskWithoutAPersonAndMovesADueDateWithAReason() {
        show()
        tap("Person: Supervisor B (stand-in)")
        tap("Person: Worker A (stand-in)")
        shown("Person: Department head D")
        tap("Team")
        shown("As department head you see the tasks of your departments, in every project")
        tap("Check the fire extinguishers")
        shown("No person yet")
        tap("Give to a person")
        tap("Give to a person with your fingerprint")
        shown("Choose the person first.")
        tap("Worker A")
        tap("Give to a person with your fingerprint")
        shown("Given to Worker A.")
        tap("Back to the list")
        tap("File the monthly safety report")
        tap("Move the due date")
        compose.pickDays(now.toLocalDate(), java.time.LocalDate.of(2026, 12, 2))
        type("Reason (needed)", "The auditor comes later")
        tap("Move the due date with your fingerprint")
        assertEquals(listOf("Give to Worker A: Check the fire extinguishers", "Move the due date to 02-Dec-26: File the monthly safety report"), signed)
        shown("The due date is now 02-Dec-26.")
        tap("Back to the task")
        shown("Due date moved from 25-Nov-26 to 02-Dec-26 by Department head D")
        shown("The auditor comes later")
    }

    @Test
    fun aNewTaskNeedsATitleIsSignedAndLandsWithItsPerson() {
        show()
        tap("New task")
        tap("Add with your fingerprint")
        shown("A task needs a title.")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Worker A")
        tap("Add with your fingerprint")
        assertEquals(listOf("Add a task for Worker A: Sweep the store room"), signed)
        shown("Added. It is in the list of Worker A.")
        tap("Back to the list")
        heading("Given by you (4)")
        shown("Sweep the store room")
    }

    @Test
    fun someoneWithNothingToDoIsToldWhatAppearsHereAndCanAddATask() {
        show()
        for (person in listOf("Supervisor B", "Worker A", "Department head D")) tap("Person: $person (stand-in)")
        shown("Nothing is given to you now. Work given to you appears here, overdue first.")
        tap("New task")
        heading("New task")
        // A team member gives tasks only to themselves and never leaves one without a person.
        shown("You")
        absent("No person yet")
        absent("Worker A")
        // Their own task can be "given" only to themselves, who have it already: the page says there is nobody else.
        type("What is to be done (needed)", "Sweep the store room")
        tap("Add with your fingerprint")
        tap("Back to the list")
        tap("Sweep the store room")
        tap("Give to a person")
        shown("There is nobody else you may give this task to.")
        assertEquals("nothing to choose, nothing to sign", 0, buttons("Give to a person with your fingerprint"))
    }

    @Test
    fun aNewTaskWhoseAnswerWasLostIsLockedKeptWhileAwayAndTriedAgainAsTheSameRequest() {
        val draft = sequenced()
        answers += TaskResult.Lost(NO_ANSWER)
        direct(draft)
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        // Leaving the page before sending keeps what was typed and its ID.
        tap("Do not add")
        tap("New task")
        tap("Add with your fingerprint") // online, but the answer is lost
        // The server knows the request by its ID (P157): Try again is the same request, and the page says so.
        shown("No answer came back, so the app cannot tell whether it was done. Tap Try again: it is the same request, so it is done only once.")
        shown("Sweep the store room")
        assertEquals("the sent task cannot be changed", 0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        assertEquals(0, buttons("Add with your fingerprint"))
        // Away in another place and back: still the same locked task.
        here = false
        compose.waitForIdle()
        here = true
        compose.waitForIdle()
        tap("New task")
        shown("No answer came back")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        tap("Try again with your fingerprint")
        shown("Added.")
        tap("Back to the list")
        // The next task is a new, empty one with a new ID.
        tap("New task")
        absent("Sweep the store room")
        type("What is to be done (needed)", "Order helmets")
        tap("Add with your fingerprint")
        assertEquals(listOf("request-id-0", "request-id-0", "request-id-1"), ids)
        assertEquals(listOf("Add a task for Worker A: Sweep the store room", "Add a task for Worker A: Sweep the store room", "Add a task for Worker A: Order helmets"), signed)
    }

    @Test
    fun aLostNewTaskCanBeDiscardedWithAWarningAndTheNextOneIsANewRequest() {
        val draft = sequenced()
        answers += TaskResult.Lost(NO_ANSWER)
        direct(draft)
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Add with your fingerprint")
        shown("The first try may already have added it: look in your list before you add it again.")
        tap("Discard")
        heading("Tasks")
        tap("New task")
        absent("Sweep the store room")
        type("What is to be done (needed)", "Order helmets")
        tap("Add with your fingerprint")
        assertEquals(listOf("request-id-0", "request-id-1"), ids)
    }

    @Test
    fun withoutAConnectionTheNewTaskPageKeepsWhatWasTypedAndOffersNoAdd() {
        show()
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Signal: on (stand-in)")
        shown("No connection: you can add it when you have signal.")
        assertEquals(0, buttons("Add with your fingerprint"))
        tap("Signal: off (stand-in)")
        shown("Sweep the store room")
        tap("Add with your fingerprint")
        shown("Added. It is in the list of Supervisor B.")
    }

    /** R80: an action without its answer may have been done; Try again sends exactly the same request, signed again. */
    @Test
    fun anActionWithoutAnAnswerIsTriedAgainAsTheSameRequest() {
        val task = com.example.erp.core.TeamTask("TASK-1", "Clear the drain", com.example.erp.core.TaskState.OPEN, now.toLocalDate(), responsible = "worker-a", assignedBy = "worker-a", revision = 3, can = setOf(TaskAction.WAIT))
        actAnswers += TaskResult.Lost(NO_ANSWER)
        direct(sequenced(), TaskLists(listOf(task), emptyList(), emptyList(), null), act = TaskResult.Saved(task.copy(state = com.example.erp.core.TaskState.WAITING), "Saved. The task is now Waiting."))
        tap("Clear the drain")
        tap("Set to waiting")
        type("Reason (needed)", "Supplier is late")
        tap("Set to waiting with your fingerprint")
        shown(NO_ANSWER)
        absent("Nothing was changed")
        // A tap right after the lost answer is the same tap twice: nothing is sent.
        tap("Try again with your fingerprint")
        assertEquals(1, acts.size)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        tap("Try again with your fingerprint")
        shown("Saved. The task is now Waiting.")
        assertEquals("the same task, version, action and input", acts[0], acts[1])
        assertEquals(listOf("Set to waiting: Clear the drain", "Set to waiting: Clear the drain"), signed)
        // No connection at all: nothing was sent, and Try again is offered too.
        tap("Back to the task")
        tap("Set to waiting")
        type("Reason (needed)", "Again")
        actAnswers += TaskResult.NoConnection
        tap("Set to waiting with your fingerprint")
        shown("No connection, so it was not sent.")
        assertEquals(1, buttons("Try again with your fingerprint"))
    }

    @Test
    fun byDefaultASmallStepIsNotSignedButATaskForSomeoneElseIs() {
        show(settings = AppSettings.DEFAULTS)
        tap("Order safety helmets")
        tap("Start")
        absent("Start with your fingerprint")
        tap("Start")
        assertEquals("a small step needs no fingerprint by default (B50)", emptyList<String>(), signed)
        tap("Back to the list")
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Worker A")
        tap("Add with your fingerprint")
        assertEquals(listOf("Add a task for Worker A: Sweep the store room"), signed)
    }

    @Test
    fun theNumberOnTheBarCountsWhatTheSettingSays() {
        assertEquals(2, standInTasksWaiting(now))
        assertEquals(1, standInTasksWaiting(now, listOf("to_confirm")))
        assertEquals(0, standInTasksWaiting(now, emptyList()))
    }

    @Test
    fun aNewTaskAlwaysHasADueDateNeverBeforeToday() {
        show()
        tap("New task")
        absent("No due date")
        // P314: a day before today cannot be tapped in the calendar; "Today" is the earliest.
        val today = now.toLocalDate()
        compose.openCalendar()
        compose.assertBlocked(today.minusDays(1), today, today)
        compose.closeCalendar()
        tap(com.example.erp.core.DayWords.TODAY)
        shown(com.example.erp.core.DayWords.dayLine(today, today))
    }

    /** The buttons are the server's `can` list, even where the app's own rules would offer more (#169 `can`). */
    @Test
    fun theButtonsAreOnlyWhatTheServerSaysCanBeDone() {
        val me = TaskPerson("worker-a", Level.MEMBER)
        val task = com.example.erp.core.TeamTask("TASK-1", "Clear the drain", com.example.erp.core.TaskState.OPEN, now.toLocalDate(), responsible = "worker-a", assignedBy = "worker-a", can = setOf(TaskAction.START))
        val byTheRules = com.example.erp.core.Tasks.allowed(me, task, setOf("worker-a"))
        assertTrue("the app's rules offer more than the server: $byTheRules", byTheRules.containsAll(listOf(TaskAction.START, TaskAction.WAIT, TaskAction.DONE)))
        direct(sequenced(), TaskLists(listOf(task), emptyList(), emptyList(), null))
        tap("Clear the drain")
        assertEquals(1, buttons(TaskAction.START.label))
        for (action in TaskAction.entries - TaskAction.START) assertEquals(action.label, 0, buttons(action.label))
    }

    /** b78: the place going while its fingerprint question is open closes that question; one not asked closes nothing. */
    @Test
    fun thePlaceGoingClosesItsOpenFingerprintQuestion() {
        var closes = 0
        FingerprintQuestion.close = { closes++ }
        try {
            holdFingerprint = true
            direct(sequenced())
            tap("New task")
            type("What is to be done (needed)", "Sweep the store room")
            tap("Add with your fingerprint")
            compose.waitForIdle()
            assertEquals(1, signed.size)
            here = false
            compose.waitForIdle()
            assertEquals(1, closes)
            assertEquals(emptyList<String>(), ids)
            // Not asking: going away closes nothing.
            holdFingerprint = false
            here = true
            compose.waitForIdle()
            here = false
            compose.waitForIdle()
            assertEquals(1, closes)
        } finally {
            FingerprintQuestion.close = {}
        }
    }

    /** A second tap while the fingerprint is asked asks nothing more and adds nothing more; the button says so. */
    @Test
    fun aSecondTapOnAddWhileTheFingerprintIsAskedDoesNothing() {
        holdFingerprint = true
        direct(sequenced())
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        val add = reach(compose.onNode(hasText("Add with your fingerprint") and hasClickAction()))
        // Two quick taps before the screen redraws, as a person's thumb does.
        val tapAdd = add.fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { tapAdd() } }
        // Redrawn: the same words, switched off, and a later tap does nothing either.
        add.assertIsNotEnabled()
        compose.runOnUiThread { tapAdd() }
        assertEquals("one question", 1, signed.size)
        assertEquals(emptyList<String>(), ids)
        compose.runOnUiThread { held!!(true, null) }
        shown("Added.")
        assertEquals("one task", 1, ids.size)
    }

    /** Second review, 30 Nov: two quick taps on "Try again" send once, also when the fingerprint answers at once. */
    @Test
    fun twoQuickTapsOnTryAgainSendTheLostTaskOnce() {
        val draft = sequenced()
        answers += TaskResult.Lost(NO_ANSWER)
        answers += TaskResult.Lost(NO_ANSWER)
        direct(draft)
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Add with your fingerprint") // the answer is lost: locked
        shown("No answer came back")
        val retry = reach(compose.onNode(hasText("Try again with your fingerprint") and hasClickAction()))
        val tapRetry = retry.fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        // Two taps before the screen redraws; the second answer is lost too, so the page stays and could be tapped again.
        compose.runOnUiThread { repeat(2) { tapRetry() } }
        compose.waitForIdle()
        assertEquals("the first send and one retry, never two", listOf("request-id-0", "request-id-0"), ids)
    }

    /** Review, 30 Nov: the second tap of a double tap on "Add" lands on "Try again" once the answer is lost; it sends nothing. */
    @Test
    fun aTapOnTryAgainRightAfterTheLostAnswerSendsNothing() {
        val draft = sequenced()
        answers += TaskResult.Lost(NO_ANSWER)
        direct(draft)
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap("Add with your fingerprint")
        tap("Try again with your fingerprint") // at once: the same double tap
        assertEquals("only the first send", listOf("request-id-0"), ids)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        tap("Try again with your fingerprint")
        shown("Added.")
        assertEquals(listOf("request-id-0", "request-id-0"), ids)
    }

    /** Owner's review, 30 Nov: a task due today, lost, and tried again after midnight goes as it was sent. */
    @Test
    fun aLostTaskDueTodayTriedAgainAfterMidnightIsSentAsItWas() {
        val draft = sequenced()
        answers += TaskResult.Lost(NO_ANSWER)
        direct(draft)
        tap("New task")
        type("What is to be done (needed)", "Sweep the store room")
        tap(com.example.erp.core.DayWords.TODAY)
        shown(com.example.erp.core.DayWords.dayLine(now.toLocalDate(), now.toLocalDate()))
        tap("Add with your fingerprint")
        shown("No answer came back")
        shownNow = now.plusDays(1).withHour(0).withMinute(5)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        tap("Try again with your fingerprint")
        absent("cannot be in the past")
        shown("Added.")
        assertEquals(listOf("request-id-0", "request-id-0"), ids)
        // Exactly what was sent the first time, still due on 30 November.
        assertEquals(2, sentTasks.size)
        assertEquals(sentTasks[0], sentTasks[1])
        assertEquals(java.time.LocalDate.of(2026, 11, 30), sentTasks[1].dueDate)
    }

    /** A7: a step on someone else's task is always signed, whatever B50 says; a miss changes nothing. */
    @Test
    fun aSupervisorsStartOnAWorkersTaskIsAlwaysSigned() {
        show(settings = AppSettings.DEFAULTS)
        tap("Team")
        tap("Clear the drain at the Site A gate")
        tap("Start")
        fingerprintMatches = false
        tap("Start with your fingerprint")
        assertEquals(listOf("Start: Clear the drain at the Site A gate"), signed)
        shown("Not signed. 4 tries left.")
        back()
        heading("Clear the drain at the Site A gate")
        absent("Started")
        assertEquals(1, buttons("Start"))
    }

    /** 2.63a: a task that needs a file is finished with a photo taken in the app; without one, nothing is signed or sent. */
    @Test
    fun aTaskThatNeedsAFileIsFinishedWithAPhotoTakenHere() {
        val task = oneTask.copy(title = "Photograph the shuttering", needsProof = com.example.erp.core.Proof.FILE, can = setOf(TaskAction.DONE))
        // Back first, then a made-up photo: a plain grey picture, no person, no place.
        val grey = android.graphics.Bitmap.createBitmap(160, 120, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(android.graphics.Color.GRAY) }
        val made = "data:image/jpeg;base64," + java.io.ByteArrayOutputStream().also { grey.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray().let { android.util.Base64.encodeToString(it, android.util.Base64.NO_WRAP) }
        val photos = ArrayDeque(listOf<String?>(null, made))
        var asked = 0
        direct(sequenced(), TaskLists(listOf(task), emptyList(), emptyList(), null), photo = { done -> asked++; done(photos.removeFirst()) })
        tap("Photograph the shuttering")
        absent("finish it on the web")
        tap("Mark as done")
        shown(PHOTO_NEEDED)
        tap("Mark as done with your fingerprint")
        shown("Finishing this task needs a file or a photo.")
        assertTrue("nothing signed without the photo", signed.isEmpty())
        assertTrue(acts.isEmpty())
        // Back from the camera: still no photo.
        tap("Take a photo")
        shown(PHOTO_NEEDED)
        tap("Take a photo")
        shown(PHOTO_TAKEN)
        // Should-fix 2: the photo itself is shown, from memory.
        compose.waitUntil(5_000) { compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("The proof of the work")).fetchSemanticsNodes().isNotEmpty() }
        assertEquals(1, buttons("Take a new photo"))
        assertTrue("48 dp", reach(compose.onNode(hasText("Take a new photo") and hasClickAction())).fetchSemanticsNode().boundsInRoot.height >= 48 * compose.density.density - 1)
        tap("Mark as done with your fingerprint")
        assertEquals(2, asked)
        assertEquals(listOf("Mark as done with a photo: Photograph the shuttering"), signed)
        val input = acts.single()[3] as com.example.erp.core.TaskInput
        assertEquals(made, input.photo)
        assertTrue(input.hasFile)
        // No answer: Try again sends exactly the same, the same photo.
        shown("No connection")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3))
        tap("Try again with your fingerprint")
        assertEquals(acts[0], acts[1])
    }

    /**
     * R7 (core R91, R92): a task that needs a file is finished with a picture chosen on the phone: a file too big, or one
     * that is no picture, is said and never signed or sent; the picture goes as its data URL. Never "on the web".
     */
    @Test
    fun aTaskThatNeedsAFileIsFinishedWithAChosenFile() {
        val task = oneTask.copy(title = "Photograph the shuttering", needsProof = com.example.erp.core.Proof.FILE, can = setOf(TaskAction.DONE))
        val png = com.example.erp.core.Tasks.fileUrl("image/png", "made up".toByteArray())
        val picks = ArrayDeque(listOf(null, ChosenFile("big.jpg", null, com.example.erp.core.Tasks.FILE_TOO_BIG),
            ChosenFile("report.pdf", null, com.example.erp.core.Tasks.FILE_NOT_TAKEN), ChosenFile("site.png", png)))
        direct(sequenced(), TaskLists(listOf(task), emptyList(), emptyList(), null), file = { done -> done(picks.removeFirst()) })
        tap("Photograph the shuttering")
        absent("on the web")
        tap("Mark as done")
        shown(PHOTO_NEEDED)
        assertEquals("no camera here: only the file", 0, buttons("Take a photo"))
        tap("Choose a file")
        shown(PHOTO_NEEDED)
        tap("Choose a file")
        shown(com.example.erp.core.Tasks.FILE_TOO_BIG)
        tap("Choose a file")
        shown(com.example.erp.core.Tasks.FILE_NOT_TAKEN)
        assertTrue("a refused file is never signed", signed.isEmpty())
        tap("Choose a file")
        shown(fileChosen("site.png"))
        assertTrue("48 dp", reach(compose.onNode(hasText("Choose another file") and hasClickAction())).fetchSemanticsNode().boundsInRoot.height >= 48 * compose.density.density - 1)
        tap("Mark as done with your fingerprint")
        assertEquals(listOf("Mark as done with a photo: Photograph the shuttering"), signed)
        val input = acts.single()[3] as com.example.erp.core.TaskInput
        assertEquals(png, input.photo)
        assertTrue(input.hasFile)
    }

    /**
     * R7 (Opus review): the picker offers only the pictures today's server takes; a file is read at most one byte past
     * the limit (a bigger one is said, never cut and sent); a file that is no picture is refused before any fingerprint.
     */
    @Test
    fun theChosenFileIsAPictureReadWithinTheCap() {
        assertEquals(listOf("image/jpeg", "image/png", "image/webp"), PICKED_TYPES.toList())
        val bytes = ByteArray(1000) { 1 }
        assertEquals(10, upTo(java.io.ByteArrayInputStream(bytes), 10).size)
        assertEquals(1000, upTo(java.io.ByteArrayInputStream(bytes), 5000).size)
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        val big = java.io.File(app.cacheDir, "big.jpg").apply { writeBytes(ByteArray(com.example.erp.core.Tasks.FILE_MAX_BYTES + 10)) }
        assertEquals(com.example.erp.core.Tasks.FILE_TOO_BIG, chosenFile(app, android.net.Uri.fromFile(big)).problem)
        val text = java.io.File(app.cacheDir, "notes.txt").apply { writeText("made up") }
        val read = chosenFile(app, android.net.Uri.fromFile(text))
        assertEquals(com.example.erp.core.Tasks.FILE_NOT_TAKEN, read.problem)
        assertEquals(null, read.dataUrl)
        big.delete()
        text.delete()
    }

    /** 2.63b: the finished tasks, a page at a time; one opened from there goes back to them; a failure says why. */
    @Test
    fun theFinishedListIsReadAPageAtATimeAndATaskOpensFromIt() {
        val day = now.toLocalDate().minusDays(1)
        val first = oneTask.copy(name = "TASK-F1", title = "Fixed the gate", state = com.example.erp.core.TaskState.DONE, completedOn = day, can = emptySet())
        val second = first.copy(name = "TASK-F2", title = "Cleared the drain")
        val reads = mutableListOf<Pair<Boolean, Int>>()
        val pages = ArrayDeque(listOf(
            Triple(com.example.erp.core.FinishedPage(listOf(first), 2, 30), "", false),
            Triple(null, "Tasks are not open to you. Ask your admin.", false),
            Triple(com.example.erp.core.FinishedPage(listOf(second), 2, 30), "", false),
        ))
        direct(sequenced(), TaskLists(listOf(oneTask, first, second), emptyList(), emptyList(), null), finished = { team, start, done -> reads += team to start; done(pages.removeFirst()) })
        tap("Finished tasks")
        heading("Finished tasks")
        shown("Finished in the last 30 days, newest first: 2.")
        shown("Finished 29-Nov-26")
        tap("Show more")
        shown("Tasks are not open to you. Ask your admin.")
        shown("Fixed the gate")
        tap("Try again")
        shown("Cleared the drain")
        absent("Show more")
        assertEquals(listOf(false to 0, false to 1, false to 1), reads)
        tap("Fixed the gate")
        heading("Fixed the gate")
        back()
        heading("Finished tasks")
        tap("Back to the list")
        heading("Tasks")
    }

    /** Should-fix 3 and later 4: an older reading's answer is dropped; the next page starts after the last one; an empty page ends "Show more". */
    @Test
    fun theFinishedListTakesOnlyTheNewestAnswerAndStopsAtAnEmptyPage() {
        val day = now.toLocalDate().minusDays(1)
        val first = oneTask.copy(name = "TASK-F1", title = "Fixed the gate", state = com.example.erp.core.TaskState.DONE, completedOn = day, can = emptySet())
        val stale = first.copy(name = "TASK-OLD", title = "An older answer")
        val waiting = mutableListOf<Pair<Int, (Triple<com.example.erp.core.FinishedPage?, String, Boolean>) -> Unit>>()
        direct(sequenced(), TaskLists(listOf(oneTask), emptyList(), emptyList(), null), finished = { _, start, done -> waiting += start to done })
        tap("Finished tasks")
        back()
        tap("Finished tasks")
        compose.waitForIdle()
        assertEquals(listOf(0, 0), waiting.map { it.first })
        // The answer to the second reading, then the late one to the first: only the second is shown.
        compose.runOnUiThread { waiting[1].second(Triple(com.example.erp.core.FinishedPage(listOf(first), 5, 30), "", false)) }
        compose.runOnUiThread { waiting[0].second(Triple(com.example.erp.core.FinishedPage(listOf(stale), 9, 30), "", false)) }
        shown("Fixed the gate")
        absent("An older answer")
        shown("newest first: 5.")
        tap("Show more")
        compose.waitForIdle()
        assertEquals("after the one shown", 1, waiting[2].first)
        // An empty page: nothing more to show, whatever the total said.
        compose.runOnUiThread { waiting[2].second(Triple(com.example.erp.core.FinishedPage(emptyList(), 5, 30), "", false)) }
        compose.waitForIdle()
        absent("Show more")
    }
}
