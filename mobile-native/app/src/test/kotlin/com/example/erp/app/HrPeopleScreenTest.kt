package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.DocLists
import com.example.erp.core.NewFaces
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.concurrent.CopyOnWriteArrayList
import org.json.JSONArray
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** R29: HR's area against a pretend server (`get_list` as HR, core DocLists L4 to L6), every look, the frame's row and its way to Inbox. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class HrPeopleScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private val calls = CopyOnWriteArrayList<Map<String, String?>>()

    /** Null: 21 people in all, served from `limit_start`; set: this answer instead. */
    @Volatile
    private var people: Reply? = null

    private fun people(args: Map<String, String?>): Reply = people ?: run {
        val start = args["limit_start"]!!.toInt()
        val end = minOf(21, start + args["limit_page_length"]!!.toInt())
        Reply.Answer(200, fields = mapOf("value" to "[" + (start + 1..end).joinToString(",") { """{"name": "HR-EMP-%04d", "employee_name": "Worker %02d", "department": "Site", "designation": null, "status": "Active"}""".format(it, it) } + "]"))
    }

    private val server = ServerHrPeople(Transport { method, args, _ ->
        assertEquals(DocLists.LIST, method)
        calls += args
        when (args["doctype"]) {
            DocLists.EMPLOYEE -> people(args)
            DocLists.LEAVE -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "LA-1", "employee": "HR-EMP-0001", "leave_type": "Casual Leave", "from_date": "2026-12-01", "to_date": "2026-12-02", "total_leave_days": 2, "status": "Approved", "docstatus": 1}]"""))
            DocLists.ATTENDANCE -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "ATT-1", "employee": "HR-EMP-0001", "attendance_date": "2026-12-03", "status": "Present"}]"""))
            else -> Reply.Answer(404)
        }
    })

    private var inbox = 0
    private var view: android.view.View? = null

    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        view = LocalView.current
        ErpTheme(palette) { HrPeopleScreen(server, onLeave = {}, onInbox = { inbox++ }, onExceptions = null) }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tap(text: String) {
        waitFor(text)
        reach(compose.onNode(hasText(text, substring = true) and hasClickAction())).performClick()
    }
    private fun secure(): Boolean = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    private fun walk(palette: Palette) {
        show(palette)
        shown("Worker 01")
        val min = with(compose.onRoot().fetchSemanticsNode().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) assertTrue("${palette.name}: a tap target is too small", node.size.height >= min - 1)
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test
    fun peopleArePagedSearchedAndAPersonsLeaveAndAttendanceAreReadAsHr() {
        show()
        shown("Worker 01")
        assertTrue("people's records are kept off screenshots", secure())
        assertEquals("0", calls.last()["limit_start"])
        absent("Worker 21")
        tap("Show more")
        shown("Worker 21")
        assertEquals("20", calls.last()["limit_start"])
        // The search goes to the server as a `like` on the name or the ID; its own % is a letter, never a wildcard.
        reach(compose.onNode(hasSetTextAction())).performTextInput("50%")
        reach(compose.onNode(hasText("Search") and hasClickAction() and !hasSetTextAction())).performClick()
        compose.waitUntil(WAIT_MS) { calls.last()["or_filters"] != null }
        assertEquals("""[["Employee","employee_name","like","%50\\%%"],["Employee","name","like","%50\\%%"]]""", calls.last()["or_filters"])
        tap("Worker 01")
        shown("Casual Leave")
        shown("Present")
        val leave = calls.first { it["doctype"] == DocLists.LEAVE }
        assertEquals(JSONArray(listOf(listOf(DocLists.LEAVE, "employee", "=", "HR-EMP-0001"))).toString(), leave["filters"])
        assertTrue(calls.any { it["doctype"] == DocLists.ATTENDANCE })
        absent("web")
        absent("computer")
    }

    @Test
    fun hrsApprovalsAreOneTapAwayInInbox() {
        show()
        tap("Approvals waiting for HR: Inbox")
        assertEquals(1, inbox)
    }

    @Test
    fun aRefusedListSaysWhyNeverNobody() {
        people = Reply.Answer(403)
        show()
        shown(Why.NOT_ALLOWED.sentence)
        absent("Nobody found.")
    }

    @Test
    fun aDamagedRowMakesTheListUnreadableNeverShorter() {
        people = Reply.Answer(200, fields = mapOf("value" to """[{"name": "HR-EMP-0001", "employee_name": "Fine"}, {"employee_name": "No ID"}]"""))
        show()
        shown(Why.UNREADABLE.sentence)
        absent("No ID")
        absent("Fine")
    }

    /** P290 (core NewFaces): HR's list of new face registrations, only on a server with it; paged, state in mark and words. */
    @Test
    fun newFaceRegistrationsAreListedForHrOnAServerWithThem() {
        val asked = CopyOnWriteArrayList<Map<String, String?>>()
        fun row(n: Int) = """{"employee": "HR-EMP-%04d", "employee_name": "Worker %02d", "site": "qndsirq6it", "site_label": "Site A", "registered_at": "2026-12-17 11:43:00", "registered_by_name": "Meena", "registered_by_role_word": "HR Exec", "closest_other_score": 0.41, "state": "%s", "decided_by": null, "decided_at": null}""".format(n, n, if (n == 1) "waiting" else "rejected")
        var on by mutableStateOf(false)
        val faces = ServerHrPeople(Transport { method, args, _ ->
            when (method) {
                NewFaces.LIST -> {
                    asked += args
                    val start = args["start"]!!.toInt()
                    val end = minOf(21, start + args["limit"]!!.toInt())
                    Reply.Answer(200, fields = mapOf("registrations" to "[" + (start + 1..end).joinToString(",") { row(it) } + "]", "more" to (end < 21).toString()))
                }
                else -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            }
        }, newFacesOn = { on })
        compose.setContent { ErpTheme(Palettes.LIGHT) { HrPeopleScreen(faces, onLeave = {}, onInbox = null, onExceptions = null) } }
        waitFor("Search")
        absent("New face registrations")
        assertTrue(asked.isEmpty())
        on = true
        compose.waitForIdle()
        tap("New face registrations")
        shown("Worker 01")
        shown("◷ Waiting for the project manager")
        waitFor("Registered by Meena (HR Exec)") // on every row
        waitFor("Closest other face: 0.4100")
        waitFor("Site: Site A")
        absent("qndsirq6it")
        waitFor("✗ Rejected")
        assertEquals("0", asked.last()["start"])
        absent("Worker 21")
        tap("Show more")
        shown("Worker 21")
        assertEquals("20", asked.last()["start"])
        val min = with(compose.onRoot().fetchSemanticsNode().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) assertTrue("a tap target is too small", node.size.height >= min - 1)
    }

    /** The frame offers HR's area only with its server part (core Access.hrArea), under More, group Work. */
    @Test
    fun theFrameOffersItOnlyToHr() {
        val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        var hr by mutableStateOf<ServerHrPeople?>(null)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, hrPeople = hr),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        absent("People in HR")
        hr = server
        compose.waitForIdle()
        tap("People in HR")
        shown("Worker 01")
    }
}
