package com.example.erp.app

import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.example.erp.core.About
import com.example.erp.core.AppSettings
import com.example.erp.core.Approvals
import com.example.erp.core.Format
import com.example.erp.core.Lead
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Screen
import com.example.erp.core.TaskBook
import com.example.erp.core.TodayFacts
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.concurrent.CountDownLatch
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Cockpit inside the frame against a pretend server (review of b8184e55): the frame reads Inbox and the person's own
 * tasks once for the bar and hands the same readings to Cockpit, so the vault card's count is the bar's Inbox number
 * and "Tasks Today" the bar's Tasks number; Cockpit reads neither itself; a person without Inbox or Tasks causes no
 * reading of them.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class CockpitFrameTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val ME = "sup@example.com"
    }

    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val today: LocalDate = LocalDate.now()

    /** Every call the pretend server got, by the last part of its method. */
    private val calls = CopyOnWriteArrayList<String>()

    /** How many things wait in the server's Inbox, and how many of the person's tasks are overdue. */
    @Volatile
    private var waiting = 2

    @Volatile
    private var overdue = 2

    /** How many of the team's entries came back (My sent records). */
    @Volatile
    private var rejected = 0

    /** Set: the answer to `waiting` or to `mine` instead of the lists. */
    @Volatile
    private var waitingReply: Reply? = null

    @Volatile
    private var mineReply: Reply? = null

    @Volatile
    private var connected = true

    /** Set: one more thing waits, a day for HR to confirm, whose rows (`hr_confirmations`) the server does not answer. */
    @Volatile
    private var hrItem = false

    /** Set: `waiting` and `mine` wait until the test lets them go (a reading on its way). */
    @Volatile
    private var gate: CountDownLatch? = null

    /** The server's day (`mine`'s `today`) and the phone's, as the frame asks it every minute. */
    @Volatile
    private var serverDay: LocalDate = today

    @Volatile
    private var phoneDay: LocalDate = today

    /** Set: another person signed in, with their own servers (one thing waits, no task). */
    private var other by mutableStateOf(false)

    private fun task(name: String, due: LocalDate) = """
        {"name": "$name", "title": "private-title-$name", "state": "Open", "due_date": "$due", "project": null, "department": "Civil",
         "responsible": "$ME", "responsible_name": "Supervisor B", "assigned_by": "$ME", "assigned_by_name": "$ME", "needs_proof": "", "needs_check": false,
         "completed_by": null, "completed_by_name": null, "checked_by": null, "checked_by_name": null, "revision": 3, "kind": "Request",
         "priority": "Medium", "waiting_reason": null, "completion_note": null, "description": null, "proof_file": null,
         "days_late": 0, "due_soon": true, "waits_for_check": false, "can": ["start"]}"""

    private val shift = """[{"name": "DAY", "label": "Day", "start": "07:00", "end": "19:00", "attendance_date": "$today"}]"""

    /** Set: the start answer's `sites` of a person with no check-in site (a project manager). */
    @Volatile
    private var managerSites: String? = null

    /** b42 (Opus B1): the start answer reads, `my_attendance` does not. */
    @Volatile
    private var attendanceFails = false

    private val reader = Transport { method, _, _ ->
        val name = method.substringAfterLast('.')
        calls += name
        if (name == "waiting" || name == "mine") gate?.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)
        if (!connected) return@Transport Reply.NoConnection("test")
        when (name) {
            "bootstrap" -> Reply.Answer(200, fields = mapOf(
                "user" to ME, "employee" to "ME",
                "check_in_sites" to if (managerSites != null) "[]" else """[{"name": "S1", "label": "Pretend Site", "shifts": $shift, "shift_now": "DAY"}]""",
                "sites" to (managerSites ?: """[{"name": "S1", "label": "Pretend Site", "supervisor": true, "shifts": $shift, "shift_now": "DAY", "assets": []}]"""),
            ))
            "my_attendance" -> if (attendanceFails) Reply.NoConnection("test") else Reply.Answer(200, fields = mapOf("value" to "[]"))
            "my_records" -> Reply.Answer(200, fields = mapOf("value" to (1..rejected).joinToString(",", "[", "]") {
                """{"name": "R$it", "employee": "W$it", "employee_name": "fake-staff$it", "site": "S1", "shift": "DAY", "attendance_date": "${today.minusDays(2)}", "state": "Rejected"}"""
            }))
            "team" -> Reply.Answer(200, fields = mapOf(
                "workers" to (1..28).joinToString(",", "[", "]") { """{"employee": "W$it", "employee_name": "fake-staff$it", "state": "${if (it <= 24) "Draft" else "Not recorded"}", "can_capture": true}""" },
                "total" to "28", "missing" to "28", "attendance_date" to "$today",
            ))
            "waiting" -> waitingReply ?: Reply.Answer(200, fields = mapOf("items" to ((1..waiting).map {
                """{"mark": "${"%032x".format(it)}", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "private-doc-$it", "waiting_since": "2026-11-28 21:20:00"}"""
            } + listOfNotNull("""{"mark": "${"%032x".format(99)}", "reason": "hr_confirm", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "private-doc-hr", "waiting_since": "2026-11-28 21:20:00"}""".takeIf { hrItem })).joinToString(",", "[", "]")))
            "mine" -> mineReply ?: Reply.Answer(200, fields = mapOf(
                "ok" to "true", "level" to "member", "today" to "$serverDay", "counts" to "{}",
                "groups" to """{"overdue": ${(1..overdue).joinToString(",", "[", "]") { task("LATE-$it", today.minusDays(it.toLong())) }}, "today": [${task("NOW-1", today)}], "this_week": [], "later": [], "to_confirm": []}""",
                "given_by_me" to "[]",
            ))
            "people" -> Reply.Answer(200, fields = mapOf("ok" to "true", "people" to """[{"user": "$ME", "label": "Supervisor B", "department": "Civil"}]"""))
            // R8: no team request waits (a bare 404 would make Inbox's list unreadable, T9).
            "team_requests" -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            else -> Reply.Answer(404)
        }
    }
    private val none = Transport { _, _, _ -> Reply.NoConnection("test") }

    /** The count of arrivals, as MainActivity hands it to the frame. */
    private var changed by mutableStateOf(0)

    private fun reads(name: String) = calls.count { it == name }

    /** The other person's server: one thing waits and no task is theirs. */
    private val otherReader = Transport { method, args, id ->
        when (method.substringAfterLast('.')) {
            "waiting" -> {
                gate?.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)
                Reply.Answer(200, fields = mapOf("items" to """[{"mark": "${"%032x".format(7)}", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "private-doc-other", "waiting_since": "2026-11-28 21:20:00"}]"""))
            }
            "mine" -> {
                gate?.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)
                Reply.Answer(200, fields = mapOf("ok" to "true", "level" to "member", "today" to "$today", "counts" to "{}", "groups" to """{"overdue": [], "today": [], "this_week": [], "later": [], "to_confirm": []}""", "given_by_me" to "[]"))
            }
            else -> reader.call(method, args, id)
        }
    }

    private fun show(screens: Set<Screen>? = null, settings: AppSettings = AppSettings.DEFAULTS, signInScope: com.example.erp.core.KeyScope? = AppKey.scope(), copies: KeptCopies? = null) {
        forgetServerTasks()
        // b120: with [copies], the servers read through the phone's kept copies, as in the app.
        val reader = copies?.around(this.reader) ?: this.reader
        val attendance = ServerAttendance(reader, none, Tracer())
        val inbox = ServerInbox(reader, none, Tracer()) { null }
        val tasks = ServerTasks(reader, none, Tracer())
        val otherInbox = ServerInbox(otherReader, none, Tracer()) { null }
        val otherTasks = ServerTasks(otherReader, none, Tracer())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, settings = settings,
                        attendance = attendance, inbox = if (other) otherInbox else inbox, tasks = if (other) otherTasks to "other@example.com" else tasks to ME, screens = screens,
                        person = if (other) null else "Vasu Dev", signinUser = "user.a@example.com", signInScope = signInScope),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, inboxChanged = changed, today = { phoneDay },
                )
            }
        }
    }

    /** P298: only a drawn fence waits: the screen ends above its line, so the line never covers a bottom button. */
    @Test
    fun theScreenEndsAboveTheLineOfAWaitingFence() {
        DrawnWaiting.count = 1
        try {
            show()
            endsAbove(com.example.erp.core.DrawnFence.WAITING)
        } finally {
            DrawnWaiting.count = 0
        }
    }

    /** The page under the line [words] ends above it. Until Cockpit's data came ("Reading your day.") no page scrolls yet, so there is nothing to measure: waited for. */
    private fun endsAbove(words: String) {
        var measured = ""
        fun holds(): Boolean {
            val line = compose.onNodeWithText(words).assertIsDisplayed().fetchSemanticsNode().boundsInRoot.top
            // SD22: the lines scroll too when they are many; they are not the screen.
            val lines = androidx.compose.ui.test.hasAnyDescendant(hasText(words))
            val screens = compose.onAllNodes(androidx.compose.ui.test.hasScrollAction() and !lines).fetchSemanticsNodes().map { it.boundsInRoot.bottom }
            measured = "$screens end above $line"
            return screens.isNotEmpty() && screens.all { it <= line }
        }
        try {
            compose.waitUntil(WAIT_MS) { holds() }
        } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
            throw AssertionError(measured, e)
        }
        // Not only for a moment: once the page is at rest too.
        compose.waitForIdle()
        assertTrue(measured, holds())
    }

    /** P370: the same for a site entry or exit time that cannot be read, which nothing else shows. */
    @Test
    fun p370_theScreenEndsAboveTheLineOfASiteTimeThatCannotBeRead() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        val before = SendSafe.chip
        SendSafe.chip = PlayedChip()
        try {
            assertTrue(SendSafe.ready(app))
            assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, """[{"id":"e-1"}]"""))
            show()
            waitFor(com.example.erp.core.Outbox.CANNOT_READ)
            compose.waitForIdle()
            endsAbove(com.example.erp.core.Outbox.CANNOT_READ)
        } finally {
            SendSafe.wipe(app)
            SendSafe.chip = before
        }
    }

    /** One arrival while the app is open (see ServerInboxTest): the frame must see it before the clock is driven on. */
    private fun arrives() {
        compose.runOnUiThread { changed += 1 }
        compose.waitForIdle()
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    private fun place(place: Place) = compose.onNode(hasText(place.label) and isSelectable())

    /** A place's number on the bar as it is spoken ("Inbox: 3"); null when the bar shows none. */
    private fun badge(place: Place): String? = compose.onAllNodes(
        SemanticsMatcher("${place.label}'s number") { it.config.getOrNull(SemanticsProperties.ContentDescription)?.any { d -> d.startsWith("${place.label}:") } == true },
        useUnmergedTree = true,
    ).fetchSemanticsNodes().firstOrNull()?.config?.get(SemanticsProperties.ContentDescription)?.first()

    /** Everything one card says, as a screen reader gets it (the card is one tap target). */
    private fun card(title: String) = reach(compose.onNode(hasText(title) and hasClickAction())).fetchSemanticsNode().config.toString()

    /** B2: one reading, one number. The vault card counts the list the bar's number is the size of, also after an arrival. */
    @Test
    fun theVaultCardAndTheBarSayOneNumberAlsoAfterAnArrival() {
        show()
        waitFor("2 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 2" }
        shown("Waiting for fingerprint")
        // The frame read the list once; Cockpit made no reading of its own.
        assertEquals(1, reads("waiting"))
        // One more waits on the server; an arrival while Cockpit is shown: one more reading, and both say the new number.
        waiting = 3
        arrives()
        waitFor("3 waiting")
        assertEquals("Inbox: 3", badge(Place.INBOX))
        absent("2 waiting")
        assertEquals(2, reads("waiting"))
        // Away and back: no new reading, the same number on both.
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("3 waiting")
        assertEquals("Inbox: 3", badge(Place.INBOX))
        assertEquals(2, reads("waiting"))
        // Never a name of what waits.
        absent("private-doc")
        // The list goes unreadable: the bar has no number and the card claims none; said once, by the card, with its own button.
        waitingReply = Reply.NoConnection("no signal")
        arrives()
        waitFor("Could not be read")
        assertEquals(null, badge(Place.INBOX))
        shown("Approvals")
        absent("Waiting for fingerprint")
        absent("Could not check")
        absent("What waits for you")
        // b42: read again by itself: no "Try again" until the automatic tries slowed down; a pass reads again.
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        waitingReply = null
        passNow()
        waitFor("3 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3" }
    }

    /** S1, S3: `mine` alone, once, for the bar's Tasks number and "Tasks Today"; not again on every return to Cockpit. */
    @Test
    fun tasksTodayIsTheBarsNumberFromOneLightReading() {
        show()
        waitFor("Tasks Today")
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 3" }
        val tasks = card("Tasks Today")
        assertTrue(tasks, "2 tasks are past the due date." in tasks && "2 late" in tasks && "1 task to finish today." in tasks && "1 today" in tasks)
        // Counts by kind only: never a task's own words.
        absent("private-title")
        // The person's own tasks only: never the team's board, never the list of people.
        assertEquals(listOf(1, 0, 0), listOf(reads("mine"), reads("board"), reads("people")))
        // Away and back to Cockpit: nothing signalled a change, so nothing is read again.
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("Tasks Today")
        assertEquals(1, reads("mine"))
        // Tasks was open (a task may have been done there): its own reading, then the frame's once it is left.
        overdue = 1
        place(Place.TASKS).performClick()
        waitFor("private-title-NOW-1")
        compose.waitForIdle()
        val before = reads("mine")
        place(Place.COCKPIT).performClick()
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 2" }
        waitFor("1 late")
        assertEquals(before + 1, reads("mine"))
        assertEquals(0, reads("board"))
        // The tasks go unreadable: said on the card and named with "Try again"; the bar shows no number.
        mineReply = Reply.NoConnection("no signal")
        arrives()
        waitFor("Your tasks could not be read just now.")
        assertEquals(null, badge(Place.TASKS))
        shown("Could not check: tasks. What is shown may be incomplete.")
        mineReply = null
        passNow()
        waitFor("1 late")
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 2" }
    }

    /** S2: a person without Inbox and Tasks causes no reading of them and is never told they could not be checked. */
    @Test
    fun aPersonWithoutInboxOrTasksCausesNoReadingOfThem() {
        waitingReply = Reply.NoConnection("no signal")
        mineReply = Reply.NoConnection("no signal")
        show(screens = setOf(Screen.COCKPIT, Screen.MORE, Screen.MY_ATTENDANCE, Screen.MY_TEAM))
        waitFor("Crew Attendance")
        shown("Up to date.")
        arrives()
        compose.mainClock.advanceTimeBy(2 * INBOX_BURST_MS)
        compose.waitForIdle()
        assertEquals(listOf(0, 0), listOf(reads("waiting"), reads("mine")))
        absent("Could not check")
        absent("could not be read")
        absent("Tasks Today")
        absent("Try again")
        assertEquals(0, compose.onAllNodes(hasText("Inbox") and isSelectable()).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodes(hasText("Tasks") and isSelectable()).fetchSemanticsNodes().size)
    }

    /** The same by a module that is off (B43). */
    @Test
    fun aModuleThatIsOffCausesNoReadingEither() {
        show(settings = AppSettings.DEFAULTS.with(AppSettings.MODULES, listOf("cockpit", "inbox", "hr"))!!)
        waitFor("2 waiting")
        assertEquals(0, reads("mine"))
        absent("Tasks Today")
        absent("Could not check")
    }

    /** The crew card: the figure once, and a line that says what it counts, never the figure again. */
    @Test
    fun theCrewCardSaysTheFigureOnce() {
        show()
        waitFor("Crew Attendance")
        val crew = card("Crew Attendance")
        assertTrue(crew, "24 / 28" in crew && "Marked so far. Not sent yet." in crew)
        assertFalse(crew, "24 of 28" in crew)
    }

    /**
     * The first row as the owner's picture has it: the site and the date in a small line over the title "Cockpit"; at
     * the right the QR button (the owner wants it seen, 5 Dec: where the route cannot run, as on this test computer
     * without Bluetooth advertising, it says why and nothing else happens) and the account button with the real
     * person's letters, which opens More.
     */
    @Test
    fun theFirstRowIsThePicturesAndTheAccountButtonOpensMore() {
        show()
        waitFor("Crew Attendance")
        reach(compose.onNode(hasText("Cockpit") and !isSelectable())).assertIsDisplayed()
        shown("Pretend Site")
        shown(unbrokenDate(today))
        absent("Good ")
        val why = com.example.erp.app.hybrid.HybridRoute.why(org.robolectric.RuntimeEnvironment.getApplication())
        assertNotNull("the route cannot run on the test computer", why)
        compose.onNodeWithContentDescription(COMPUTER_TITLE).performClick()
        // The notice (the delta of 5 Dec): its heading, why the route cannot run here, one Close of 48 dp or more.
        shown(why!!)
        compose.onNode(hasText(COMPUTER_TITLE) and !hasClickAction()).assertIsDisplayed()
        val close = compose.onNode(hasText("Close") and hasClickAction()).fetchSemanticsNode().boundsInRoot
        assertTrue("$close", close.height >= 48 * compose.density.density - 1)
        place(Place.COCKPIT).assertIsSelected()
        tap("Close")
        absent(why)
        // The letters are a picture of the name: the name itself is what is read out.
        absent("Not yet")
        absent("VD")
        compose.onNodeWithContentDescription("Your account, Vasu Dev").performClick()
        place(Place.MORE).assertIsSelected()
    }

    /**
     * The route offered in the frame (review of e51b107f): a build with a sign-in host, on a phone whose Bluetooth can
     * send adverts (through the shadows): More lists "Sign in on a computer", and Cockpit's QR button opens that screen
     * over Cockpit, with no notice. Nothing is scanned: the camera is never started here.
     */
    @Test
    fun withBluetoothAdvertisingMoreListsTheRouteAndTheQrButtonOpensIt() {
        // The route is switched off until the live test with real Chrome passes (b66); here as it will be offered.
        com.example.erp.app.hybrid.HybridRoute.ON = true
        try {
            routeOffered()
        } finally {
            com.example.erp.app.hybrid.HybridRoute.ON = false
        }
    }

    private fun routeOffered() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        org.robolectric.Shadows.shadowOf(app.packageManager).setSystemFeature(android.content.pm.PackageManager.FEATURE_BLUETOOTH_LE, true)
        org.robolectric.Shadows.shadowOf(app.getSystemService(android.bluetooth.BluetoothManager::class.java).adapter).setEnabled(true)
        val scope = com.example.erp.core.KeyScope.of("login.example.org")
        assertEquals(null, com.example.erp.app.hybrid.HybridRoute.why(app, scope))
        show(signInScope = scope)
        waitFor("Crew Attendance")
        compose.onNodeWithContentDescription("Your account, Vasu Dev").performClick()
        place(Place.MORE).assertIsSelected()
        reach(compose.onNode(hasText(Tool.COMPUTER.title) and hasClickAction())).assertIsDisplayed()
        place(Place.COCKPIT).performClick()
        waitFor("Crew Attendance")
        compose.onNodeWithContentDescription("Computer sign-in").performClick()
        // The route's own screen: its steps and its Scan button (the steps also name the button).
        reach(compose.onNode(hasText(com.example.erp.app.hybrid.ComputerWords.SCAN) and hasClickAction())).assertIsDisplayed()
        reach(compose.onNodeWithText(com.example.erp.app.hybrid.ComputerWords.STEPS)).assertIsDisplayed()
        reach(compose.onNodeWithText("user.a@example.com")).assertIsDisplayed() // P383: from the frame's state to the card
        place(Place.COCKPIT).assertIsSelected()
        absent(COMPUTER_LATER)
        absent(com.example.erp.app.hybrid.ComputerWords.TABLET)
    }

    /**
     * Cleanup 2.74: the QR button opens "Sign in on a computer" where the route is offered, and shows no notice; where it
     * cannot run it shows only why not (here a tablet's sentence), with Close, and opens nothing.
     */
    @Test
    fun theQrButtonOpensTheRouteWhereItIsOfferedAndSaysWhyNotElsewhere() {
        var opened = 0
        var offered by mutableStateOf(true)
        val tablet = com.example.erp.app.hybrid.ComputerWords.TABLET
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                TodayScreen("Site A", TodayFacts(online = true), LocalDateTime.now(), onOpen = {}, onRefresh = {}, onComputer = if (offered) ({ opened++ }) else null, computerNote = tablet)
            }
        }
        compose.onNodeWithContentDescription("Computer sign-in").performClick()
        assertEquals(1, opened)
        absent(tablet)
        absent(COMPUTER_LATER)
        compose.runOnUiThread { offered = false }
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Computer sign-in").performClick()
        shown(tablet)
        assertEquals("nothing opened", 1, opened)
        tap("Close")
        absent(tablet)
    }

    /** S5: at double font size on a 360 and a 320 dp phone the date is whole (never cut, on one line; on its own line when the site would be squeezed out) and the site is still there. */
    private fun theDateIsWholeAndTheSiteIsThere(scale: Float) {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, scale)) {
                    TodayScreen("A long site name, Another site", TodayFacts(online = true), LocalDateTime.of(2026, 12, 25, 9, 0), onOpen = {}, onRefresh = {}, person = "Vasu Dev", onAccount = {})
                }
            }
        }
        val date = compose.onNodeWithText(unbrokenDate(java.time.LocalDate.of(2026, 12, 25)), useUnmergedTree = true).fetchSemanticsNode()
        val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
        date.config[androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult].action!!(layouts)
        val laid = layouts.single()
        // Drawn at least as wide as its one line needs, and not shortened.
        assertTrue("the date is cut: ${laid.size} for a line of ${laid.getLineRight(0)}", laid.size.width >= laid.getLineRight(0) - 1 && !laid.isLineEllipsized(0))
        assertEquals(1, layouts.single().lineCount)
        val root = compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().first().boundsInRoot
        assertTrue("${date.boundsInRoot} $root", date.boundsInRoot.left >= 0 && date.boundsInRoot.right <= root.right)
        val site = compose.onNodeWithText("A long site name", substring = true, useUnmergedTree = true).fetchSemanticsNode().boundsInRoot
        assertTrue("$site", site.width >= 64 * compose.density.density - 1 && site.right <= root.right)
    }

    private fun layoutOf(text: String): androidx.compose.ui.text.TextLayoutResult {
        val layouts = mutableListOf<androidx.compose.ui.text.TextLayoutResult>()
        compose.onNodeWithText(text, useUnmergedTree = true).fetchSemanticsNode().config[androidx.compose.ui.semantics.SemanticsActions.GetTextLayoutResult].action!!(layouts)
        return layouts.single()
    }

    /** Review of 5 Dec: at double font size on a 320 dp phone the segmented bar's parts stand one above the other, so no word is broken; a More row is 48 dp or more and its words wrap, never cut. */
    @Test @Config(qualifiers = "w320dp-h640dp")
    fun theSegmentedBarAndAMoreRowAtDoubleFontSizeOn320() {
        val words = listOf("Waiting", "Done", "Sent")
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, 2f)) {
                    androidx.compose.foundation.layout.Column {
                        Segmented(words, 0, {})
                        GroupCard(rows = listOf({ GroupRow(Tool.ATTENDANCE.icon, Tool.ATTENDANCE.title, Tool.ATTENDANCE.text) {} }))
                    }
                }
            }
        }
        val px = 48 * compose.density.density
        val root = compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().first().boundsInRoot
        for (word in words) {
            val laid = layoutOf(word)
            assertTrue("$word is broken or cut", laid.lineCount == 1 && !laid.isLineEllipsized(0) && laid.size.width >= laid.getLineRight(0) - 1)
            assertTrue(word, compose.onNode(hasText(word) and hasClickAction()).fetchSemanticsNode().boundsInRoot.height >= px - 1)
        }
        val row = compose.onNode(hasText(Tool.ATTENDANCE.title) and hasClickAction()).fetchSemanticsNode().boundsInRoot
        assertTrue("$row $root", row.height >= px - 1 && row.right <= root.right)
        val text = layoutOf(Tool.ATTENDANCE.text)
        assertTrue("the row's words are cut", text.lineCount > 1 && (0 until text.lineCount).none { text.isLineEllipsized(it) } && text.size.height >= text.getLineBottom(text.lineCount - 1) - 1)
    }

    /** The segmented bar inside a page's 16 dp margins on a 320 dp phone, in Outdoor (its larger text): no word is broken or cut, with the mark beside the chosen one. */
    private fun theSegmentedBarKeepsItsWordsWhole(scale: Float) {
        val words = listOf("Waiting", "Done", "Sent")
        compose.setContent {
            ErpTheme(Palettes.OUTDOOR) {
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, scale)) {
                    androidx.compose.foundation.layout.Box(androidx.compose.ui.Modifier.padding(16.dp)) { Segmented(words, 0, {}) }
                }
            }
        }
        for (word in words) {
            val laid = layoutOf(word)
            assertTrue("$word is broken or cut at $scale", laid.lineCount == 1 && !laid.isLineEllipsized(0) && laid.size.width >= laid.getLineRight(0) - 1)
        }
    }

    @Test @Config(qualifiers = "w320dp-h640dp") fun theSegmentedBarInOutdoorAtFontSize13On320() = theSegmentedBarKeepsItsWordsWhole(1.3f)

    @Test @Config(qualifiers = "w320dp-h640dp") fun theSegmentedBarInOutdoorAtNormalFontSizeOn320() = theSegmentedBarKeepsItsWordsWhole(1f)

    @Test @Config(qualifiers = "w320dp-h640dp") fun theSegmentedBarInOutdoorJustUnderFontSize13On320() = theSegmentedBarKeepsItsWordsWhole(1.29f)

    @Test @Config(qualifiers = "w360dp-h800dp") fun theDateIsWholeAtDoubleFontSizeOn360() = theDateIsWholeAndTheSiteIsThere(2f)

    @Test @Config(qualifiers = "w320dp-h640dp") fun theDateIsWholeAtDoubleFontSizeOn320() = theDateIsWholeAndTheSiteIsThere(2f)

    @Test @Config(qualifiers = "w320dp-h640dp") fun theDateIsWholeAtNormalFontSizeOn320() = theDateIsWholeAndTheSiteIsThere(1f)

    /** The first line's words are whole (no dots, nothing outside the page), with the date in [inOneLine] beside them or under them. */
    private fun theSiteIsReadInFull(scale: Float, inOneLine: Boolean, who: String = "Site supervisor \u00B7 Site A") {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, scale)) {
                    TodayScreen(who, TodayFacts(online = true), LocalDateTime.of(2026, 12, 25, 9, 0), onOpen = {}, onRefresh = {}, person = "Vasu Dev", onAccount = {})
                }
            }
        }
        val laid = layoutOf(who)
        val last = laid.lineCount - 1
        assertTrue("$who is cut: ${laid.size}, ${last + 1} lines to ${laid.getLineBottom(last)}, last letter ${laid.getLineEnd(last)}, overflow ${laid.hasVisualOverflow}",
            (0..last).none { laid.isLineEllipsized(it) || laid.getLineRight(it) > laid.size.width + 1 } && laid.size.height >= laid.getLineBottom(last) - 1 && laid.getLineEnd(last) == who.length)
        fun box(text: String) = compose.onNodeWithText(text, useUnmergedTree = true).fetchSemanticsNode().boundsInRoot
        val root = compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().first().boundsInRoot
        val site = box(who)
        val date = box(unbrokenDate(java.time.LocalDate.of(2026, 12, 25)))
        val title = compose.onNode(hasText("Cockpit")).fetchSemanticsNode().boundsInRoot
        val qr = compose.onNodeWithContentDescription(COMPUTER_TITLE).fetchSemanticsNode().boundsInRoot
        assertTrue("$site $date $root", site.left >= 0 && site.right <= root.right && date.right <= root.right)
        if (inOneLine) assertTrue("$site $date", laid.lineCount == 1 && date.left >= site.right && date.top < site.bottom)
        else assertTrue("$site $date", date.top >= site.bottom - 1)
        assertTrue("nothing over the title or the buttons: $site $date $title $qr", maxOf(site.bottom, date.bottom) <= title.top + 1 && (site.right <= qr.left || site.bottom <= qr.top + 1))
    }

    /** Over the row there is room for both on one line. */
    @Test @Config(qualifiers = "w360dp-h640dp") fun theSiteIsReadInFullOn360() = theSiteIsReadInFull(1f, inOneLine = true)

    @Test @Config(qualifiers = "w360dp-h640dp") fun theSiteIsReadInFullAtDoubleFontSizeOn360() = theSiteIsReadInFull(2f, inOneLine = false)

    @Test @Config(qualifiers = "w411dp-h914dp") fun theSiteIsReadInFullAtDoubleFontSizeOnALargerPhone() = theSiteIsReadInFull(2f, inOneLine = false)

    @Test @Config(qualifiers = "w360dp-h640dp") fun severalSitesWrapOn360() = theSiteIsReadInFull(1f, inOneLine = false, who = "A long site name, Another site, A third site")

    /** On a tablet, and for a short site name on a phone, the line stays one line. */
    @Test @Config(qualifiers = "w840dp-h1200dp") fun theFirstLineStaysOneLineOnATablet() = theSiteIsReadInFull(1f, inOneLine = true)

    @Test @Config(qualifiers = "w360dp-h640dp") fun aShortSiteNameStaysBesideTheDateOn360() = theSiteIsReadInFull(1f, inOneLine = true, who = "Site A")

    /** Ten long site names: every one is laid out, at the page's full width, and the round buttons stay whole at the top right beside the title. */
    private fun tenSitesLeaveTheButtonsAtTheTop(scale: Float) {
        val names = (1..10).map { "Long site name $it of the river works" }
        val who = names.joinToString(", ")
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, scale)) {
                    TodayScreen(who, TodayFacts(online = true), LocalDateTime.of(2026, 12, 25, 9, 0), onOpen = {}, onRefresh = {}, person = "Vasu Dev", onAccount = {})
                }
            }
        }
        val dp = compose.density.density
        val laid = layoutOf(who)
        val last = laid.lineCount - 1
        assertTrue((0..last).none { laid.isLineEllipsized(it) || laid.getLineRight(it) > laid.size.width + 1 } && laid.size.height >= laid.getLineBottom(last) - 1 && laid.getLineEnd(last) == who.length)
        for (name in names) assertTrue(name, laid.getBoundingBox(who.indexOf(name) + name.length - 1).let { it.width > 0 && it.bottom <= laid.size.height + 1 })
        val root = compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().first().boundsInRoot
        // Where they are laid out, also past the screen's lower edge (the page scrolls).
        fun laidOut(text: String) = compose.onNodeWithText(text, useUnmergedTree = true).fetchSemanticsNode().let { androidx.compose.ui.geometry.Rect(it.positionInRoot, androidx.compose.ui.geometry.Size(it.size.width.toFloat(), it.size.height.toFloat())) }
        val site = laidOut(who)
        val date = laidOut(unbrokenDate(java.time.LocalDate.of(2026, 12, 25)))
        val title = compose.onNode(hasText("Cockpit")).fetchSemanticsNode().boundsInRoot
        val qr = compose.onNodeWithContentDescription(COMPUTER_TITLE).fetchSemanticsNode().boundsInRoot
        val account = compose.onNodeWithContentDescription("Your account, Vasu Dev").fetchSemanticsNode().boundsInRoot
        for (button in listOf(qr, account)) {
            assertTrue("$button", button.width >= 48 * dp - 1 && button.height >= 48 * dp - 1)
            assertTrue("at the top: $button", button.top <= 40 * dp)
        }
        assertTrue("at the right: $account $root", account.right >= root.right - 16 * dp - 1 && account.right <= root.right && title.right <= qr.left && qr.right <= account.left)
        assertTrue("the page's width: $site", site.width > 280 * dp && site.right <= root.right)
        assertTrue("under the row: $site $date $title $qr", site.top >= maxOf(title.bottom, qr.bottom) - 1 && date.top >= site.bottom - 1)
    }

    @Test @Config(qualifiers = "w360dp-h640dp") fun tenSitesLeaveTheButtonsAtTheTopOn360() = tenSitesLeaveTheButtonsAtTheTop(1f)

    @Test @Config(qualifiers = "w360dp-h640dp") fun tenSitesLeaveTheButtonsAtTheTopAtDoubleFontSizeOn360() = tenSitesLeaveTheButtonsAtTheTop(2f)

    /** At double font size the round buttons stay 48 dp and nothing lies over anything; without a name: a person glyph, no letters. */
    @Test
    fun theFirstRowAtDoubleFontSizeKeepsItsButtonsAndNothingOverlaps() {
        var name by mutableStateOf<String?>("Vasu Dev")
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalDensity provides androidx.compose.ui.unit.Density(androidx.compose.ui.platform.LocalDensity.current.density, 2f)) {
                    TodayScreen("A long site name, Another site", TodayFacts(online = true), LocalDateTime.now(), onOpen = {}, onRefresh = {}, person = name, onAccount = {})
                }
            }
        }
        val px = 48 * compose.density.density
        val root = compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().first().boundsInRoot
        val title = compose.onNode(hasText("Cockpit")).fetchSemanticsNode().boundsInRoot
        val qr = compose.onNodeWithContentDescription(COMPUTER_TITLE).fetchSemanticsNode().boundsInRoot
        val account = compose.onNodeWithContentDescription("Your account, Vasu Dev").fetchSemanticsNode().boundsInRoot
        for (button in listOf(qr, account)) assertTrue("$button", button.width >= px - 1 && button.height >= px - 1 && button.width <= px + 1)
        assertTrue("$title $qr $account $root", title.width > 0 && title.right <= qr.left && qr.right <= account.left && account.right <= root.right)
        // The date is whole on one line: at this font size the line is over the title and the buttons, at the page's full width (G-4).
        val date = compose.onNodeWithText(unbrokenDate(java.time.LocalDate.now()), useUnmergedTree = true).fetchSemanticsNode().boundsInRoot
        assertTrue("$date $title", date.bottom <= title.top + 1 && date.right <= root.right)
        // Without a name (only the sign-in address, or a user ID such as "EMP-0042" that the frame never hands here): a glyph, no letters, "Your account" alone.
        compose.runOnUiThread { name = "person@example.com" }
        compose.waitForIdle()
        val alone = compose.onNodeWithContentDescription("Your account").fetchSemanticsNode().boundsInRoot
        assertTrue("$alone", alone.width >= px - 1 && alone.right >= root.right - 24 * compose.density.density - 1)
        compose.runOnUiThread { name = null }
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Your account").assertIsDisplayed()
        assertEquals(0, compose.onAllNodesWithContentDescription("Your account,", substring = true).fetchSemanticsNodes().size)
    }

    /** B-1: the connection is lost while the frame holds a list: the vault keeps the count the bar keeps, said as last read. */
    @Test
    fun withoutAConnectionTheVaultKeepsTheCountTheBarKeeps() {
        waiting = 3
        show()
        waitFor("3 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3" }
        connected = false
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("Offline")
        assertEquals(1, compose.onAllNodesWithText("3 waiting").fetchSemanticsNodes().size)
        shown("3 to decide, the oldest")
        shown(" · no connection, as last read")
        shown("Waiting for fingerprint")
        absent("Not known")
        assertEquals("Inbox: 3", badge(Place.INBOX))
        // A reading that fails without a connection: neither says a number any more.
        arrives()
        waitFor("Not known")
        assertEquals(null, badge(Place.INBOX))
        absent("3 waiting")
        absent("as last read")
    }

    /** S-1: Inbox is left before its own reading answered (a decision, then away): the frame reads again, so the old list does not stay. */
    @Test
    fun leavingInboxReadsTheListAgain() {
        waiting = 3
        show()
        waitFor("3 waiting")
        place(Place.INBOX).performClick()
        waitFor("Attendance to approve")
        compose.waitForIdle()
        val before = reads("waiting")
        // One was decided; the screen's own reading after it never answers (the person is away at once).
        waiting = 2
        place(Place.COCKPIT).performClick()
        waitFor("2 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 2" }
        assertEquals(before + 1, reads("waiting"))
        // Only leaving Inbox reads: More and back reads nothing.
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("2 waiting")
        assertEquals(before + 1, reads("waiting"))
    }

    /** S-3: a reading the Inbox screen made (after a decision there) is the list Cockpit's vault counts, before any other reading. */
    @Test
    fun aReadingOfTheInboxScreenReachesTheVault() {
        waiting = 3
        show()
        waitFor("3 waiting")
        // One fewer waits (as after a decision); Inbox's own reading says so to the frame.
        waiting = 2
        place(Place.INBOX).performClick()
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 2" }
        compose.waitForIdle()
        // Every later reading is held back: what Cockpit shows now can only be the Inbox screen's reading.
        val held = CountDownLatch(1)
        gate = held
        try {
            place(Place.COCKPIT).performClick()
            waitFor("2 waiting")
            assertEquals("Inbox: 2", badge(Place.INBOX))
            absent("3 waiting")
        } finally {
            gate = null
            held.countDown()
        }
    }

    /** S-3: HR's part of the list unreadable: no number on the bar, and the vault claims none ("Approvals", "Could not be read"). */
    @Test
    fun hrsPartUnreadableMeansNoNumberOnTheBarAndNoneOnTheVault() {
        hrItem = true
        show()
        waitFor("Could not be read")
        shown("Approvals")
        assertEquals(null, badge(Place.INBOX))
        absent("waiting")
        absent("Waiting for fingerprint")
        assertTrue(reads("hr_confirmations") >= 1)
    }

    /** b120: past the offline hours, as the screens' own copies (KeptCopy). */
    @Volatile
    private var hiddenNow = false

    /** b120: [test] with the servers reading through kept copies, as in the app; the copies' hours as [hiddenNow]. */
    private fun withCopies(test: () -> Unit) {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
        OfflineReads.hiddenRule = { hiddenNow }
        try {
            waiting = 3
            show(copies = KeptCopies(app, { ME }, { 1 }, { true }, { hiddenNow }, { System.currentTimeMillis() }))
            compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3" && badge(Place.TASKS) == "Tasks: 3" }
            test()
        } finally {
            OfflineReads.hiddenRule = { false }
            hiddenNow = false
            Session.lock()
            Safe.wipe(app)
            APP_LANES.clear()
        }
    }

    /**
     * b120 (Samsung, 15 Dec; Opus review): without a connection the bar keeps the Inbox and Tasks numbers last read live,
     * drawn and said "as last read", never as live; with the connection back they are live again.
     */
    @Test
    fun b120_withoutAConnectionTheBarKeepsItsNumbersAsLastRead() = withCopies {
        connected = false
        arrives()
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3, as last read" && badge(Place.TASKS) == "Tasks: 3, as last read" }
        connected = true
        arrives()
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3" && badge(Place.TASKS) == "Tasks: 3" }
    }

    /** b120 (second Opus review): past the offline hours the numbers as last read go (the frame looks every 30 s). */
    @Test
    fun b120_pastTheOfflineHoursTheNumbersAsLastReadGo() = withCopies {
        connected = false
        arrives()
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3, as last read" && badge(Place.TASKS) == "Tasks: 3, as last read" }
        hiddenNow = true
        compose.mainClock.advanceTimeBy(31_000)
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == null && badge(Place.TASKS) == null }
    }

    /**
     * b120 (second Opus review): Tasks' own screen takes the same path to the bar: the connection drops while Tasks is
     * open, its copy keeps the number as last read; the offline hours pass while Tasks stays open: no number.
     */
    @Test
    fun b120_onTasksTheNumberIsAsLastReadThenGoesPastTheHours() = withCopies {
        place(Place.TASKS).performClick()
        // "Read it again" is there only once Tasks' own first reading (`mine`, then `people`) came and was kept. The bar's
        // "Tasks: 3" is older than that: cut then, `people` has no copy, and Tasks rightly shows no list to read again.
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText("Read it again") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 3" }
        connected = false
        // Tasks read again while it stays open: from the kept copy.
        tap("Read it again")
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 3, as last read" }
        hiddenNow = true
        compose.mainClock.advanceTimeBy(31_000)
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == null }
        assertTrue("still on Tasks", place(Place.TASKS).fetchSemanticsNode().config.getOrNull(SemanticsProperties.Selected) == true)
    }

    /** S-3: the kept list and tasks are one sign-in's: another person's servers start with nothing kept. */
    @Test
    fun theKeptReadingsAreDroppedWhenAnotherPersonIsSignedIn() {
        waiting = 3
        show()
        waitFor("3 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 3" && badge(Place.TASKS) == "Tasks: 3" }
        val held = CountDownLatch(1)
        gate = held
        try {
            compose.runOnUiThread { other = true }
            compose.waitForIdle()
            // The other person's readings are on their way: nothing of the first person's is shown meanwhile.
            waitFor("Reading your day.")
            absent("3 waiting")
            assertEquals(listOf(null, null), listOf(badge(Place.INBOX), badge(Place.TASKS)))
            assertEquals(0, compose.onAllNodesWithContentDescription("Your account, Vasu Dev").fetchSemanticsNodes().size)
        } finally {
            gate = null
            held.countDown()
        }
        waitFor("1 waiting")
        compose.waitUntil(WAIT_MS) { badge(Place.INBOX) == "Inbox: 1" }
        assertEquals(null, badge(Place.TASKS))
        absent("3 waiting")
    }

    /** b55 (Samsung, 8 Dec): Inbox and Tasks never answer: Cockpit stops saying "Reading your day." in bounded time. */
    @Test
    fun cockpitEndsWhenTheFramesReadingsNeverAnswer() {
        val held = CountDownLatch(1)
        gate = held
        OfflineReads.limitMs = 2_500
        try {
            show()
            waitFor("Your tasks could not be read just now.")
            absent("Reading your day.")
            shown("Pretend Site")
        } finally {
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
            gate = null
            held.countDown()
        }
    }

    /**
     * S-4, b57: after midnight the tasks are read again at the next screen opened (the book is counted on the server's
     * day), so "due today" turns to "overdue"; never by a timer at midnight, which every open phone would do at once.
     */
    @Test
    fun afterMidnightTheTasksAreCountedOnTheNewDayAtTheNextScreen() {
        show()
        waitFor("2 late")
        shown("1 today")
        assertEquals(1, reads("mine"))
        // A screen opens on the same day: nothing is read.
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("2 late")
        assertEquals(1, reads("mine"))
        // The day turns, on the server and on the phone: no reading by the clock alone.
        serverDay = today.plusDays(1)
        phoneDay = today.plusDays(1)
        compose.mainClock.advanceTimeBy(5 * 60_000)
        compose.waitForIdle()
        assertEquals("b57: nothing read at midnight by itself", 1, reads("mine"))
        // The next screen opened reads them once.
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("3 late")
        absent("1 today")
        compose.waitUntil(WAIT_MS) { badge(Place.TASKS) == "Tasks: 3" }
        assertEquals(2, reads("mine"))
    }

    /** b57: past midnight an arrival (a resume, an alert) reads the tasks once, and the next screen opened does not again. */
    @Test
    fun pastMidnightAnArrivalReadsTheTasksOnceAndTheNextScreenNotAgain() {
        show()
        waitFor("2 late")
        assertEquals(1, reads("mine"))
        serverDay = today.plusDays(1)
        phoneDay = today.plusDays(1)
        arrives()
        compose.mainClock.advanceTimeBy(2 * INBOX_BURST_MS)
        waitFor("3 late")
        compose.waitForIdle()
        assertEquals("one reading for the arrival", 2, reads("mine"))
        place(Place.MORE).performClick()
        place(Place.COCKPIT).performClick()
        waitFor("3 late")
        compose.waitForIdle()
        assertEquals("the reading counted for the new day: no second one", 2, reads("mine"))
    }

    /** S-2: the page's clock moves on every minute: the date turns, and what is due that day becomes urgent, without a reading. */
    @Test
    fun theDateAndTheUrgentCountFollowTheClock() {
        var clock = today.atTime(23, 59)
        val due = WaitingItem("m", "approval", About.ATTENDANCE, Approvals.ATTENDANCE, "private-doc", null, today.plusDays(1).atTime(9, 0))
        val attendance = ServerAttendance(reader, none, Tracer())
        compose.setContent { ErpTheme(Palettes.LIGHT) { ServerCockpitScreen(attendance, onOpen = {}, open = Lead.entries.toSet(), inbox = Reading(true, listOf(due)), clock = { clock }) } }
        waitFor("1 waiting")
        shown(unbrokenDate(today))
        absent("urgent")
        val before = calls.size
        clock = today.plusDays(1).atTime(0, 0)
        compose.mainClock.advanceTimeBy(61_000)
        waitFor("1 urgent")
        shown(unbrokenDate(today.plusDays(1)))
        assertEquals(before, calls.size)
    }

    /** b42 (Opus B1): the start answer read but `my_attendance` not: Cockpit names it, and a pass reads it again. */
    @Test
    fun attendanceNotReadAfterAGoodStartIsReadAgainByAPass() {
        attendanceFails = true
        cockpit()
        waitFor("could not be checked")
        attendanceFails = false
        calls.clear()
        passNow()
        compose.waitForIdle()
        compose.waitUntil(WAIT_MS) { "my_attendance" in calls }
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("could not be checked", substring = true).fetchSemanticsNodes().isEmpty() }
    }

    /** The count beside "Tasks Today" says what it counts to a screen reader. */
    @Test
    fun theCountBesideTasksTodaySaysWhatItCounts() {
        show()
        waitFor("Tasks Today")
        assertEquals(1, compose.onAllNodesWithContentDescription("Tasks that need you today: 3", useUnmergedTree = true).fetchSemanticsNodes().size)
    }

    private fun cockpit(inbox: Reading<List<WaitingItem>>? = null, tasks: Reading<TaskBook>? = null, onOpen: (Lead) -> Unit = {}, onReload: () -> Unit = {}) {
        val attendance = ServerAttendance(reader, none, Tracer())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                ServerCockpitScreen(attendance, onOpen = onOpen, open = Lead.entries.toSet(), inbox = inbox, tasks = tasks?.let { it to AppSettings.DEFAULTS.tasksCount }, onReload = onReload)
            }
        }
    }

    /** A project manager has no check-in site and marks nobody: the heading names the sites he approves, and no other. */
    @Test
    fun aProjectManagerSeesTheSitesHeApproves() {
        fun site(name: String, approver: Boolean) = """{"name": "$name", "label": "Pretend $name", "supervisor": false, "approver": $approver, "verifier": false, "shifts": [], "assets": []}"""
        managerSites = listOf(site("North", true), site("South", true), site("West", false)).joinToString(",", "[", "]")
        cockpit()
        waitFor("Pretend North, Pretend South")
        absent("No site yet")
        absent("Pretend West")
    }

    /** S7: the tasks card through the server's Cockpit with the book read: counts by kind, one tap to Tasks. */
    @Test
    fun theTasksCardThroughTheServersCockpitWithTheBookRead() {
        val book = ServerTasks(reader, none, Tracer()).own()
        assertNotNull(book)
        calls.clear()
        val led = mutableListOf<Lead>()
        cockpit(tasks = Reading(true, book), onOpen = { led += it })
        waitFor("Tasks Today")
        val tasks = card("Tasks Today")
        assertTrue(tasks, "Tasks Today" in tasks && "2 late" in tasks && "1 today" in tasks && "Open all tasks" in tasks)
        absent("private-title")
        // No row for a kind with nothing in it.
        absent("To confirm")
        tap("Tasks Today")
        assertEquals(listOf(Lead.TASKS), led)
        // Cockpit itself asked the server for the attendance only.
        assertEquals(emptyList<String>(), calls.filter { it in setOf("mine", "board", "people", "waiting") })
    }

    /** S7, S6: the book unreadable is said on the card and never shown as none; without a connection with the plain mark. */
    @Test
    fun theTasksCardSaysWhenTheBookCouldNotBeRead() {
        var reloads = 0
        cockpit(tasks = Reading(true, null), onReload = { reloads++ })
        waitFor("Your tasks could not be read just now.")
        val failed = card("Tasks Today")
        assertTrue(failed, StatusKind.BAD.mark in failed && "No task needs you today." !in failed)
        shown("Could not check: tasks. What is shown may be incomplete.")
        // b42: a pass asks the frame to read again, without a tap.
        passNow()
        compose.waitForIdle()
        assertEquals(1, reloads)
    }

    @Test
    fun withoutAConnectionTheTasksCardUsesThePlainMarkNotTheFailureMark() {
        connected = false
        cockpit(tasks = Reading(true, null))
        waitFor("Your tasks could not be read just now.")
        shown("Offline")
        val offline = card("Tasks Today")
        assertTrue(offline, StatusKind.NONE.mark in offline && StatusKind.BAD.mark !in offline)
    }

    /** A reading still on its way is never shown as "could not be read"; and nobody's Inbox means no vault card. */
    @Test
    fun aReadingOnItsWayIsNotAFailureAndTheVaultIsOnlyForWhatWaits() {
        cockpit(inbox = Reading(), tasks = Reading())
        waitFor("Reading your day.")
        compose.waitUntil(WAIT_MS) { reads("team") >= 1 }
        compose.waitForIdle()
        shown("Reading your day.")
        absent("could not be read")
        absent("Could not be read")
    }

    /**
     * b125 (P159): the team's rejected entries ask nothing of the supervisor (the project manager reviews them): no
     * green card, no count; they stay in My sent records with their state.
     */
    @Test
    fun theRejectedEntriesAreNotOnTheGreenCard() {
        rejected = 2
        waiting = 0
        show()
        compose.waitUntil(WAIT_MS) { reads("my_records") >= 1 }
        waitFor("Crew Attendance")
        for (word in listOf("need you", "needs you", "rejected to correct", "Correct rejected", "Needs you now", "Open Inbox", "entries were rejected")) absent(word)
    }

    /**
     * b125, seen on the Samsung 17 Dec: three rejected team entries and one Inbox row returned before 1 December beside
     * two real decisions. The chip, the figure, the line and the bar say the same two; nothing about the rest.
     */
    @Test
    fun theCardAndTheBarCountOnlyWhatThePersonCanActOn() {
        rejected = 3
        waitingReply = Reply.Answer(200, fields = mapOf("items" to (listOf(
            """{"mark": "${"%032x".format(50)}", "reason": "returned", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "R1", "waiting_since": "2026-11-28 21:20:00"}""",
        ) + (1..2).map {
            """{"mark": "${"%032x".format(it)}", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "private-doc-$it", "waiting_since": "2026-11-28 21:20:00"}"""
        }).joinToString(",", "[", "]")))
        show()
        waitFor("2 waiting")
        compose.waitUntil(WAIT_MS) { reads("my_records") >= 1 && badge(Place.INBOX) == "Inbox: 2" }
        shown("2 to decide")
        for (word in listOf("need you", "rejected to correct", "Correct rejected", "3 waiting", "1 rejected", "2 rejected", "3 rejected")) absent(word)
    }

    /** Only an old returned row and rejected entries: nothing to act on, no card and no number on Inbox. */
    @Test
    fun onlyInformationGivesNoCardAndNoNumber() {
        rejected = 3
        waitingReply = Reply.Answer(200, fields = mapOf("items" to """[{"mark": "${"%032x".format(50)}", "reason": "returned", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "R1", "waiting_since": "2026-11-28 21:20:00"}]"""))
        show()
        waitFor("Crew Attendance")
        compose.waitUntil(WAIT_MS) { reads("waiting") >= 1 && reads("my_records") >= 1 }
        compose.waitForIdle()
        assertEquals(null, badge(Place.INBOX))
        for (word in listOf("1 waiting", "Waiting for fingerprint", "need you", "Needs you now", "Open Inbox", "rejected to correct")) absent(word)
        shown("Up to date.")
    }

    /** B1: nothing waits: no vault card at all; "Up to date." covers it. */
    @Test
    fun nothingWaitingMeansNoVaultCard() {
        cockpit(inbox = Reading(true, emptyList()))
        waitFor("Crew Attendance")
        shown("Up to date.")
        absent("Waiting for fingerprint")
        absent("Nothing waiting")
        absent("Open Inbox")
        absent("Approvals")
    }
}
