package com.example.erp.app

import androidx.activity.ComponentActivity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.StateRestorationTester
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.ChatThread
import com.example.erp.core.Format
import com.example.erp.core.Message
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Room
import com.example.erp.core.RoomKind
import com.example.erp.core.RoomRead
import com.example.erp.core.SendResult
import com.example.erp.core.Space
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
 * The chat screens against their stand-in: every space, room, conversation, new conversation and "Make a task" opens
 * and leads back, in every look, at phone and tablet width and at double font size; and the rules show on screen.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ChatScreensTest {
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private val now = LocalDateTime.of(2026, 11, 30, 12, 0)
    private var count = -1
    private var opened = 0

    /** What the fingerprint question was asked to sign, in order; and whether the pretend finger matches. */
    private val signed = mutableListOf<String>()
    private var fingerprintMatches = true
    private var holdFingerprint: (((Boolean, String?) -> Unit) -> Unit)? = null
    private val sign: (String, (Boolean, String?) -> Unit) -> Unit = { what, done ->
        signed += what
        holdFingerprint?.invoke(done) ?: done(fingerprintMatches, if (fingerprintMatches) null else "Not recognised. Nothing was signed.")
    }

    /** Each test has its own "Make a task" drafts; the stand-in's file-level ones would carry a task from one test into the next. */
    private val drafts = ChatTaskDrafts()

    /** False plays "in another place": Chat is left altogether. */
    private var here by mutableStateOf(true)

    private fun show(palette: Palette = Palettes.LIGHT, open: String? = null) {
        compose.setContent { ErpTheme(palette) { ChatPreviewScreen(now, open, onOpened = { opened += 1 }, onCount = { count = it }, sign = sign, drafts = drafts) } }
    }

    private fun backs() = compose.onAllNodesWithContentDescription("Back").fetchSemanticsNodes().size

    /** Scrolled to as a person would; something outside any scrolling area is simply where it is. */
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    private fun tap(label: String, substring: Boolean = false) = reach(compose.onNode(hasText(label, substring) and hasClickAction())).performClick()

    /** The first text that cannot be tapped: the page's heading comes before a message that says the same. */
    private fun heading(text: String, substring: Boolean = false) = reach(compose.onAllNodes(hasText(text, substring) and !hasClickAction())[0]).assertIsDisplayed()

    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    private fun back() = reach(compose.onNodeWithContentDescription("Back")).performClick()

    /** The phone's own back (gesture or button), after the last tap has settled. */
    private fun systemBack() {
        compose.waitForIdle()
        compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
    }

    private fun tapFirst(label: String) = reach(compose.onAllNodes(hasText(label) and hasClickAction())[0]).performClick()

    private fun nodes(label: String) = compose.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().size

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

    private val rooms = mapOf("Head office" to listOf("Engineering", "Site rules"), "Project 1" to listOf("Site A", "Stores"))
    private val threads = mapOf(
        "Engineering" to listOf("Revised drawings for block B"),
        "Site rules" to listOf("Helmets and safety shoes"),
        "Site A" to listOf("The concrete arrives at 11:00", "Incident: a worker slipped", "Water tanker comes on Monday"),
    )

    private fun walk(palette: Palette, wide: Boolean) {
        show(palette)
        val name = "${palette.name}${if (wide) " wide" else ""}"
        heading("Chat")
        shown(CHAT_NOT_PRIVATE)
        checkLayout("$name / chat")
        if (wide) shown("Choose a conversation on the left.")
        for ((space, inside) in rooms) {
            tap(space)
            heading(space)
            checkLayout("$name / space $space")
            for (room in inside) {
                tap(room)
                heading(room)
                checkLayout("$name / room $room")
                for (thread in threads[room].orEmpty()) {
                    tap(thread, substring = true)
                    heading(thread, substring = true)
                    checkLayout("$name / thread $thread")
                    if (!wide) back()
                }
                if (room == "Site A") {
                    // A new conversation, and back without starting it.
                    tap("Start a new conversation")
                    heading("New conversation")
                    checkLayout("$name / new conversation")
                    // On a tablet only the list on the left has a Back; the phone's back leaves the new conversation.
                    assertEquals(1, backs())
                    systemBack()
                    heading("Site A")
                    // "Make a task" leads to its confirm page, which says what it will do; the stand-in only says so.
                    tap("The concrete arrives at 11:00", substring = true)
                    tapFirst("Make a task")
                    shown("This creates a task in Tasks with this message as its source.")
                    checkLayout("$name / make a task")
                    assertEquals(1, backs())
                    tap("Store keeper, M. Example")
                    tap("Make the task with your fingerprint")
                    shown(STAND_IN_TASK)
                    checkLayout("$name / task made")
                    if (!wide) back()
                }
                back() // to the space
                heading(space)
            }
            back() // to the list
            heading("Chat")
        }
    }

    @Test fun everyLinkLight() = walk(Palettes.LIGHT, wide = false)

    @Test fun everyLinkDark() = walk(Palettes.DARK, wide = false)

    @Test fun everyLinkOutdoor() = walk(Palettes.OUTDOOR, wide = false)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyLinkOnATablet() = walk(Palettes.LIGHT, wide = true)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyLinkOnATabletInTheDark() = walk(Palettes.DARK, wide = true)

    @Test @Config(fontScale = 2.0f) fun everyLinkAtDoubleFontSize() = walk(Palettes.LIGHT, wide = false)

    @Test @Config(fontScale = 2.0f) fun everyLinkOutdoorAtDoubleFontSize() = walk(Palettes.OUTDOOR, wide = false)

    @Test
    fun onlyTheRoomsThePersonIsInAreShownAndUnreadFollowsWhatIsRead() {
        show()
        compose.waitForIdle()
        // Walk R12: the bar's number is what the spaces show added up (no notices room, walk R14).
        assertEquals("the bar: 2 in Site A; a room the person is not in does not count", 2, count)
        absent("Notices")
        reach(compose.onNode(hasText("Head office") and hasClickAction())).assertIsDisplayed()
        assertEquals("Head office has nothing new", 1, compose.onAllNodes(hasText("new", substring = true) and hasClickAction()).fetchSemanticsNodes().size)
        absent("Project 2")
        tap("Head office")
        absent("Accounts")
        back()
        reach(compose.onNode(hasText("Project 1") and hasText("2 new") and hasClickAction())).assertIsDisplayed()
        tap("Project 1")
        reach(compose.onNode(hasText("Site A") and hasText("2 new") and hasClickAction())).assertIsDisplayed()
        tap("Site A")
        // Open first, then the archived one under its heading, marked in words.
        heading("Archived")
        reach(compose.onNode(hasText("Water tanker comes on Monday.") and hasText("Archived") and hasClickAction())).assertIsDisplayed()
        tap("The concrete arrives at 11:00", substring = true)
        back()
        compose.waitForIdle()
        absent("2 new")
        assertEquals(0, count)
    }

    @Test
    fun aMessageWaitsWithoutSignalAndAReplyBringsAnArchivedConversationBack() {
        show()
        tap("Project 1")
        tap("Site A")
        tap("The concrete arrives at 11:00", substring = true)
        // Walk F2: Send is always there, switched off while there is nothing to send.
        compose.onNode(hasText("Send") and hasClickAction()).assertIsNotEnabled()
        reach(compose.onNode(hasSetTextAction())).performTextInput("On my way")
        tap("Send")
        shown("On my way")
        absent("Waiting to send")
        tap("Signal: on (stand-in)")
        reach(compose.onNode(hasSetTextAction())).performTextInput("I have it")
        tap("Send")
        shown("Waiting to send")
        // A message still waiting cannot become a task: every other message (four) has the button.
        assertEquals(4, nodes("Make a task"))
        tap("Signal: off (stand-in)")
        absent("Waiting to send")
        back()
        reach(compose.onNode(hasText("You: I have it", substring = true) and hasClickAction())).assertIsDisplayed()
        // The archived conversation: said so, and a reply brings it back to the open ones.
        tap("Water tanker comes on Monday.")
        shown("Archived: quiet for 72 hours.")
        reach(compose.onNode(hasSetTextAction())).performTextInput("Still needed?")
        tap("Send")
        absent("Archived: quiet")
        back()
        absent("Quiet for 72 hours")
        // A new conversation: no button until something is typed; then it opens, and is in the list.
        tap("Start a new conversation")
        compose.onNode(hasText("Start the conversation") and hasClickAction()).assertIsNotEnabled()
        reach(compose.onNode(hasSetTextAction())).performTextInput("Crane needed on Tuesday")
        tap("Start the conversation")
        heading("Crane needed on Tuesday")
        back()
        reach(compose.onNode(hasText("Crane needed on Tuesday") and hasClickAction())).assertIsDisplayed()
    }

    @Test
    fun aRoomCanBeReadButNotWrittenWhenTheServerSaysSo() {
        show()
        tap("Head office")
        tap("Site rules")
        shown("Only the company posts in this room.")
        assertEquals(0, nodes("Start a new conversation"))
        tap("Helmets and safety shoes", substring = true)
        shown("Only the company posts in this room.")
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        // A department room the person may write in has the writing line.
        back()
        back()
        tap("Engineering")
        tap("Revised drawings for block B", substring = true)
        assertEquals(1, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun makeATaskIsForManagersOnlyAndNeedsAConnection() {
        show()
        tap("Project 1")
        tap("Site A")
        tap("The concrete arrives at 11:00", substring = true)
        assertEquals(3, nodes("Make a task"))
        tap("Manager: yes (stand-in)")
        assertEquals(0, nodes("Make a task"))
        tap("Manager: no (stand-in)")
        tap("Signal: on (stand-in)")
        tapFirst("Make a task")
        shown("Needs a connection. No task is made now.")
        assertEquals(0, nodes("Make the task with your fingerprint"))
        tap("Do not make a task")
        heading("The concrete arrives at 11:00", substring = true)
        absent(STAND_IN_TASK)
    }

    @Test
    fun thePhonesBackLeadsOneStepBackEachTime() {
        show()
        tap("Project 1")
        tap("Site A")
        tap("The concrete arrives at 11:00", substring = true)
        tapFirst("Make a task")
        shown("This creates a task")
        systemBack()
        heading("The concrete arrives at 11:00", substring = true)
        systemBack()
        heading("Site A")
        tap("Start a new conversation")
        systemBack()
        heading("Site A")
        systemBack()
        heading("Project 1")
        systemBack()
        heading("Chat")
    }

    @Test
    fun anAlertForOneRoomOpensThatRoom() {
        show(open = "p1-site-a")
        compose.waitForIdle()
        heading("Site A")
        reach(compose.onNodeWithContentDescription("Back")).assertIsDisplayed()
        absent("Head office")
        assertEquals(1, opened)
    }

    @Test
    fun anAlertForARoomThatIsNotThereLeavesTheList() {
        show(open = "ho-accounts")
        compose.waitForIdle()
        heading("Chat")
        assertEquals(1, opened)
    }

    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun aTabletShowsTheListAndTheConversationSideBySide() {
        show()
        tap("Project 1")
        tap("Site A")
        tap("The concrete arrives at 11:00", substring = true)
        // The card stays on the left; the conversation with its writing line is on the right.
        reach(compose.onNode(hasText("The concrete arrives at 11:00, keep the east gate free.") and hasClickAction())).assertIsDisplayed()
        assertEquals(1, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        shown("Start a new conversation")
    }

    /** ChatScreen with the test's own answers, to play what the stand-in never says (a refusal, a lost answer). */
    private fun showScreen(sendAnswers: MutableList<SendResult>, taskAnswers: MutableList<TaskResult>, calls: MutableList<String>, more: List<Message> = emptyList()) {
        var n = 0
        val thread = ChatThread("t", listOf(Message("m", "Engineer", false, "Pour on Friday?", now.minusMinutes(5))) + more)
        val spaces = listOf(Space("p1", "Project 1", listOf(Room("r", "Site A", RoomKind.DEPARTMENT, member = true, mayPost = true, threads = listOf(thread)))))
        val actions = ChatActions(
            opened = {},
            send = { _, _, text, clientId -> calls += "send $text $clientId"; sendAnswers.removeAt(0) },
            delete = {},
            sign = sign,
            makeTask = { task -> calls += "task ${task.chatRoom} ${task.chatEvent} ${task.requestId} ${task.responsible} ${task.dueDate}"; taskAnswers.removeAt(0) },
            newId = { n += 1; "id$n" },
        )
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                if (here) ChatScreen(spaces, now, online = true, manager = true, people = standInTaskPeople, actions = actions, asked = "r", drafts = drafts) else Text("Another place")
            }
        }
        tap("Pour on Friday?")
    }

    /** P406: what the room says now, and the rooms or conversations told as opened. */
    private var room by mutableStateOf<Room?>(Room("r", "Site A", RoomKind.DEPARTMENT, member = true, mayPost = true))
    private var online by mutableStateOf(true)
    private val told = mutableListOf<String>()

    private fun showRoom(show: (@Composable () -> Unit) -> Unit = { compose.setContent(it) }) {
        val actions = ChatActions(
            opened = { told += it }, send = { _, _, _, _ -> SendResult.NotSent("stand-in") }, delete = {}, sign = sign, makeTask = { TaskResult.Saved(null, "stand-in") },
        )
        val other = Room("o", "Stores", RoomKind.DEPARTMENT, member = true, mayPost = true, threads = listOf(ChatThread("x", listOf(Message("x", "Keeper", false, "Cement is here", now)))))
        show {
            ErpTheme(Palettes.LIGHT) { ChatScreen(listOf(Space("p1", "Project 1", listOfNotNull(room, other))), now, online = online, manager = false, people = emptyMap(), actions = actions) }
        }
        tap("Project 1")
    }

    private val texts = listOf(ROOM_READING, ROOM_NOT_READ, ROOM_EMPTY)

    /** The agreed table: which one text a room that shows nothing has. */
    private fun checkTable() {
        for (signal in listOf(true, false)) for (read in RoomRead.entries) {
            online = signal
            room = room!!.copy(read = read)
            compose.waitForIdle()
            val expected = when {
                read == RoomRead.WHOLE -> ROOM_EMPTY
                read == RoomRead.READING && signal -> ROOM_READING
                else -> ROOM_NOT_READ
            }
            shown(expected)
            for (text in texts - expected) absent(text)
            if (signal) absent("No connection.") else shown("No connection. You can read the last")
        }
    }

    @Test
    fun p406TheRoomListSaysWhyARoomShowsNothing() {
        showRoom()
        checkTable()
    }

    @Test
    fun p406TheRoomPageSaysWhyItShowsNothing() {
        showRoom()
        tap("Site A")
        checkTable()
    }

    /** P406: something is shown and more is being read, or could not be: nothing changes. */
    @Test
    fun p406ARoomThatShowsSomethingSaysNothingMore() {
        room = room!!.copy(threads = listOf(ChatThread("t", listOf(Message("t", "Engineer", false, "Pour on Friday?", now)))))
        showRoom()
        for (page in listOf("the list", "the room")) {
            if (page == "the room") tap("Site A")
            for (read in RoomRead.entries) {
                room = room!!.copy(read = read)
                compose.waitForIdle()
                shown("Pour on Friday?")
                for (text in texts) absent(text)
            }
        }
    }

    /** P406: "tries again by itself" is true: on opening the room, when the signal returns, and at the growing waits; never for a room that is read. */
    @Test
    fun p406ARoomNotReadIsReadAgainByItself() {
        var clock = 1_000_000L
        Recover.reset()
        Recover.clock = { clock }
        Recover.known(true)
        fun pass(after: Long) {
            compose.waitForIdle()
            Recover.tick(open = true)
            clock += after
            Recover.tick(open = true)
            compose.waitForIdle()
        }
        try {
            showRoom()
            tap("Site A")
            compose.waitForIdle()
            assertEquals("opened", listOf("r"), told)
            pass(400_000)
            assertEquals("read: not asked again", listOf("r"), told)
            room = room!!.copy(read = RoomRead.NOT_YET)
            pass(5_000)
            assertEquals("after 5 s", 2, told.size)
            pass(5_000)
            assertEquals("the waits grow", 2, told.size)
            clock += 10_000
            Recover.tick(open = true)
            compose.waitForIdle()
            assertEquals("after 15 s", 3, told.size)
            Recover.network(false)
            Recover.network(true)
            pass(2_000)
            assertEquals("the signal is back", List(4) { "r" }, told)
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    /** P406: the open conversation and the typed text stay while the restarted list lacks it; its new messages show. */
    @Test
    fun p406TheOpenConversationAndTheTypedTextStayOverARestart() {
        val thread = ChatThread("t", listOf(Message("t", "Engineer", false, "Pour on Friday?", now)))
        room = room!!.copy(threads = listOf(thread))
        showRoom()
        tap("Site A")
        tap("Pour on Friday?")
        reach(compose.onNode(hasSetTextAction())).performTextInput("On my way")
        for (read in listOf(RoomRead.READING, RoomRead.NOT_YET, RoomRead.PART)) {
            room = room!!.copy(threads = emptyList(), read = read, open = listOf(ChatThread("t", listOf(Message("n", "Keeper", false, "Gate is open", now)))))
            compose.waitForIdle()
            heading("Pour on Friday?")
            shown("Gate is open")
            assertEquals("$read", 1, typed("On my way"))
        }
        room = room!!.copy(threads = listOf(thread), read = RoomRead.WHOLE, open = emptyList())
        compose.waitForIdle()
        heading("Pour on Friday?")
        assertEquals("back in the list", 1, typed("On my way"))
    }

    /** P406: the room was read to its start and the list still lacks it, but its own timeline has it: it stays open, with the text. */
    @Test
    fun p406AConversationItsOwnTimelineStillHasStaysOpen() {
        val first = Message("t", "Engineer", false, "Pour on Friday?", now)
        room = room!!.copy(threads = listOf(ChatThread("t", listOf(first))))
        showRoom()
        tap("Site A")
        tap("Pour on Friday?")
        reach(compose.onNode(hasSetTextAction())).performTextInput("On my way")
        room = room!!.copy(threads = emptyList(), read = RoomRead.WHOLE, open = listOf(ChatThread("t", listOf(first))))
        compose.waitForIdle()
        heading("Pour on Friday?")
        assertEquals(1, typed("On my way"))
    }

    /** P406: kept open, it shows no answer the server deleted, no sent message twice, and everything by its time. */
    @Test
    fun p406AConversationKeptOpenShowsWhatItsOwnTimelineHas() {
        val first = Message("t", "Engineer", false, "Pour on Friday?", now.minusMinutes(9))
        val deleted = Message("d", "Keeper", false, "Wrong room", now.minusMinutes(8))
        val mine = Message("c1", "Me", true, "I have it", now.minusMinutes(5), waiting = true, clientId = "c1")
        val sent = mine.copy(id = "e1", waiting = false, clientId = null)
        val older = Message("o", "Keeper", false, "Gate is open", now.minusMinutes(7))
        room = room!!.copy(threads = listOf(ChatThread("t", listOf(first, deleted, mine))))
        showRoom()
        tap("Site A")
        tap("Pour on Friday?")
        compose.waitForIdle() // the conversation is open before its room changes
        fun top(text: String) = compose.onNodeWithText(text).fetchSemanticsNode().positionInRoot.y
        // Its own timeline does not reach back to the first message yet.
        room = room!!.copy(threads = emptyList(), read = RoomRead.PART, open = listOf(ChatThread("t", listOf(sent, older))))
        compose.waitForIdle()
        assertEquals("once", 1, compose.onAllNodesWithText("I have it").fetchSemanticsNodes().size)
        assertTrue("by time", top("Wrong room") < top("Gate is open") && top("Gate is open") < top("I have it"))
        room = room!!.copy(open = listOf(ChatThread("t", listOf(first, older, sent))))
        compose.waitForIdle()
        absent("Wrong room")
        shown("I have it")
    }

    /** P406: a pass asks only for the opened conversation that failed, not for its room, which is fine. */
    @Test
    fun p406APassReadsOnlyWhatFailed() {
        val clock = 1_000_000L
        Recover.reset()
        Recover.clock = { clock }
        try {
            room = room!!.copy(read = RoomRead.PART, failed = setOf("t"), threads = listOf(ChatThread("t", listOf(Message("t", "Engineer", false, "Pour on Friday?", now)))))
            showRoom()
            compose.waitForIdle()
            Recover.arrived()
            Recover.tick(open = true)
            compose.waitForIdle()
            assertEquals(listOf("t"), told)
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    /** P406: a conversation deleted, one missing once the room was read to its start, and a room left close it; the typed text goes. */
    @Test
    fun p406AConversationReallyGoneStillClosesAndDropsTheText() {
        val thread = ChatThread("t", listOf(Message("t", "Engineer", false, "Pour on Friday?", now)))
        val whole = room!!.copy(threads = listOf(thread))
        room = whole
        showRoom()
        tap("Site A")
        tap("Pour on Friday?")
        for (gone in listOf(whole.copy(threads = emptyList(), read = RoomRead.PART, gone = setOf("t")), whole.copy(threads = emptyList()), null)) {
            reach(compose.onNode(hasSetTextAction())).performTextInput("On my way")
            assertEquals(1, typed("On my way"))
            room = gone
            compose.waitForIdle()
            assertEquals("closed: $gone", 0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
            // Closed is closed: there again, it opens only when it is tapped.
            room = whole
            compose.waitForIdle()
            assertEquals("still closed: $gone", 0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
            tap("Pour on Friday?")
            compose.waitForIdle()
            assertEquals("open again: $gone", 1, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
            assertEquals("the text is gone: $gone", 0, typed("On my way"))
        }
    }

    /** P406: closed, then the list restarts: a conversation that is gone does not come back from its old copy. */
    @Test
    fun p406AConversationThatClosedStaysClosedWhenTheListRestarts() {
        val thread = ChatThread("t", listOf(Message("t", "Engineer", false, "Pour on Friday?", now)))
        val whole = room!!.copy(threads = listOf(thread))
        room = whole
        showRoom()
        tap("Site A")
        for (gone in listOf(whole.copy(threads = emptyList(), read = RoomRead.PART, gone = setOf("t")), whole.copy(threads = emptyList()), null)) {
            tap("Pour on Friday?")
            compose.waitForIdle()
            assertEquals("open: $gone", 1, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
            room = gone
            compose.waitForIdle()
            // The restarted list knows nothing yet, nor that it was deleted.
            room = whole.copy(threads = emptyList(), read = RoomRead.READING)
            compose.waitForIdle()
            assertEquals("no reply box: $gone", 0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
            absent("Pour on Friday?")
            shown(ROOM_READING)
            room = whole
            compose.waitForIdle()
        }
    }

    /** P406: the app was restored with a conversation open and its room comes a moment later: it still opens by itself. */
    @Test
    fun p406ARestoredConversationOpensOnceItArrives() {
        val whole = room!!.copy(threads = listOf(ChatThread("t", listOf(Message("t", "Engineer", false, "Pour on Friday?", now)))))
        room = whole
        val app = StateRestorationTester(compose)
        // The room is away from the moment the old page is gone, not before: that would be a room left.
        showRoom { page ->
            app.setContent {
                page()
                DisposableEffect(Unit) { onDispose { room = null } }
            }
        }
        tap("Site A")
        tap("Pour on Friday?")
        compose.waitForIdle()
        assertEquals("open", 1, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        app.emulateSavedInstanceStateRestore()
        compose.waitForIdle()
        for (read in listOf(RoomRead.READING, RoomRead.PART)) {
            room = whole.copy(threads = emptyList(), read = read)
            compose.waitForIdle()
            assertEquals("not there yet: $read", 0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        }
        room = whole
        compose.waitForIdle()
        assertEquals("open again", 1, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        heading("Pour on Friday?")
    }

    /** P406: a conversation just started has only the phone's own ID; when the server's takes its place it closes as before. */
    @Test
    fun p406AConversationJustStartedIsNotKeptUnderItsOldId() {
        val mine = Message("c1", "Me", true, "Pour on Friday?", now, waiting = true, clientId = "c1")
        room = room!!.copy(threads = listOf(ChatThread("c1", listOf(mine))), read = RoomRead.PART)
        showRoom()
        tap("Site A")
        tap("Pour on Friday?")
        assertEquals(1, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        room = room!!.copy(threads = listOf(ChatThread("e1", listOf(mine.copy(id = "e1", waiting = false, clientId = null)))))
        compose.waitForIdle()
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
    }

    private fun typed(text: String) = compose.onAllNodes(hasSetTextAction() and hasText(text)).fetchSemanticsNodes().size

    private fun idOf(call: String) = call.substringAfterLast(' ')

    @Test
    fun aRefusedMessageKeepsItsTextAndItsClientId() {
        val calls = mutableListOf<String>()
        val answers = mutableListOf<SendResult>(SendResult.NotSent("the room is closed."), SendResult.Accepted("t"), SendResult.NotSent("too long."), SendResult.Accepted("t"))
        showScreen(answers, mutableListOf(), calls)
        reach(compose.onNode(hasSetTextAction())).performTextInput("On my way")
        tap("Send")
        // Refused: the text stays, the reason is said, and trying again is the same message.
        shown("Not sent: the room is closed.")
        assertEquals(1, typed("On my way"))
        tap("Send")
        assertEquals(idOf(calls[0]), idOf(calls[1]))
        // Taken: the text goes, and the next message is a new one.
        absent("Not sent")
        assertEquals(0, typed("On my way"))
        reach(compose.onNode(hasSetTextAction())).performTextInput("Next")
        tap("Send")
        shown("Not sent: too long.")
        assertTrue(idOf(calls[2]) != idOf(calls[0]))
        // Changed text after a refusal is a new message, with a new client ID.
        reach(compose.onNode(hasSetTextAction())).performTextInput(" please")
        absent("Not sent")
        tap("Send")
        assertEquals("send Next please", calls[3].substringBeforeLast(' '))
        assertTrue(idOf(calls[3]) != idOf(calls[2]))
    }

    @Test
    fun aMessageThatWasNotSentCanBeTriedAgainWithoutSignalAndThenGoes() {
        show()
        tap("Head office")
        tap("Engineering")
        tap("Revised drawings for block B", substring = true)
        shown("Not sent: the chat did not take it.")
        assertEquals("not on a message the server does not have", 2, nodes("Make a task"))
        tap("Signal: on (stand-in)")
        tap("Try again")
        absent("Not sent")
        shown("Waiting to send")
        assertEquals("one message, not two", 1, compose.onAllNodesWithText("Can we meet at 15:00?").fetchSemanticsNodes().size)
        tap("Signal: off (stand-in)")
        absent("Waiting to send")
        assertEquals(3, nodes("Make a task"))
    }

    @Test
    fun aMessageThatWasNotSentCanBeDeleted() {
        show()
        tap("Head office")
        tap("Engineering")
        tap("Revised drawings for block B", substring = true)
        tap("Delete")
        absent("Can we meet at 15:00?")
        absent("Not sent")
        shown("Thanks, I will check them today.")
    }

    @Test
    fun aTaskIsSignedAndKeepsItsRequestIdUntilSaved() {
        val calls = mutableListOf<String>()
        val answers = mutableListOf(TaskResult.NoConnection, TaskResult.Saved(null, "Made: a task for Engineer."))
        showScreen(mutableListOf(), answers, calls)
        tapFirst("Make a task")
        // Nobody is chosen for the person, not even the message's writer; nothing incomplete is signed.
        tap("Make the task with your fingerprint")
        shown("Choose who does it.")
        assertEquals(emptyList<String>(), signed)
        // The due date never goes before today (P314: an earlier day cannot be tapped in the calendar).
        val today = now.toLocalDate()
        compose.openCalendar()
        compose.assertBlocked(today.minusDays(1), today, today)
        compose.closeCalendar()
        tap(com.example.erp.core.DayWords.TODAY)
        shown(com.example.erp.core.DayWords.dayLine(today, today))
        tap(com.example.erp.core.DayWords.TOMORROW)
        shown(com.example.erp.core.DayWords.dayLine(today.plusDays(1), today))
        tap("Engineer, A. Example")
        // No fingerprint: nothing is made, and the page stays.
        fingerprintMatches = false
        tap("Make the task with your fingerprint")
        shown("Not recognised. Nothing was signed.")
        assertEquals(listOf("Add a task for Engineer, A. Example: Pour on Friday?"), signed)
        assertEquals(emptyList<String>(), calls)
        // Signed, but the answer was lost: the page is locked as sent, and says only what may have happened.
        fingerprintMatches = true
        tap("Make the task with your fingerprint")
        shown("No answer came, so this task may already have been made. Look in Tasks before you try again")
        absent("same request")
        tap("Try again with your fingerprint")
        shown("Made: a task for Engineer.")
        assertEquals(2, calls.size)
        assertEquals(calls[0], calls[1])
        // The room and the message go with it (the server's `chat_room` and `chat_event`).
        assertEquals("task r m", calls[0].split(' ').take(3).joinToString(" "))
        assertTrue(calls[0].endsWith("engineer@example.com ${now.toLocalDate().plusDays(1)}"))
        // The server makes one task per message: this one offers no second, and says a task exists.
        assertEquals(0, nodes("Make a task"))
        shown("A task was made from this message.")
    }

    @Test
    fun aTaskWhoseAnswerWasLostIsLockedAndKeptWhileAway() {
        val calls = mutableListOf<String>()
        showScreen(mutableListOf(), mutableListOf(TaskResult.NoConnection, TaskResult.Saved(null, "Made.")), calls)
        tapFirst("Make a task")
        tap("Site supervisor, K. Example")
        // The date it starts with: 7 days ahead (P310, tasks_soon_days).
        shown(com.example.erp.core.DayWords.dayLine(now.toLocalDate().plusDays(7), now.toLocalDate()))
        tap(com.example.erp.core.DayWords.TOMORROW)
        tap("Make the task with your fingerprint")
        shown("may already have been made")
        // Locked: who and when are shown, not chosen.
        assertEquals(0, nodes("Engineer, A. Example"))
        assertEquals(0, nodes(com.example.erp.core.DayWords.PICK_A_DAY))
        assertEquals(0, nodes("Make the task with your fingerprint"))
        shown("Site supervisor")
        // Back to the conversation, and away from Chat altogether: still the same locked task.
        back()
        here = false
        compose.waitForIdle()
        here = true
        compose.waitForIdle()
        tap("Pour on Friday?")
        tapFirst("Make a task")
        shown("may already have been made")
        tap("Try again with your fingerprint")
        assertEquals(listOf(calls[0], calls[0]), calls)
        assertTrue(calls[0].endsWith("supervisor@example.com ${now.toLocalDate().plusDays(1)}"))
    }

    @Test
    fun aLostTaskCanBeDiscardedAndTheNextOneIsANewRequest() {
        val calls = mutableListOf<String>()
        showScreen(mutableListOf(), mutableListOf(TaskResult.NoConnection, TaskResult.Saved(null, "Made.")), calls)
        tapFirst("Make a task")
        tap("Engineer, A. Example")
        tap("Make the task with your fingerprint")
        shown("The first try may already have made it: look in Tasks before you make it again.")
        tap("Discard")
        heading("Pour on Friday?")
        tapFirst("Make a task")
        tap("Make the task with your fingerprint")
        shown("Choose who does it.")
        tap("Engineer, A. Example")
        tap("Make the task with your fingerprint")
        assertEquals(2, calls.size)
        // "task <room> <message> <request ID> <who> <date>": a new request ID.
        assertTrue(calls[0].split(' ')[3] != calls[1].split(' ')[3])
    }

    /** Taps before the screen redraws, as a quick thumb does: the button's own action, twice in one go. */
    private fun twice(label: String) {
        val action = reach(compose.onNode(hasText(label) and hasClickAction())).fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { action() } }
        compose.waitForIdle()
    }

    @Test
    fun aSecondTapOnSendOrTryAgainSendsNothingMore() {
        val calls = mutableListOf<String>()
        val notSent = Message("c-1", "You", mine = true, text = "Can we meet?", at = now.minusMinutes(2), notSent = "the chat did not take it.", clientId = "c-1")
        showScreen(mutableListOf(SendResult.Accepted("t"), SendResult.Accepted("t")), mutableListOf(), calls, listOf(notSent))
        reach(compose.onNode(hasSetTextAction())).performTextInput("On my way")
        twice("Send")
        assertEquals(listOf("send On my way"), calls.map { it.substringBeforeLast(' ') })
        twice("Try again")
        assertEquals(listOf("send On my way", "send Can we meet? c-1"), listOf(calls[0].substringBeforeLast(' '), calls[1]))
        assertEquals(2, calls.size)
    }

    @Test
    fun aSecondTapWhileTheFingerprintIsAskedMakesNoSecondTask() {
        val calls = mutableListOf<String>()
        var answer: ((Boolean, String?) -> Unit)? = null
        holdFingerprint = { answer = it }
        showScreen(mutableListOf(), mutableListOf(TaskResult.Saved(null, "Made.")), calls)
        tapFirst("Make a task")
        tap("Engineer, A. Example")
        twice("Make the task with your fingerprint")
        // The same words, switched off, while the question is open.
        compose.onNode(hasText("Make the task with your fingerprint") and hasClickAction()).assertIsNotEnabled()
        assertEquals(1, signed.size)
        compose.runOnUiThread { answer!!(true, null) }
        shown("Made.")
        assertEquals(1, calls.size)
    }

    /** The titles of everything that can be tapped, top to bottom. */
    private fun titles() = compose.onAllNodes(hasClickAction()).fetchSemanticsNodes().mapNotNull { it.config.getOrNull(SemanticsProperties.Text)?.firstOrNull()?.text }

    private fun showWith(settings: AppSettings) {
        compose.setContent { ErpTheme(Palettes.LIGHT) { ChatPreviewScreen(now, onCount = { count = it }, sign = sign, settings = settings, drafts = drafts) } }
    }

    @Test
    fun oneToOneChatsAreOffByDefaultAndOpenWithAColleagueWhenOn() {
        showWith(AppSettings.DEFAULTS)
        absent("New chat with a colleague")
    }

    @Test
    fun withOneToOneOnAColleaguesChatOpensAndCanBeWrittenIn() {
        showWith(AppSettings.DEFAULTS.with(AppSettings.CHAT_ONE_TO_ONE, true)!!)
        tap("New chat with a colleague")
        heading("New chat with a colleague")
        checkLayout("one-to-one colleagues")
        tap("Project manager")
        // The new chat's room, ready for a first message.
        heading("Project manager")
        shown("Start a new conversation")
        // Opened from the list, so Back returns to the list (walk F14).
        back()
        shown("One-to-one")
    }

    @Test
    fun thePinnedRoomAndTheOwnSiteComeFirstAndFollowTheirSettings() {
        // Nothing is pinned by default (the stand-in has no announcements room, walk R14): a room named by the server.
        showWith(AppSettings.DEFAULTS.with(AppSettings.CHAT_PINNED_ROOMS, listOf("ho-rules"))!!)
        shown("PINNED")
        // The pinned room first, then the person's own site, then the rest in the server's order.
        assertEquals(listOf("Site rules", "Project 1", "Head office"), titles().filter { it in setOf("Site rules", "Project 1", "Head office") })
        tap("Site rules")
        heading("Site rules")
        // Walk F14: Back from a pinned room returns to the list it was opened from, not into its space.
        back()
        shown("PINNED")
        heading("Chat")
    }

    @Test
    fun withNothingPinnedAndTheServersOrderTheListIsAsTheServerSentIt() {
        showWith(AppSettings.DEFAULTS.with(AppSettings.CHAT_PIN_ANNOUNCEMENTS, false)!!.with(AppSettings.CHAT_OWN_SITE_FIRST, false)!!)
        absent("PINNED")
        assertEquals(listOf("Head office", "Project 1"), titles().filter { it in setOf("Project 1", "Head office") })
    }

    @Test
    fun theArchiveHoursAndWhoMakesATaskFollowTheirSettings() {
        showWith(AppSettings.DEFAULTS.with(AppSettings.CHAT_ARCHIVE_HOURS, 1)!!.with(AppSettings.CHAT_MAKE_TASK, "nobody")!!)
        tap("Project 1")
        tap("Site A")
        shown("Quiet for 1 hour.")
        tap("Water tanker comes on Monday.")
        shown("Archived: quiet for 1 hour.")
        absent("Make a task")
    }

    @Test
    fun makeATaskNeedsTheTasksModule() {
        showWith(AppSettings.DEFAULTS.with(AppSettings.MODULES, listOf("inbox", "chat", "mail", "hr"))!!)
        tap("Project 1")
        tap("Site A")
        tap("The concrete arrives at 11:00, keep the east gate free.")
        absent("Make a task")
    }
}
