package com.example.erp.app

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.PlaceRead
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import com.example.erp.core.Zones
import java.time.LocalDateTime
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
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
 * Site zones (P215, S8, b86) against a pretend server: every look and size, the settings, a circle from the phone's
 * place, a zone approved and stopped, a refusal by its code, the walk invitations with the people search; each step
 * signed with the fingerprint and sent once; the project manager without the admin's parts.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ZonesScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val BOOT = """[{"name": "SITE-A", "label": "Site A", "supervisor": false, "approver": true, "verifier": false, "shifts": [], "assets": []}]"""
    }

    @get:Rule
    val compose = createComposeRule()

    @Before
    @After
    fun recovery() {
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    private class Sent(val method: String, val args: Map<String, String?>)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()

    @Volatile
    private var admin = true

    @Volatile
    private var mayDecide = "true"

    /** Set: what the walk invitations answer instead. */
    @Volatile
    private var invitationsInstead: Reply? = null

    /** #225: whether this server takes one fingerprint for a new zone and its approval; null: it does not say. */
    @Volatile
    private var approveSigned: String? = null

    @Volatile
    private var contract: String? = null

    /** #225: the walk kept on the phone, and the walk's questions: with the approval in it, or the plain one. */
    @Volatile
    private var keptWalk: String? = null
    private val approvals = CopyOnWriteArrayList<String>()
    private var plainSigned = 0

    private val zones = """[
        {"name": "FSZ-1", "zone_label": "North camp", "shape": "Circle", "status": "Proposed", "center_latitude": 12.97, "center_longitude": 77.59,
         "radius_m": 150.0, "area_m2": 70685.8, "points": [], "proposed_by": "pm@example.com", "proposed_by_name": "Meena", "proposed_by_role_word": "Project manager",
         "proposed_on": "2026-12-10 09:00:00", "decided_by": null, "decided_on": null},
        {"name": "FSZ-2", "zone_label": "Plant", "shape": "Polygon", "status": "Approved", "center_latitude": null, "center_longitude": null,
         "radius_m": null, "area_m2": 1200.0, "points": [[12.9, 77.5], [12.91, 77.5], [12.91, 77.51]], "proposed_by": "admin@example.com", "proposed_by_name": "Asha",
         "proposed_by_role_word": "Admin", "proposed_on": "2026-12-09 09:00:00", "decided_by": "admin@example.com", "decided_by_name": "Asha", "decided_by_role_word": "Admin", "decided_on": "2026-12-09 09:00:00"}
    ]"""

    /** P2 D3: the calls without a signal now, and every call read. */
    @Volatile
    private var dead: Set<String> = emptySet()
    private val calls = CopyOnWriteArrayList<String>()

    @Volatile
    private var refused: String? = null

    /** The zones' reading waits here (the test lets it go). */
    @Volatile
    private var hold: java.util.concurrent.CountDownLatch? = null

    private val reader = Transport { method, args, _ ->
        calls += method
        if (method == Zones.ZONES) hold?.await(10, java.util.concurrent.TimeUnit.SECONDS)
        if (method in dead) Reply.NoConnection("no signal") else if (method == refused) Reply.Answer(403, fields = mapOf("code" to "not_allowed")) else when (method) {
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("user" to "admin@example.com", "sites" to BOOT, "contract" to contract))
            Zones.ZONES -> Reply.Answer(
                200,
                fields = mapOf(
                    "ok" to "true", "site" to args["site"], "main_boundary" to "[]", "zones" to zones, "zone_approver" to "project_manager",
                    "outside_zones" to "refuse", "zone_max_distance_km" to "30.0", "may_decide" to mayDecide, "margin_m" to "10", "max_zones" to "8", "approve_signed" to approveSigned,
                ),
            )
            Zones.INVITATIONS -> invitationsInstead ?: Reply.Answer(
                200,
                fields = mapOf(
                    "ok" to "true",
                    "invitations" to """[{"name": "FSBT-1", "site": "SITE-A", "site_label": "Site A", "issued_to": "w@example.com", "issued_to_name": "Ravi",
                        "issued_to_role_word": "Supervisor", "issued_by": "admin@example.com", "issued_by_name": "Asha", "issued_by_role_word": "Admin", "expires_at": "2026-12-12 10:00:00"}]""",
                ),
            )
            Zones.PEOPLE -> Reply.Answer(
                200,
                fields = mapOf(
                    "ok" to "true", "more" to "false",
                    "people" to """[{"user": "w@example.com", "name": "Ravi", "role_word": "Supervisor", "department": "Civil"}]""",
                ),
            )
            else -> Reply.Answer(404)
        }
    }

    private val writer = Transport { method, args, _ ->
        sent += Sent(method, args)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-9", "status" to "Approved"))
    }

    private val server = ServerZones(reader, writer, Tracer(), isAdmin = { admin })
    private val walk = ServerWalk(reader, writer, Tracer(), { "admin@example.com" }, { emptyList() }, { keptWalk }, { true }, { _, _, done -> plainSigned++; done(KeyOutcome.Cancelled) }, signApproval = { _, _, what, _, done -> approvals += what; done(KeyOutcome.Cancelled) })

    @Volatile
    private var accuracyM = 6.0

    private val here = PlaceReader { done -> done(PlaceRead.Fix(12.9715987, 77.5945627, accuracyM, LocalDateTime.now())) }

    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        ErpTheme(palette) { ZonesScreen(server, here, { what, done -> signed += what; done(true, null) }, onLeave = {}, walk = walk) }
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
    private fun gone(text: String) = compose.waitUntil(WAIT_MS) { passNow(); compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isEmpty() }
    private fun type(label: String, text: String) {
        waitFor(label)
        val field = reach(compose.onNode(hasSetTextAction() and hasText(label, substring = true)))
        field.performTextClearance()
        field.performTextInput(text)
    }

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the window's side. */
    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val width = roots.maxOf { it.size.width }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= width + 1)
        }
    }

    private fun walk(palette: Palette) {
        show(palette)
        shown("Zones: Site A")
        shown("Who approves a new zone: Project manager")
        shown("A check-in outside every zone: refused")
        shown("A zone may be up to 30 km from the site")
        shown("North camp")
        shown("Waiting for approval")
        shown("Proposed by Meena (Project manager)")
        shown("In use")
        shown("Walked, 3 points")
        shown("Approve North camp")
        shown("Decline North camp")
        shown("Stop using Plant")
        absent("Approve Plant")
        shown("Ravi (Supervisor)")
        shown("Cancel the invitation of Ravi (Supervisor)")
        shown("Invite someone to walk this site")
        shown("Walk the edge of the site")
        absent("@example.com")
        checkLayout("${palette.name} / zones")
        tap("Change the zone settings")
        shown("Distance in km (1 to 200)")
        checkLayout("${palette.name} / settings")
    }

    @Test fun zonesLight() = walk(Palettes.LIGHT)

    @Test fun zonesDark() = walk(Palettes.DARK)

    @Test fun zonesOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun zonesAtDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun zonesOnATablet() = walk(Palettes.LIGHT)

    @Test
    fun theSettingsSendOnlyWhatChanged_signedOnce() {
        show()
        tap("Change the zone settings")
        tap("Keep for review")
        type("Distance in km", "12.5")
        type(Zones.REASON_LABEL, "Workers wait at the gate")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone_approver" to "project_manager", "outside_zones" to "review", "zone_max_distance_km" to "12.5"))
        tap("Save with your fingerprint")
        shown("Saved. The zone settings of Site A are changed.")
        val one = sent.single()
        assertEquals(Zones.SETTINGS, one.method)
        assertEquals(mapOf("site" to "SITE-A", "outside_zones" to "review", "zone_max_distance_km" to "12.5", "reason" to "Workers wait at the gate"), one.args)
        assertEquals("Change the zone settings of Site A: outside every zone: keep for review, up to 12.5 km", signed.single())
        shown("Back to the zones")
    }

    @Test
    fun aDistanceOutsideTheLimitsIsNotSent() {
        show()
        tap("Change the zone settings")
        type("Distance in km", "250")
        tap("Save with your fingerprint")
        shown(Zones.KM_PROBLEM)
        assertTrue(sent.isEmpty())
        assertTrue(signed.isEmpty())
    }

    /** Review 5: a rough place is said and never filled in as the centre. */
    @Test
    fun aRoughPlaceIsNotUsedAsTheCentre() {
        accuracyM = 45.0
        show()
        tap("Add a circle zone")
        tap("Use this phone's place as the centre")
        shown(Zones.centreTooRough(45.0)!!)
        absent("12.97")
        absent("77.59")
        absent("This phone's place, within")
    }

    @Test
    fun aCircleTakesThePhonesPlace_andARefusalIsSaidByItsCode() {
        show()
        tap("Add a circle zone")
        type("Name of the zone", "Camp 2")
        tap("Use this phone's place as the centre")
        shown("This phone's place, within 6 m.")
        type("Radius in metres", "120")
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "zone_too_far", "message" to "This zone is more than 30 km from the site."))
        tap("Add with your fingerprint")
        shown(Zones.refusal("zone_too_far")!!)
        absent("more than 30 km")
        val one = sent.single()
        assertEquals(Zones.CIRCLE, one.method)
        assertEquals(mapOf("site" to "SITE-A", "label" to "Camp 2", "latitude" to "12.971599", "longitude" to "77.594563", "radius_m" to "120"), one.args)
        // The form stays to fix and send again.
        shown("Add with your fingerprint")
    }

    @Test
    fun aZoneIsApprovedWithItsReason() {
        show()
        tap("Approve North camp")
        type(Zones.REASON_LABEL, "Checked on the map")
        tap("Approve with your fingerprint")
        shown("Saved. The zone is in use now.")
        val one = sent.single()
        assertEquals(Zones.DECIDE, one.method)
        assertEquals(mapOf("zone" to "FSZ-1", "decision" to "approve", "reason" to "Checked on the map"), one.args)
        assertEquals("Approve the zone \"North camp\" at Site A", signed.single())
    }

    @Test
    fun aZoneAlreadyDecidedLeadsBackToTheList() {
        show()
        tap("Stop using Plant")
        type(Zones.REASON_LABEL, "Plant moved")
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "zone_not_open"))
        tap("Stop using with your fingerprint")
        shown(Zones.refusal("zone_not_open")!!)
        assertEquals(Zones.RETIRE, sent.single().method)
        tap("Back to the zones")
        shown("Zones: Site A")
    }

    /** Review 1: a lost answer, by whether the call left the phone; never "Try again" as a button, never "done only once". */
    @Test
    fun anAnswerLostAfterSendingCannotTell() {
        show()
        tap("Approve North camp")
        type(Zones.REASON_LABEL, "Checked on the map")
        answers += Reply.NoConnection("timeout", sent = true)
        tap("Approve with your fingerprint")
        shown(Zones.NOT_TOLD)
        absent("No answer came. It may")
        absent("only once")
        absent("Approve with your fingerprint")
        shown("Back to the zones")
        assertEquals(1, sent.size)
    }

    private fun reads(method: String) = calls.count { it == method }

    /** P2 D3: read again without a tap once the connection is back; the invitations alone without touching the zones. */
    @Test
    fun theZonesAreReadAgainWhenTheConnectionReturns() {
        dead = setOf(Zones.ZONES, Zones.INVITATIONS)
        show()
        waitFor(Why.NO_CONNECTION.sentence)
        absent("North camp")
        dead = setOf(Zones.INVITATIONS)
        passNow()
        shown("North camp")
        waitFor(Why.NO_CONNECTION.sentence)
        val before = reads(Zones.ZONES)
        dead = emptySet()
        compose.waitUntil(WAIT_MS) { passNow(); compose.onAllNodesWithText("Ravi", substring = true).fetchSemanticsNodes().isNotEmpty() }
        assertEquals("the zones stood there: not read again", before, reads(Zones.ZONES))
        val invites = reads(Zones.INVITATIONS)
        passNow()
        compose.waitForIdle()
        assertEquals("nothing is missing: nothing is read", listOf(before, invites), listOf(reads(Zones.ZONES), reads(Zones.INVITATIONS)))
        assertTrue(sent.isEmpty())
    }

    /** A list read before stays on the page, with its time and closed to every step, however often it is tried without a signal. */
    @Test
    fun aKeptListStaysDrawnWhileItIsReadAgain() {
        show()
        shown("Approve North camp")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true"))
        tap("Cancel the invitation of Ravi")
        dead = setOf(Zones.ZONES, Zones.INVITATIONS)
        tap("Read the list again")
        shown("As of")
        repeat(3) {
            val before = reads(Zones.ZONES)
            val gate = java.util.concurrent.CountDownLatch(1)
            hold = gate // this reading is on its way until the test lets it go
            // More than one is offered: a pass is left out while the reading before it still ends.
            compose.waitUntil(WAIT_MS) { if (reads(Zones.ZONES) == before) passNow(); reads(Zones.ZONES) > before }
            compose.waitForIdle()
            absent("Reading the zones.") // at once: [shown] waits, and would outlast the reading
            shown("North camp")
            absent("Approve North camp")
            hold = null
            gate.countDown()
            shown("As of")
        }
        dead = emptySet()
        compose.waitUntil(WAIT_MS) { passNow(); compose.onAllNodesWithText("Approve North camp", substring = true).fetchSemanticsNodes().isNotEmpty() }
        gone("As of") // the zones and the invitations are two readings
    }

    /** The invitations alone without a signal: the kept ones say from when they are, and none can be cancelled. */
    @Test
    fun keptInvitationsSayTheirTimeAndAreClosed() {
        show()
        shown("Approve North camp")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true"))
        tap("Cancel the invitation of Ravi")
        dead = setOf(Zones.INVITATIONS)
        tap("Read the list again")
        shown("Approve North camp")
        shown("As of")
        shown("Ravi")
        absent("Cancel the invitation of Ravi")
        dead = emptySet()
        compose.waitUntil(WAIT_MS) { passNow(); compose.onAllNodesWithText("Cancel the invitation of Ravi", substring = true).fetchSemanticsNodes().isNotEmpty() }
        gone("As of") // the zones and the invitations are two readings
    }

    /** A kept list without a single invitation says from when it is too. */
    @Test
    fun aKeptEmptyInvitationsListSaysItsTime() {
        invitationsInstead = Reply.Answer(200, fields = mapOf("ok" to "true", "invitations" to "[]"))
        show()
        shown("No open invitation.")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true"))
        tap("Approve North camp")
        type(Zones.REASON_LABEL, "Checked on the map")
        tap("Approve with your fingerprint")
        dead = setOf(Zones.INVITATIONS)
        tap("Back to the zones")
        shown("As of")
        shown("No open invitation.")
    }

    @Test
    fun theSitesAreReadAgainWhenTheConnectionReturns() {
        dead = setOf(ServerAttendance.BOOTSTRAP)
        show()
        waitFor(Why.NO_CONNECTION.sentence)
        dead = emptySet()
        passNow()
        shown("North camp")
    }

    @Test
    fun refusedZonesAreNotReadByThemselves() {
        refused = Zones.ZONES
        show()
        waitFor("Try again")
        val before = reads(Zones.ZONES)
        repeat(3) { passNow(); compose.waitForIdle() }
        assertEquals(before, reads(Zones.ZONES))
    }

    /** P2 D3: a reading closes an open page, so none comes by itself while one is open: what was typed stays. */
    @Test
    fun aFormIsNotClosedByAReading() {
        dead = setOf(Zones.INVITATIONS)
        show()
        waitFor(Why.NO_CONNECTION.sentence)
        tap("Change the zone settings")
        type(Zones.REASON_LABEL, "Workers wait at the gate")
        val before = listOf(reads(Zones.ZONES), reads(Zones.INVITATIONS))
        dead = emptySet()
        repeat(3) { passNow(); compose.waitForIdle() }
        assertEquals(before, listOf(reads(Zones.ZONES), reads(Zones.INVITATIONS)))
        shown("Workers wait at the gate")
        shown("Save with your fingerprint")
    }

    @Test
    fun nothingSentWithoutSignalKeepsTheForm() {
        show()
        tap("Approve North camp")
        type(Zones.REASON_LABEL, "Checked on the map")
        answers += Reply.NoConnection("no route", sent = false)
        tap("Approve with your fingerprint")
        shown(Zones.NOT_SENT)
        absent(Zones.NOT_TOLD)
        absent("No connection.")
        absent("only once")
        absent("Back to the zones")
        shown("Approve with your fingerprint")
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
    }

    /** b92 (S8 owner review): a reason too short is said on the phone; nothing is signed or sent. */
    @Test
    fun aReasonTooShortIsRefusedBeforeSending() {
        show()
        tap("Decline North camp")
        tap("Decline with your fingerprint")
        shown(Presence.REASON_SHORT)
        type(Zones.REASON_LABEL, "far")
        tap("Decline with your fingerprint")
        shown(Presence.REASON_SHORT)
        assertTrue(sent.isEmpty())
        assertTrue(signed.isEmpty())
    }

    @Test
    fun aSettingsChangeWithoutAReasonIsNotSent() {
        show()
        tap("Change the zone settings")
        tap("Keep for review")
        tap("Save with your fingerprint")
        shown(Presence.REASON_SHORT)
        assertTrue(sent.isEmpty())
        assertTrue(signed.isEmpty())
    }

    /** b92: the key-phone rule's refusals in words, never the server's sentence; the form stays. */
    @Test
    fun phoneOnlyAndReasonNeededAreSaidInWords() {
        show()
        tap("Approve North camp")
        type(Zones.REASON_LABEL, "Checked on the map")
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "phone_only", "message" to "Server words A."))
        tap("Approve with your fingerprint")
        shown(Zones.refusal("phone_only")!!)
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "reason_needed", "message" to "Server words B."))
        tap("Approve with your fingerprint")
        shown(Presence.REASON_SHORT)
        answers += Reply.Answer(401, fields = mapOf("ok" to "false", "code" to "away_today", "message" to "Server words C."))
        tap("Approve with your fingerprint")
        shown(Presence.refusal("away_today")!!)
        absent("Server words")
        assertEquals(3, sent.size)
        assertTrue(sent.all { it.args["reason"] == "Checked on the map" && "remarks" !in it.args })
    }

    /** b92: a decider's circle with a reason is sent with it; without one it waits for approval, said in words. */
    @Test
    fun aCircleWithoutAReasonWaits_withOneItGoesWithIt() {
        show()
        tap("Add a circle zone")
        type("Name of the zone", "Camp 3")
        type("Latitude of the centre", "12.97")
        type("Longitude of the centre", "77.59")
        type("Radius in metres", "100")
        type("Why?", "ok")
        tap("Add with your fingerprint")
        shown(Presence.REASON_SHORT)
        assertTrue(sent.isEmpty())
        type("Why?", " ")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-9", "label" to "Camp 3", "status" to "Proposed"))
        tap("Add with your fingerprint")
        shown("Saved. The zone waits for approval.")
        assertTrue("reason" !in sent.single().args)
    }

    @Test
    fun aCircleOfSomeoneWhoMayNotDecideSaysItWaits() {
        mayDecide = "false"
        admin = false
        show()
        tap("Add a circle zone")
        shown(Zones.WAITS)
        absent("Why?")
    }

    /** The invitations are read again by themselves only without a connection, so another failure there has its button. */
    @Test
    fun invitationsThatDidNotLoadHaveTheirButton() {
        invitationsInstead = Reply.Answer(429)
        show()
        shown("Didn't work.")
        invitationsInstead = null
        tap("Try again")
        shown("Cancel the invitation of Ravi")
        absent("Didn't work.")
        assertEquals(0, sent.size)
    }

    @Test
    fun theProjectManagerSeesNoSettingsChangeAndNoInvitations() {
        admin = false
        mayDecide = "false"
        show()
        shown("North camp")
        shown("Add a circle zone")
        absent("Change the zone settings")
        absent("Walk invitations")
        absent("Invite someone")
        absent("Walk the edge of the site")
        absent("Approve North camp")
        absent("Stop using Plant")
    }

    @Test
    fun theAdminInvitesSomeoneFoundByName_onceOpenIsSaidInItsWords() {
        show()
        tap("Invite someone to walk this site")
        type("Name of the person", "R")
        absent("Ravi")
        shown("Type at least 2 letters of the name.")
        type("Name of the person", " Ra ")
        tap("Find")
        shown("Ravi (Supervisor, Civil)")
        answers += Reply.Answer(409, "open", mapOf("ok" to "false", "code" to "token_already_open", "name" to "FSBT-1", "expires_at" to "2026-12-12 10:00:00"))
        tap("Invite Ravi (Supervisor, Civil)")
        shown("This person already has an open invitation for this site. Cancel it first to give a new one.")
        assertEquals("Invite Ravi (Supervisor, Civil) to walk Site A once", signed.single())
        val one = sent.single()
        assertEquals(Zones.INVITE, one.method)
        assertEquals(mapOf("site" to "SITE-A", "user" to "w@example.com"), one.args)
        absent("FSBT-1")
        absent("@example.com")
    }

    @Test
    fun theAdminWalksTheSiteFromItsZones() {
        show()
        tap("Walk a new zone")
        shown("Walk a new zone: Site A")
        shown("Name of the zone")
    }

    // #225: one fingerprint approves too only where the server's `zones` says `approve_signed`.
    // The last kept point is where the phone stands ([here]), so no new point is recorded on the way to the question.
    private fun signAWalkFromTheZones() {
        contract = "015040a7ec2c"
        keptWalk = """{"site": "SITE-A", "label": "Site A", "zone_walk": true, "zone": "Camp", "reason": "New camp opened", "session": "FSBS-1", "accuracy_m": 20.0, "max_points": 500,
            "points": [[12.97, 77.59, 5.0, "2026-12-10 09:00:00"], [12.971, 77.59, 5.0, "2026-12-10 09:00:10"], [12.9715987, 77.5945627, 5.0, "2026-12-10 09:00:20"]], "signed": null, "signature": null}"""
        answers += Reply.Answer(409, "open", mapOf("ok" to "false", "code" to "session_open", "yours" to "true", "session" to "FSBS-1", "count" to "3"))
        show()
        tap("Walk a new zone")
        tap("Go on with the walk")
        tap("Finish the walk")
        tap("Save with your fingerprint")
        shown(WALK_NOT_SIGNED)
    }

    @Test
    fun aServerThatTakesItIsAskedForTheApprovalWithTheWalk() {
        approveSigned = "true"
        signAWalkFromTheZones()
        assertTrue(approvals.single(), approvals.single().startsWith("Zone \"Camp\" at Site A\n"))
        assertEquals(0, plainSigned)
    }

    @Test
    fun anOlderServerIsNeverSentAnApprovalWithTheWalk() {
        signAWalkFromTheZones()
        assertEquals(1, plainSigned)
        assertTrue(approvals.isEmpty())
    }
}
