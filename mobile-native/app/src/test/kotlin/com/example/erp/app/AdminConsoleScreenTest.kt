package com.example.erp.app

import androidx.activity.OnBackPressedDispatcher
import androidx.activity.compose.LocalOnBackPressedDispatcherOwner
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.WindowInfo
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performKeyInput
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.pressKey
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.example.erp.core.AdminConsole
import com.example.erp.core.AdminGroup
import com.example.erp.core.AdminJob
import com.example.erp.core.AdminLists
import com.example.erp.core.AdminPhone
import com.example.erp.core.AdminQueue
import com.example.erp.core.Approvals
import com.example.erp.core.Exceptions
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Part
import com.example.erp.core.Reply
import com.example.erp.core.SignupChecks
import com.example.erp.core.Why
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.After
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The admin's start page in the frame, against a pretend server: what waits counted from the lists, a list not read said
 * and never a 0, the eight groups, the jobs not in the app yet leading nowhere, the search, the approval rules, a job
 * opened from it leading back to it, the two panes of a tablet; 48 dp targets, every look's own colours, large text.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AdminConsoleScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    /** The server's own answer to `state`: none sent, those not closed. */
    private fun notDone(state: String?) = Reply.Answer(200, fields = mapOf("value" to if (state == "Open") "[$needsAnswer]" else "[$needsAnswer, $underReview]"))
    private val underReview = """
        {"name": "FAX-3", "kind": "No-location review", "opened_at": "2026-12-03 06:00:00", "site": "Site A", "employee": "EMP-4", "employee_name": "Staff Four",
         "window_from": "2026-11-24", "window_to": "2026-11-30", "no_location_check_ins": 5, "state": "Under review", "revision": 2, "can_review": true, "days_open": 5}"""
    private val needsAnswer = """
        {"name": "FAX-1", "kind": "No-location review", "opened_at": "2026-12-07 06:00:00", "site": "Site A", "employee": "EMP-2", "employee_name": "Staff Two",
         "window_from": "2026-12-01", "window_to": "2026-12-07", "no_location_check_ins": 3, "state": "Open", "revision": 1, "can_review": true, "days_open": 1},
        {"name": "FAX-2", "kind": "No-location review", "opened_at": "2026-12-01 06:00:00", "site": "Site A", "employee": "EMP-3", "employee_name": "Staff Three",
         "window_from": "2026-11-24", "window_to": "2026-11-30", "no_location_check_ins": 4, "state": "Open", "revision": 1, "can_review": false, "days_open": 7}"""

    /** Another answer than [notDone]; null: that one. */
    @Volatile
    private var problems: Reply? = null
    private val problemsAsked = CopyOnWriteArrayList<Map<String, String?>>()

    @Volatile
    private var phones: Reply = Reply.Answer(200, fields = mapOf("count" to "1", "items" to
        """[{"name": "FFP-1", "user": "sup@example.com", "full_name": "Supervisor One", "state": "Active", "face_granted": true, "attested_at": "2026-12-01 09:00:00",
        "last_contact": "2026-12-01 10:42:00", "revoked_at": null, "revoked_by": null, "revoked_reason": null, "revoked_kind": null, "lifted": false, "lifted_by": null, "lifted_at": null, "lift_reason": null}]"""))
    private val waiting = """[
        {"mark": "0123456789abcdef0123456789abcde0", "reason": "approval", "about": "zone", "doctype": "Field Site Zone", "docname": "Z-2", "site": "SITE-B", "waiting_since": "2026-12-10 08:00:00"},
        {"mark": "0123456789abcdef0123456789abcde1", "reason": "approval", "about": "zone", "doctype": "Field Site Zone", "docname": "Z-1", "site": "SITE-A", "waiting_since": "2026-12-12 08:00:00"},
        {"mark": "0123456789abcdef0123456789abcde2", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "FAE-2", "site": "SITE-A", "waiting_since": "2026-12-01 08:00:00"}]"""
    private val signup = """{"name": "PSR-A", "state": "Identity confirmed", "kind": "First phone", "employee": "EMP-1", "employee_name": "Worker A", "person_name": "Worker A",
        "email": "worker.a@example.com", "mobile": "+91 90000 00001", "requested_at": "2026-12-06 10:00:00", "expires_at": "2030-01-01 18:00:00",
        "checker_role": "project_manager", "identity_by": "pm@example.com", "identity_at": "2026-12-06 11:20:00", "id_document": "Driving licence",
        "approved_by": null, "approved_at": null, "link_handed": false, "number_verified": true, "version": "v1", "actions": ["approve", "refuse"]}"""

    /** What the server lists for an admin: one to approve, and the kinds that are not (older, so a wrong count shows in the age too). */
    private val notToApprove = listOf(
        "Identity confirmed" to "First phone" to "\"refuse\"", "Approved" to "First phone" to "\"approve\", \"refuse\"", "Pending identity" to "First phone" to "\"refuse\"",
        "Pending identity" to "First phone" to "\"confirm_identity\", \"refuse\"", "Enrolled" to "Re-key" to "\"undo\"",
    ).mapIndexed { i, (what, actions) ->
        signup.replace("PSR-A", "PSR-$i").replace("Identity confirmed", what.first).replace("First phone", what.second)
            .replace("\"approve\", \"refuse\"", actions).replace("2026-12-06 10:00:00", "2026-11-01 10:00:00")
    }

    @Volatile
    private var signups = "[${(notToApprove + signup).joinToString()}]"

    private val reader = Transport { method, args, _ ->
        when (method) {
            Exceptions.LIST -> (problems ?: notDone(args["state"])).also { problemsAsked += args }
            SignupChecks.PENDING -> Reply.Answer(200, fields = mapOf("items" to signups))
            Approvals.WAITING -> Reply.Answer(200, fields = mapOf("items" to waiting, "count" to "3"))
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("user" to "me@example.com", "sites" to
                """[{"name": "SITE-A", "label": "North tower", "shifts": [], "assets": []}, {"name": "SITE-B", "label": "South tower", "shifts": [], "assets": []}]"""))
            AdminLists.PHONES -> phones
            AdminPhone.SETTINGS -> Reply.Answer(200, fields = mapOf("owner" to "false", "pages" to """[
                {"page": "app", "items": [{"key": "grace_minutes", "label": "Grace minutes", "value": 15, "default": 10, "range": "0 to 120", "owner_only": false, "may_change": true}]},
                {"page": "approvals", "items": [{"key": "team_first", "label": "A worker's first team", "value": "Project manager", "default": "Project manager",
                "range": "Project manager, HR Head, Either", "owner_only": false, "may_change": true}]}]"""))
            else -> Reply.Answer(404)
        }
    }
    private val none = Transport { _, _, _ -> Reply.Answer(404) }

    /** A change waits at the server until it is counted down. */
    @Volatile
    private var hold: CountDownLatch? = null
    private val sent = CopyOnWriteArrayList<Map<String, String?>>()
    private val writer = Transport { _, args, _ ->
        sent += args
        hold?.await(WAIT_MS, TimeUnit.MILLISECONDS)
        Reply.Answer(200, fields = mapOf("code" to "done", "value" to args["value"]))
    }

    /** The window's width the screen sees, in dp; null: the real window's. */
    private var windowDp by mutableStateOf<Int?>(null)
    private var backs: OnBackPressedDispatcher? = null
    private var arrived by mutableIntStateOf(0)

    @Before
    @After
    fun forget() {
        AdminListIds.clear()
        AdminListIds.sending = false
    }

    private fun open(palette: Palette = Palettes.LIGHT, everyQueue: Boolean = false) {
        val state = FrameState(
            palette, testBuild = false, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f,
            adminLists = ServerAdminLists(reader, writer, Tracer(), openSms = { _, _ -> true }, user = { "me@example.com" }), adminPhone = true,
            exceptions = ServerExceptions(reader, none, Tracer()), settingsVersion = 7,
            accessRequests = if (everyQueue) ServerSignups(reader, none, Tracer()) { "me@example.com" } else null,
            zones = if (everyQueue) ServerZones(reader, none, Tracer()) { true } else null,
            inbox = if (everyQueue) ServerInbox(reader, none, Tracer()) { "me@example.com" } else null,
        )
        compose.setContent {
            ErpTheme(palette) {
                backs = LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher
                val base = LocalWindowInfo.current
                val density = LocalDensity.current
                val window = remember(base, density) {
                    object : WindowInfo by base {
                        override val containerSize: IntSize
                            get() = windowDp?.let { IntSize(with(density) { it.dp.roundToPx() }, base.containerSize.height) } ?: base.containerSize
                    }
                }
                CompositionLocalProvider(LocalWindowInfo provides window) {
                    AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, inboxChanged = arrived)
                }
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        tap(Tool.ADMIN_HOME.title)
        waitFor(AdminConsole.NEEDS_YOU)
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tappable(text: String) = compose.onAllNodes(hasText(text) and hasClickAction()).fetchSemanticsNodes().size
    private fun back() {
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitForIdle()
    }
    private fun row(queue: AdminQueue, words: String) = compose.waitUntil(WAIT_MS) {
        compose.onAllNodes(hasText(queue.title) and hasText(words, substring = true) and hasClickAction()).fetchSemanticsNodes().size == 1
    }

    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val taps = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(taps).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
    }

    private fun walk(palette: Palette) {
        open(palette)
        // One open and one under review; the open one this admin may not answer (`can_review`) is not theirs to do.
        row(AdminQueue.EXCEPTIONS, "2 waiting, the oldest for ")
        assertEquals(emptyMap<String, String?>(), problemsAsked.last())
        row(AdminQueue.REMOVED, "None removed")
        // Its own list is not on this server, so nothing speaks of it.
        absent(AdminQueue.ACCESS.title)
        absent(AdminConsole.NOTHING)
        shown(AdminConsole.NOT_COUNTED)
        for (group in AdminGroup.entries) shown(group.text)
        checkLayout("the start page")
        tap(AdminGroup.PHONES.text)
        shown(AdminJob.RECEIVERS.title)
        shown(AdminJob.NETWORK.title)
        checkLayout("a group")
    }

    @Test fun inLight() = walk(Palettes.LIGHT)
    @Test fun inDark() = walk(Palettes.DARK)
    @Test fun inOutdoor() = walk(Palettes.OUTDOOR)
    @Test @Config(fontScale = 2f) fun atDoubleFont() = walk(Palettes.LIGHT)

    @Test
    fun aListNotRead_saysSo_neverZero() {
        problems = Reply.Answer(500)
        open()
        row(AdminQueue.EXCEPTIONS, AdminConsole.NOT_READ)
        row(AdminQueue.REMOVED, "None removed")
        absent(AdminConsole.NOTHING)
        // Read again on a tap.
        problems = Reply.Answer(200, fields = mapOf("value" to "[]"))
        tap("Read it again")
        row(AdminQueue.EXCEPTIONS, "None waiting for you")
        shown(AdminConsole.NOTHING)
    }

    /** Requests that others decide, or that are approved already, stay on the Access requests page and are not counted. */
    @Test
    fun requestsNotToApproveNow_areNotCounted() {
        signups = "[${notToApprove.joinToString()}]"
        open(everyQueue = true)
        row(AdminQueue.ACCESS, "None waiting for you")
        tap(AdminQueue.ACCESS.title)
        shown("Waiting for the identity check")
    }

    /** Problems stand in the list, none for this admin: said about them, not about the list. */
    @Test
    fun problemsOfOthersOnly_noneWaitForYou() {
        problems = Reply.Answer(200, fields = mapOf("value" to "[$needsAnswer, $underReview]".replace("\"can_review\": true", "\"can_review\": false")))
        open()
        row(AdminQueue.EXCEPTIONS, "None waiting for you")
        shown("Nothing in these lists waits for you.")
    }

    /** As Inbox: a new alert while the page is open reads the lists again, once for a burst; the first reading is not repeated. */
    @Test
    fun aNewAlert_readsTheListsAgain() {
        open()
        row(AdminQueue.EXCEPTIONS, "2 waiting, the oldest for ")
        val before = problemsAsked.size
        problems = Reply.Answer(200, fields = mapOf("value" to "[]"))
        arrived++
        compose.waitForIdle()
        arrived++
        row(AdminQueue.EXCEPTIONS, "None waiting for you")
        assertEquals(before + 1, problemsAsked.size)
    }

    @Test
    fun aJobNotInTheAppYet_leadsNowhere() {
        open()
        shown(AdminGroup.HISTORY.text)
        assertEquals(0, tappable(AdminGroup.HISTORY.title))
        tap(AdminGroup.PHONES.text)
        shown(AdminConsole.NOT_YET)
        assertEquals(0, tappable(AdminJob.NETWORK.title))
        assertEquals(1, tappable(AdminJob.RECEIVERS.title))
        absent("web")
    }

    @Test
    fun aJobOpenedFromHere_leadsBackHere() {
        open()
        tap(AdminGroup.PHONES.text)
        tap(AdminJob.FACE_PHONES.text)
        shown("Supervisor One")
        back()
        // The group it was opened from, then the start page, then More.
        shown(AdminJob.RECEIVERS.title)
        back()
        shown(AdminConsole.NEEDS_YOU)
        back()
        shown(Tool.PEOPLE.text)
        // The same screen from More's own row leads back to More, not here.
        tap(Tool.PHONES.text)
        shown("Supervisor One")
        back()
        shown(Tool.ADMIN_HOME.text)
    }

    @Test
    fun theSearch_findsAJobByItsWords() {
        open()
        reach(compose.onNodeWithContentDescription("Search")).performClick()
        compose.waitForIdle()
        compose.onNode(hasSetTextAction()).performTextInput("receiver")
        shown(AdminJob.RECEIVERS.title)
        absent(AdminConsole.NEEDS_YOU)
        checkLayout("the search")
        compose.onNode(hasSetTextAction()).performTextInput(" zebra")
        shown(AdminConsole.NO_JOB)
    }

    @Test
    fun theApprovalRules_withTheFixedOnesAndTheHandover() {
        open()
        tap(AdminGroup.APPROVALS.text)
        tap(AdminJob.APPROVAL_RULES.title)
        shown("A worker's first team")
        absent("Grace minutes")
        shown(AdminJob.DELEGATION.title)
        for ((what, who) in AdminConsole.FIXED_RULES) {
            shown(what)
            shown(who)
            assertEquals(0, tappable(what))
        }
        checkLayout("the approval rules")
        // The number counts the phone app's and the face check's settings only.
        absent("version 7")
        tap(AdminJob.DELEGATION.title)
        shown(AdminConsole.DELEGATION)
        back()
        // Back where it was opened from, then to the group; opened from the group, back to the group.
        shown("A worker's first team")
        back()
        tap(AdminJob.DELEGATION.title)
        shown(AdminConsole.DELEGATION)
        back()
        shown(AdminJob.APPROVAL_RULES.title)
        absent("A worker's first team")
    }

    @Test
    fun theFaceSettings_sayTheirVersion() {
        open()
        tap(AdminGroup.FACES.text)
        tap(AdminJob.FACE_SETTINGS.title)
        shown("settings on this phone: version 7.")
        shown("No settings to show.")
    }

    @Test
    fun everyQueue_countedFromItsOwnList() {
        open(everyQueue = true)
        // Of the six the server lists, the one this admin must approve now (owner, 22 December 2026).
        row(AdminQueue.ACCESS, "1 waiting for ")
        // The attendance entry waiting in Inbox is no zone.
        row(AdminQueue.ZONES, "2 waiting, the oldest for ")
        shown(AdminConsole.NOT_COUNTED)
        // The site of the oldest waiting zone opens first; the way back is the list of sites, then here.
        tap(AdminQueue.ZONES.title)
        shown("Zones: South tower")
        back()
        shown("North tower")
        absent("Zones: South tower")
        back()
        shown(AdminConsole.NEEDS_YOU)
    }

    /** Two panes: the start page at the left, the group beside it; the same steps back. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun onATablet_theGroupOpensBesideTheList() {
        open()
        shown(AdminConsole.PICK)
        tap(AdminGroup.PHONES.text)
        absent(AdminConsole.PICK)
        shown(AdminJob.RECEIVERS.title)
        shown(AdminConsole.NEEDS_YOU)
        checkLayout("two panes")
        tap(AdminJob.FACE_PHONES.text)
        shown("Supervisor One")
        back()
        shown(AdminJob.RECEIVERS.title)
        shown(AdminConsole.NEEDS_YOU)
    }

    /** In two panes: the approval rules open at the right, one rule changed up to its fingerprint. */
    private fun changeARule() {
        tap(AdminGroup.APPROVALS.text)
        tap(AdminJob.APPROVAL_RULES.title)
        tap("A worker's first team")
        reach(compose.onNode(hasText("HR Head") and isSelectable())).performClick()
        compose.waitForIdle()
        tap("Next")
        reach(compose.onNode(hasSetTextAction() and hasText("Reason", substring = true))).performTextInput("The HR Head knows them")
        compose.waitForIdle()
    }

    private fun pressBack() {
        compose.runOnUiThread { backs!!.onBackPressed() }
        compose.waitForIdle()
    }

    /** The left Back, the left list, Esc and the phone's Back leave a signed change alone until its answer came. */
    @OptIn(ExperimentalTestApi::class)
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun onATablet_nothingLeavesAChangeOnItsWay() {
        val held = CountDownLatch(1)
        hold = held
        open()
        changeARule()
        tap("Change it with your fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("Sending. Wait for the answer.")
        compose.onAllNodesWithContentDescription("Back")[0].performClick()
        compose.waitForIdle()
        shown("Sending. Wait for the answer.")
        tap(AdminGroup.PHONES.text)
        shown("Sending. Wait for the answer.")
        tap(AdminQueue.REMOVED.title)
        shown("Sending. Wait for the answer.")
        // The focus in the search at the left, so the key surely reaches the page.
        reach(compose.onNode(hasSetTextAction())).performClick()
        compose.onNode(hasSetTextAction()).assertIsFocused().performTextReplacement("receiver")
        absent(AdminConsole.NEEDS_YOU)
        compose.onRoot().performKeyInput { pressKey(Key.Escape) }
        compose.waitForIdle()
        // The first Esc empties the search: it was heard. The second is a step back, refused.
        shown(AdminConsole.NEEDS_YOU)
        compose.onNode(hasSetTextAction()).assertIsFocused()
        compose.onRoot().performKeyInput { pressKey(Key.Escape) }
        compose.waitForIdle()
        shown("Sending. Wait for the answer.")
        pressBack()
        shown("Sending. Wait for the answer.")
        held.countDown()
        shown("Saved. A worker's first team: Project manager -> HR Head.")
        assertEquals(1, sent.size)
        compose.waitUntil(WAIT_MS) { !AdminListIds.sending }
        // The answer came: the list leads on again.
        tap(AdminGroup.PHONES.text)
        shown(AdminJob.RECEIVERS.title)
        absent("Saved. A worker's first team")
    }

    /** A change sent from another screen (People, left by the app's bar) is still on its way: it holds nothing here. */
    @Test
    fun aChangeSentElsewhere_holdsNothingHere() {
        AdminListIds.sending = true
        open()
        tap(AdminGroup.PHONES.text)
        shown(AdminJob.RECEIVERS.title)
        back()
        shown(AdminConsole.NEEDS_YOU)
        tap(AdminQueue.EXCEPTIONS.title)
        absent(AdminConsole.NOT_COUNTED)
        back()
        shown(AdminConsole.NOT_COUNTED)
        back()
        absent(AdminConsole.NOT_COUNTED)
    }

    /** Why a list was not read is the server's own reason, so a busy or failing server is asked again and a refusal is not. */
    @Test
    fun whyAListWasNotRead_isKept() {
        for ((status, why) in listOf(503 to Why.SERVER_FAILED, 429 to Why.SLOW_DOWN, 403 to Why.NOT_ALLOWED)) {
            val down = Transport { _, _, _ -> Reply.Answer(status) }
            assertEquals(Part.Missing(why), ServerInbox(down, none, Tracer()) { "me@example.com" }.waitingPart())
            assertEquals(why, ServerAdminLists(down, none, Tracer(), openSms = { _, _ -> true }, user = { "me@example.com" }).phones().why)
        }
        val lost = Transport { _, _, _ -> Reply.NoConnection("lost", sent = false) }
        assertEquals(Part.Missing(Why.NO_CONNECTION), ServerInbox(lost, none, Tracer()) { "me@example.com" }.waitingPart())
        val odd = Transport { _, _, _ -> Reply.Answer(200) }
        assertEquals(Part.Missing(Why.UNREADABLE), ServerInbox(odd, none, Tracer()) { "me@example.com" }.waitingPart())
    }

    /** Turned from wide to narrow and back while typing and while sending: what was typed, the send and its answer stay. */
    @Test
    fun turningThePhone_keepsWhatWasTypedAndTheAnswer() {
        val held = CountDownLatch(1)
        hold = held
        windowDp = 1100
        open()
        changeARule()
        windowDp = 400
        compose.waitForIdle()
        shown("The HR Head knows them")
        absent(AdminConsole.NEEDS_YOU)
        windowDp = 1100
        compose.waitForIdle()
        shown("The HR Head knows them")
        tap("Change it with your fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        windowDp = 400
        compose.waitForIdle()
        shown("Sending. Wait for the answer.")
        held.countDown()
        shown("Saved. A worker's first team: Project manager -> HR Head.")
        assertEquals(1, sent.size)
    }

    /** "/" goes to the search; Esc empties it, then goes back one step at a time, the open page first. */
    @OptIn(ExperimentalTestApi::class)
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun onATablet_theKeys() {
        open()
        compose.onRoot().performKeyInput { pressKey(Key.Slash) }
        compose.waitForIdle()
        compose.onNode(hasSetTextAction()).assertIsFocused().performTextReplacement("receiver")
        compose.waitForIdle()
        absent(AdminConsole.NEEDS_YOU)
        compose.onRoot().performKeyInput { pressKey(Key.Escape) }
        shown(AdminConsole.NEEDS_YOU)
        tap(AdminGroup.APPROVALS.text)
        tap(AdminJob.APPROVAL_RULES.title)
        // A page open at the right, the list still at the left.
        tap("A worker's first team")
        shown(AdminConsole.NEEDS_YOU)
        shown("Default: Project manager")
        checkLayout("a page in two panes")
        compose.onRoot().performKeyInput { pressKey(Key.Escape) }
        compose.waitForIdle()
        absent("Default: Project manager")
        shown("Always the same")
        compose.onRoot().performKeyInput { pressKey(Key.Escape) }
        compose.waitForIdle()
        absent("Always the same")
        shown(AdminJob.APPROVAL_RULES.title)
        assertFalse(AdminListIds.sending)
    }
}
