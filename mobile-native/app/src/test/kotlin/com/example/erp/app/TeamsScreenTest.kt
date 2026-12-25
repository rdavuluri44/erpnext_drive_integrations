package com.example.erp.app

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.TeamRequests
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Teams (A3, core TR rows) against a pretend server: the waiting requests by name, a first team asked for a worker
 * without a team with the new lead and the fingerprint, sent once with its request ID in the payload, a refusal in
 * words, a worker with a waiting request not offered, every look with 48 dp targets. Made-up people and sites only.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class TeamsScreenTest {
    @get:Rule
    val compose = createComposeRule()

    private val sent = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private val decided = CopyOnWriteArrayList<String>()
    private val teamReads = CopyOnWriteArrayList<Map<String, String?>>()
    /** TR7: what the outbox was given to keep. */
    private val keptItems = CopyOnWriteArrayList<com.example.erp.core.Pending>()
    private val server by lazy { ServerTeams(reader, writer, Tracer(), keep = { keptItems += it; true }, me = { "hr@example.com" }) }

    private val reader = Transport { method, args, _ ->
        when (method) {
            ServerAttendance.TEAM -> Reply.Answer(200, fields = mapOf("workers" to """[{"employee": "EMP-5", "employee_name": "Worker Five", "state": "Not recorded",
                "supervisor": "lead-a@example.com", "team_request_pending": false}]""", "total" to "1", "truncated" to "false", "missing" to "1")).also { teamReads += args }
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("user" to "hr@example.com", "sites" to """[{"name": "S1", "label": "Site A", "shifts": [{"name": "SH-1", "label": "Day"}], "shift_now": "SH-1", "assets": [],
                "may_request_team": true, "supervisors": [{"user": "lead-a@example.com", "label": "Lead A"}, {"user": "lead-b@example.com", "label": "Lead B"}]}]"""))
            com.example.erp.core.TeamDecisions.LIST -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "FTR-1", "kind": "Change", "employee": "EMP-9", "employee_name": "Worker Nine",
                "current_supervisor_name": "Lead A", "new_supervisor_name": "Lead B", "state": "Pending", "requested_at": "2026-12-12 09:30:00", "machine_required": 0, "can_decide": false}]"""))
            TeamRequests.UNASSIGNED -> Reply.Answer(200, fields = mapOf("workers" to """[{"name": "EMP-1", "employee_name": "Worker One", "team_request_pending": false},
                {"name": "EMP-2", "employee_name": "Worker Two", "team_request_pending": true}]""", "total" to "2", "truncated" to "false").also { assertEquals("S1", args["site"]) })
            else -> Reply.Answer(404)
        }
    }
    private val writer = Transport { method, args, _ ->
        sent += method to args
        answers.poll() ?: Reply.Answer(200, fields = mapOf("requests" to "[]"))
    }

    @Before
    fun forget() = TeamRequestIds.clear()

    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        ErpTheme(palette) { TeamsScreen(server, { what, done -> signed += what; done(true, null) }, onLeave = {}) }
    }

    private fun waitFor(text: String) = compose.waitUntil(30_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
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
    private fun checkTargets(where: String) {
        val min = with(compose.onRoot().fetchSemanticsNode().layoutInfo.density) { 48.dp.toPx() }
        for (node in compose.onAllNodes(SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall", node.size.height >= min - 1)
        }
    }

    @Test
    fun aFirstTeamIsAskedWithTheNewLeadAndOneFingerprint() {
        show()
        shown("From Lead A to Lead B.")
        checkTargets("the list")
        tap("Ask for a first team")
        shown("Worker One")
        shown("A request waits")
        assertEquals("a worker with a waiting request is not offered", 0, compose.onAllNodes(hasText("Worker Two") and hasClickAction()).fetchSemanticsNodes().size)
        tap("Worker One")
        tap("Ask with your fingerprint")
        shown(TeamRequests.NO_LEAD)
        assertTrue(signed.isEmpty())
        tap("Lead B")
        tap("Ask with your fingerprint")
        compose.waitUntil(30_000) { sent.isNotEmpty() }
        assertEquals(listOf("Ask for a team: Worker One, lead Lead B"), signed)
        val (method, args) = sent.single()
        assertEquals(TeamRequests.REQUEST, method)
        val payload = org.json.JSONObject(args["payload"]!!)
        assertEquals("S1", payload.getString("site"))
        assertEquals("lead-b@example.com", payload.getString("supervisor"))
        assertEquals("EMP-1", payload.getString("employee"))
        assertTrue(payload.getString("request_id").isNotEmpty())
        shown(TeamRequests.ASKED)
        checkTargets("the answer")
    }

    @Test
    fun aRefusalIsSaidInWords() {
        answers += Reply.Answer(417, fields = mapOf("code" to "other_department"))
        show(Palettes.DARK)
        tap("Ask for a first team")
        tap("Worker One")
        tap("Lead A")
        tap("Ask with your fingerprint")
        shown(TeamRequests.refusal("other_department")!!)
    }

    /** A3: a change of team lists the site's team (with its search) and names the lead now; the new lead is another one. */
    @Test
    fun aChangeOfTeamNamesTheLeadNowAndOffersAnother() {
        show()
        tap("Change a worker's team")
        shown("Worker Five")
        assertEquals("SH-1", teamReads.last()["shift"])
        tap("Worker Five")
        shown("Lead now: Lead A")
        assertEquals("the lead now is not offered", 0, compose.onAllNodes(hasText("Lead A") and hasClickAction()).fetchSemanticsNodes().size)
        tap("Lead B")
        tap("Ask with your fingerprint")
        compose.waitUntil(30_000) { sent.isNotEmpty() }
        assertEquals("EMP-5", org.json.JSONObject(sent.single().second["payload"]!!).getString("employee"))
    }

    /** TR7 (MD 9 Dec): a lost answer is kept in the outbox under the same request ID and sent by itself; no Try again. */
    @Test
    fun aLostAnswerIsKeptUnderTheSameRequestId() {
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        tap("Ask for a first team")
        tap("Worker One")
        tap("Lead B")
        tap("Ask with your fingerprint")
        shown(TeamRequests.KEPT)
        val item = keptItems.single()
        val (method, args) = sent.single()
        assertEquals(TeamRequests.REQUEST, item.method)
        assertEquals("exactly what was sent", args, item.args)
        assertEquals("the request ID is the item's", item.id, org.json.JSONObject(args["payload"]!!).getString("request_id"))
        assertEquals(TeamRequests.REQUEST, method)
        assertEquals(0, compose.onAllNodesWithText("Try again", substring = true).fetchSemanticsNodes().size)
        assertEquals(1, signed.size)
        assertTrue(com.example.erp.core.Outbox.keeps(TeamRequests.REQUEST))
    }

    /** TR7 follow-up: once the outbox keeps it, the outbox owns its ID; the same request asked again later gets a new ID. */
    @Test
    fun theSameRequestAskedAgainAfterTheKeptOneGetsANewId() {
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        tap("Ask for a first team")
        tap("Worker One")
        tap("Lead B")
        tap("Ask with your fingerprint")
        shown(TeamRequests.KEPT)
        // The outbox sent it (nothing waits any more); the same request is asked again from the start.
        tap("Back to Teams")
        tap("Ask for a first team")
        tap("Worker One")
        tap("Lead B")
        tap("Ask with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 2 }
        val ids = sent.map { org.json.JSONObject(it.second["payload"]!!).getString("request_id") }
        assertEquals(keptItems.single().id, ids[0])
        assertTrue("a new request ID, never told it was saved before", ids[0] != ids[1])
        shown(TeamRequests.ASKED)
    }

    /** TR7 (Opus review): a request already kept in the outbox is never sent again from the page; it says so. */
    @Test
    fun aRequestAlreadyKeptIsNotSentAgain() {
        val keptServer = ServerTeams(reader, writer, Tracer(), keep = { keptItems += it; true }, me = { "hr@example.com" }, keptId = { "x" })
        compose.setContent { ErpTheme(Palettes.LIGHT) { TeamsScreen(keptServer, { what, done -> signed += what; done(true, null) }, onLeave = {}) } }
        tap("Ask for a first team")
        tap("Worker One")
        tap("Lead B")
        tap("Ask with your fingerprint")
        shown(TeamRequests.KEPT)
        assertTrue("nothing sent", sent.isEmpty())
        assertTrue("nothing kept twice", keptItems.isEmpty())
    }

    /** Opus review: Teams uses the plain fingerprint question (`sign`), never the decisions' (`decide`): no signature is armed. */
    @Test
    fun theFrameAsksThePlainQuestionNotADecision() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, teams = server)
                AppFrame(state, { what, done -> signed += what; done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                    decide = { what, done -> decided += what; done(true, null) })
            }
        }
        compose.onNode(hasText("More") and androidx.compose.ui.test.isSelectable()).performClick()
        compose.waitForIdle()
        tap("Teams")
        tap("Ask for a first team")
        tap("Worker One")
        tap("Lead B")
        tap("Ask with your fingerprint")
        compose.waitUntil(30_000) { sent.isNotEmpty() }
        assertEquals(listOf("Ask for a team: Worker One, lead Lead B"), signed)
        assertTrue("never the decisions' question", decided.isEmpty())
    }

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    @Test
    fun outdoorLook() {
        show(Palettes.OUTDOOR)
        shown("Waiting for approval")
        checkTargets("outdoor")
    }
}
