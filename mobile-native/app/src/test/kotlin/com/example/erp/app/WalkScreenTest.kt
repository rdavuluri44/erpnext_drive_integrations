package com.example.erp.app

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.BoundaryWalk
import com.example.erp.core.Grant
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
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The walk screen (b91, cleanup 3.56 a) against a pretend S5 server: points from the phone's place while the page is
 * open (a rough or made-up place said and left out), sent in order with `seq`, a lost answer sent again by itself, a
 * walk kept on the phone going on after a stop, the close signed once, a zone walk renamed, a cancel.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class WalkScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val SETTINGS = """{"point_accuracy_m": 20.0, "max_points": 500, "min_area_m2": 100.0, "max_area_m2": 50000000.0}"""
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>)

    private val sent = CopyOnWriteArrayList<Sent>()

    /** Answers given first, before the pretend server's own. */
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signedDocs = CopyOnWriteArrayList<String>()

    /** What the pretend server keeps of the open walk. */
    @Volatile
    private var serverCount = 0

    @Volatile
    private var stored: String? = null

    /** The server's contract: S4 with S5 (seq, no zones) unless a test says otherwise. */
    @Volatile
    private var contract = "3b1c4c8c58ca"

    @Volatile
    private var history = "[]"

    /** A `bootstrap` answer other than the usual one. */
    @Volatile
    private var bootstrap: Reply? = null

    private var grants by mutableStateOf<List<Grant.SiteBoundary>>(emptyList())

    private val reader = Transport { method, _, _ ->
        when (method) {
            ServerAttendance.BOOTSTRAP -> bootstrap ?: Reply.Answer(200, fields = mapOf("user" to "walker@example.com", "contract" to contract))
            BoundaryWalk.BOUNDARY -> Reply.Answer(200, fields = mapOf("ok" to "true", "points" to "[]", "history" to history))
            else -> Reply.Answer(404)
        }
    }

    private val writer = Transport { method, args, _ ->
        sent += Sent(method, args)
        answers.poll() ?: when (method) {
            BoundaryWalk.START -> Reply.Answer(200, fields = mapOf("ok" to "true", "session" to "FSBS-1", "settings" to SETTINGS))
            BoundaryWalk.ADD_POINTS -> {
                serverCount = maxOf(serverCount, (args["seq"]?.toInt() ?: (serverCount + 1)) - 1 + JSONArray(args["points"]).length())
                Reply.Answer(200, fields = mapOf("ok" to "true", "count" to serverCount.toString()))
            }
            BoundaryWalk.CLOSE -> Reply.Answer(200, fields = mapOf("ok" to "true", "site" to "SITE-A", "points" to serverCount.toString(), "area_m2" to "1200.0"))
            BoundaryWalk.CANCEL -> Reply.Answer(200, fields = mapOf("ok" to "true"))
            else -> Reply.Answer(404)
        }
    }

    /** #225: the questions that also ask for the approval; with [hold] one stays open until [open] is called. */
    private val questions = CopyOnWriteArrayList<String>()
    private var hold = false
    private var open: () -> Unit = {}

    /** A sign-out was confirmed: no write is taken ([Account.whileIn]). */
    @Volatile
    private var signingOut = false

    /** b97: what the key's question answers; null: signed. */
    private var keyAnswer: KeyOutcome<ByteArray>? = null

    private val server = ServerWalk(
        reader, writer, Tracer(), user = { "walker@example.com" }, grants = { grants },
        load = { stored }, save = { text -> (text == null || !signingOut).also { if (it) stored = text } },
        sign = { _, signed, done -> signedDocs += signed; done(keyAnswer ?: KeyOutcome.Done(byteArrayOf(1, 2, 3))) },
        signApproval = { _, drawn, what, signed, done ->
            assertTrue("the walk's own first line", !drawn)
            questions += what
            signedDocs += signed
            open = { done(keyAnswer ?: KeyOutcome.Done(byteArrayOf(4, 5, 6))) }
            if (!hold) open()
        },
    )

    /** The fixes the phone gives, one per reading; none left: the reading waits. */
    private val fixes = ConcurrentLinkedQueue<PlaceRead>()

    @Volatile
    private var waiting: ((PlaceRead) -> Unit)? = null
    private val place = PlaceReader { done -> fixes.poll()?.let(done) ?: run { waiting = done } }

    /** One more fix: to the reading that waits, or queued for the next. */
    private fun give(read: PlaceRead) {
        val reading = waiting
        if (reading == null) fixes += read else {
            waiting = null
            compose.runOnUiThread { reading(read) }
        }
    }

    /** A fix [step] times 11 m north of the start. */
    private fun fix(step: Int, accuracyM: Double = 5.0, mock: Boolean = false) =
        PlaceRead.Fix(12.9716 + step * 0.0001, 77.5946, accuracyM, LocalDateTime.of(2026, 12, 10, 9, 0, step), mock)

    @Before
    fun start() {
        Recover.reset()
        Recover.known(true)
    }

    @After
    fun end() {
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    private fun show(zone: Boolean = false, mayDecide: Boolean = false, approveSigned: Boolean = false) = compose.setContent {
        ErpTheme(Palettes.LIGHT) { WalkPage(server, "SITE-A", "Site A", zone, place, mayDecide = mayDecide, approveSigned = approveSigned, onBack = {}) }
    }

    private fun doc(i: Int) = JSONObject(String(java.util.Base64.getUrlDecoder().decode(signedDocs[i]), Charsets.UTF_8))
    private fun closes() = sent.filter { it.method == BoundaryWalk.CLOSE }

    /** #225: a zone walk finished by a person who may approve zones, on a server that takes the approval's signature. */
    private fun walkedZone(reason: String?, mayDecide: Boolean = true, approveSigned: Boolean = true) {
        contract = "89bdaff6678a"
        show(zone = true, mayDecide = mayDecide, approveSigned = approveSigned)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2).copy(longitude = 77.5956))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        reason?.let { type("Why?", it) }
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
    private fun type(label: String, text: String) {
        waitFor(label)
        val field = reach(compose.onNode(hasSetTextAction() and hasText(label, substring = true)))
        field.performTextClearance()
        field.performTextInput(text)
    }

    private fun tapTargets(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
    }

    private fun sentPoints(): List<Pair<Int, Int>> = sent.filter { it.method == BoundaryWalk.ADD_POINTS }.map { (it.args["seq"]?.toInt() ?: 0) to JSONArray(it.args["points"]).length() }

    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    /** A walk kept on the phone at SITE-A: 3 points sent under FSBS-1, and a signed close when [signed]. */
    private fun keptWalk(signed: Boolean = false, zone: String? = null) {
        val held = JSONArray((0..2).map { JSONArray().put(12.9716 + it * 0.0001).put(77.5946).put(5.0).put("2026-12-10 09:00:0$it") })
        stored = JSONObject().put("site", "SITE-A").put("label", "Site A").put("zone_walk", zone != null).put("zone", zone ?: JSONObject.NULL).put("session", "FSBS-1")
            .put("accuracy_m", 20.0).put("max_points", 500).put("points", held)
            .put("signed", if (signed) "eyJ4IjoxfQ" else JSONObject.NULL).put("signature", if (signed) "AQID" else JSONObject.NULL).toString()
    }

    private fun walkAndSave() {
        show()
        shown(WALK_WHAT)
        tapTargets("before the walk")
        fixes += listOf(fix(0), fix(1), fix(1, accuracyM = 35.0), fix(2, mock = true), fix(2), fix(3))
        tap("Start the walk")
        shown("Points: 4")
        shown("All points are sent.")
        shown("Distance so far: 33 m")
        tapTargets("walking")
        // Every point once, in walking order, each batch from the next walking number.
        val batches = sentPoints()
        assertEquals((1..4).toList(), batches.flatMap { (from, n) -> (from until from + n).toList() })
        tap("Finish the walk")
        tap("Save with your fingerprint")
        shown(BoundaryWalk.CLOSED)
        val close = sent.single { it.method == BoundaryWalk.CLOSE }
        assertEquals("FSBS-1", close.args["session"])
        assertEquals("AQID", close.args["signature"])
        val doc = JSONObject(String(java.util.Base64.getUrlDecoder().decode(signedDocs.single()), Charsets.UTF_8))
        assertEquals(close.args["signed"], signedDocs.single())
        assertEquals("walker@example.com", doc.getString("user"))
        assertEquals("SITE-A", doc.getString("site"))
        assertEquals("FSBS-1", doc.getString("session"))
        val rows = doc.getJSONArray("points")
        assertEquals(4, rows.length())
        assertEquals(1, rows.getJSONArray(0).getInt(0))
        assertEquals("2026-12-10 09:00:03", rows.getJSONArray(3).getString(4))
        assertNull("a saved walk is no longer kept on the phone", stored)
    }

    @Test
    fun aWalkIsRecordedSentInOrderAndSavedWithOneSignature() = walkAndSave()

    @Test
    @Config(fontScale = 2.0f)
    fun aWalkAtDoubleFontSize() = walkAndSave()

    @Test
    fun aRoughOrMadeUpPlaceIsSaidAndLeftOut() {
        show()
        fixes += fix(0, accuracyM = 35.0)
        tap("Start the walk")
        shown("This phone's place is known only within 35 m; a point must be within 20 m.")
        shown("Points: 0")
        give(fix(0, mock = true))
        shown(BoundaryWalk.MADE_UP)
        assertTrue(sentPoints().isEmpty())
    }

    @Test
    fun aLostAnswerIsSentAgainByItself() {
        show()
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "session" to "FSBS-1", "settings" to SETTINGS))
        answers += Reply.NoConnection("timeout", sent = true)
        fixes += fix(0)
        tap("Start the walk")
        shown("No answer yet. The points are kept on this phone and are sent by themselves.")
        assertEquals(listOf(1 to 1), sentPoints())
        passNow()
        shown("All points are sent.")
        assertEquals("the same batch again, with its seq", listOf(1 to 1, 1 to 1), sentPoints())
    }

    @Test
    fun aWalkKeptOnThePhoneGoesOnAfterTheAppWasStopped() {
        keptWalk()
        serverCount = 2
        answers += Reply.Answer(409, "open", mapOf("ok" to "false", "code" to "session_open", "yours" to "true", "session" to "FSBS-1", "count" to "2"))
        show()
        shown("A walk is kept on this phone: 3 points")
        tap("Go on with the walk")
        shown("All points are sent.")
        assertEquals("only point 3, after the 2 the server kept", listOf(3 to 1), sentPoints())
        shown("Points: 3")
    }

    @Test
    fun aZoneWalkWhoseNameWasTakenIsSavedUnderANewName() {
        // S8 (zones, no seq): the only servers whose walk takes `zone`.
        contract = "5e492f859333"
        show(zone = true)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        // b120 (slower build machine): the start is sent off the main thread; read once its answer is on screen.
        shown("All points are sent.")
        assertEquals("Camp", sent.first { it.method == BoundaryWalk.START }.args["zone"])
        tap("Finish the walk")
        answers += Reply.Answer(409, "taken", mapOf("ok" to "false", "code" to "zone_label_taken", "walk_open" to "true"))
        tap("Save with your fingerprint")
        shown("This site already has a zone with this name. Choose another name.")
        type("New name of the zone", "Camp 2")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Proposed"))
        tap("Save with this name")
        shown(BoundaryWalk.ZONE_PROPOSED)
        val closes = sent.filter { it.method == BoundaryWalk.CLOSE }
        assertEquals(listOf("Camp", "Camp 2"), closes.map { it.args["zone"] })
        assertEquals("the same signed close, one fingerprint", 1, signedDocs.size)
        assertEquals(closes[0].args["signed"], closes[1].args["signed"])
        assertTrue("no seq on S8", sentPoints().all { it.first == 0 })
        assertTrue("without a reason none is sent: the zone waits", closes.none { "reason" in it.args })
    }

    /** W26 (b92, S8 owner review): a zone walk's reason; too short is said before the fingerprint; kept for a close sent again. */
    @Test
    fun aZoneWalksReasonIsCheckedBeforeSigningAndSentWithTheClose() {
        contract = "89bdaff6678a"
        show(zone = true, mayDecide = true)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        type("Why?", "ok")
        tap("Save with your fingerprint")
        shown(Presence.REASON_SHORT)
        assertTrue("nothing signed", signedDocs.isEmpty())
        assertTrue("nothing sent", sent.none { it.method == BoundaryWalk.CLOSE })
        type("Why?", " New camp opened ")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Approved"))
        tap("Save with your fingerprint")
        shown(BoundaryWalk.ZONE_APPROVED)
        assertEquals("New camp opened", sent.single { it.method == BoundaryWalk.CLOSE }.args["reason"])
    }

    /** b97 (Opus): a close made while another fingerprint question is open is told so; its points stay and Save stays. */
    @Test
    fun aCloseWhileAnotherQuestionIsOpenKeepsThePoints() {
        show()
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        // What MainActivity's guard answers when a question is open already (keySigned, keyOutcome).
        keyAnswer = keyOutcome(null, LockResult.Trouble("Another fingerprint question is open. Try again."))
        tap("Save with your fingerprint")
        shown("Another fingerprint question is open. Try again.")
        assertTrue("nothing sent", sent.none { it.method == BoundaryWalk.CLOSE })
        assertNotNull("the walk and its points stay kept", stored)
        shown("Save with your fingerprint")
        keyAnswer = null
        tap("Save with your fingerprint")
        compose.waitUntil(5_000) { sent.any { it.method == BoundaryWalk.CLOSE } }
        assertEquals(1, sent.count { it.method == BoundaryWalk.CLOSE })
    }

    /** b92 follow-up: only a person who may approve zones is asked for a reason; others see that it waits. */
    @Test
    fun aZoneWalkOfSomeoneWhoMayNotDecideSaysItWaits() {
        contract = "89bdaff6678a"
        show(zone = true)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        shown(Zones.WAITS)
        absent("Why?")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Proposed"))
        tap("Save with your fingerprint")
        shown(BoundaryWalk.ZONE_PROPOSED)
        assertTrue("reason" !in sent.single { it.method == BoundaryWalk.CLOSE }.args)
    }

    /** b92 follow-up: a guard refusal as 401 (Frappe's AuthenticationError) is said by its code, never as signed out. */
    @Test
    fun aZoneCloseRefusedByTheGuardWith401IsSaidInItsWords() {
        contract = "89bdaff6678a"
        show(zone = true, mayDecide = true)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        type("Why?", "New camp opened")
        answers += Reply.Answer(401, "away", mapOf("ok" to "false", "code" to "away_today", "message" to "Server words."))
        tap("Save with your fingerprint")
        shown(Presence.refusal("away_today")!!)
        absent(Why.SIGNED_OUT.sentence)
        absent("Server words")
        absent("Cancel this walk")
    }

    /** b92 follow-up: a signed walk is never offered to be thrown away for a guard refusal. */
    @Test
    fun aZoneCloseRefusedKeySuspendedOffersNoCancel() {
        contract = "89bdaff6678a"
        show(zone = true, mayDecide = true)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        answers += Reply.Answer(409, "suspended", mapOf("ok" to "false", "code" to "key_suspended"))
        tap("Save with your fingerprint")
        shown(Presence.refusal("key_suspended")!!)
        absent("Cancel this walk")
    }

    /** b92 follow-up: a 401 without a code on a zone-walk close is still signed out. */
    @Test
    fun aZoneClose401WithoutACodeIsSignedOut() {
        contract = "89bdaff6678a"
        show(zone = true, mayDecide = true)
        type("Name of the zone", "Camp")
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        answers += Reply.Answer(401, "signed out", emptyMap())
        tap("Save with your fingerprint")
        shown(Why.SIGNED_OUT.sentence)
    }

    // #225: one fingerprint for the walk and the zone's approval; F4: a field changed at the question changes nothing.
    @Test
    fun aTypedReasonAsksOnceAndSignsTheApprovalToo() {
        walkedZone(" New camp opened ")
        answers += Reply.NoConnection("timeout", sent = true)
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Approved", "may_decide" to "true"))
        hold = true
        tap("Save with your fingerprint")
        type("Why?", "Something else")
        compose.runOnUiThread { open() }
        shown("No answer yet.")
        passNow()
        shown(BoundaryWalk.ZONE_APPROVED)
        val asked = questions.single().lines()
        assertEquals("Zone \"Camp\" at Site A", asked[0])
        assertTrue(asked[1], asked[1].startsWith("Area: About ") && asked[1] != "Area: About 0 m²")
        assertEquals("You approve it now.", asked[2])
        assertEquals("Why: New camp opened", asked.last())
        assertEquals("one signature", listOf("Camp", "New camp opened"), signedDocs.single().let { listOf(doc(0).getString("label"), doc(0).getString("reason")) })
        assertEquals("sent again unchanged", closes()[0].args, closes()[1].args)
        assertEquals(listOf("Camp", "New camp opened", "BAUG", signedDocs.single()), listOf("zone", "reason", "signature", "signed").map { closes()[0].args[it] })
    }

    // #225: the name is signed with the approval, so a new name asks for one new fingerprint; the old signature is not sent again.
    @Test
    fun aNewNameForAnApprovedWalkAsksAgain() {
        walkedZone("New camp opened")
        answers += Reply.Answer(409, "taken", mapOf("ok" to "false", "code" to "zone_label_taken", "walk_open" to "true"))
        tap("Save with your fingerprint")
        type("New name of the zone", "Camp 2")
        keyAnswer = KeyOutcome.Cancelled
        tap("Save with your fingerprint")
        shown(WALK_NOT_SIGNED)
        assertEquals("not signed: nothing sent", 1, closes().size)
        keyAnswer = null
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Approved", "may_decide" to "true"))
        tap("Save with your fingerprint")
        shown(BoundaryWalk.ZONE_APPROVED)
        assertEquals(listOf("Camp", "Camp 2"), closes().map { it.args["zone"] })
        assertEquals(signedDocs.last(), closes()[1].args["signed"])
        assertEquals("Camp 2", doc(2).getString("label"))
        assertEquals("New camp opened", doc(2).getString("reason"))
        assertTrue("\"Camp 2\"" in questions.last())
    }

    // #225: after the app was stopped, the signed name and reason go again, whatever the page's fields hold by then.
    @Test
    fun aKeptApprovalGoesAgainAsItWasSigned() {
        contract = "89bdaff6678a"
        keptWalk(signed = true, zone = "Camp")
        val signed = java.util.Base64.getUrlEncoder().withoutPadding().encodeToString("""{"label":"Camp","reason":"New camp opened","signed_at":"2026-12-24T10:15:00+05:30"}""".toByteArray())
        stored = JSONObject(stored!!).put("reason", "New camp opened").put("signed", signed).toString()
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Proposed", "may_decide" to "true"))
        show(zone = true, mayDecide = true, approveSigned = true)
        type("Name of the zone", "Another name")
        tap("Go on with the walk")
        shown(Zones.APPROVE_IT)
        assertEquals(listOf("Camp", "New camp opened", signed), listOf("zone", "reason", "signed").map { closes().single().args[it] })
        assertTrue("no second fingerprint", signedDocs.isEmpty())
    }

    /** #225: without a reason, and on an older server: today's signature and question. */
    private fun plain(approveSigned: Boolean, reason: String?) {
        walkedZone(reason, approveSigned = approveSigned)
        tap("Save with your fingerprint")
        compose.waitUntil(WAIT_MS) { closes().isNotEmpty() }
        assertTrue(questions.isEmpty())
        assertEquals(setOf("user", "site", "session", "points", "closed_at"), doc(0).keys().asSequence().toSet())
        assertEquals(reason, closes().single().args["reason"])
    }

    @Test
    fun withoutAReasonOnlyTheWalkIsSigned() = plain(approveSigned = true, reason = null)

    @Test
    fun onAnOlderServerOnlyTheWalkIsSigned() = plain(approveSigned = false, reason = "New camp opened")

    @Test
    fun aKeptZoneWalksReasonGoesAgainWithTheSignedClose() {
        contract = "89bdaff6678a"
        keptWalk(signed = true, zone = "Camp")
        stored = JSONObject(stored!!).put("reason", "New camp opened").toString()
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Approved"))
        show(zone = true)
        tap("Go on with the walk")
        shown(BoundaryWalk.ZONE_APPROVED)
        assertEquals("New camp opened", sent.single { it.method == BoundaryWalk.CLOSE }.args["reason"])
    }

    /** b92 follow-up: a kept walk that is no longer open starts anew without the earlier walk's reason. */
    @Test
    fun aNewWalkAfterTheKeptOneEndedStartsWithoutItsReason() {
        contract = "89bdaff6678a"
        keptWalk(zone = "Camp")
        stored = JSONObject(stored!!).put("reason", "Old reason here").toString()
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "session" to "FSBS-2", "settings" to SETTINGS))
        show(zone = true, mayDecide = true)
        tap("Go on with the walk")
        shown(WALK_NEW)
        fixes += listOf(fix(1), fix(2))
        give(fix(0))
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        waitFor("Why?")
        absent("Old reason here")
        tap("Save with your fingerprint")
        waitFor(BoundaryWalk.ZONE_SAVED)
        assertTrue("reason" !in sent.single { it.method == BoundaryWalk.CLOSE }.args)
    }

    @Test
    fun aZoneWalkOnAServerWithoutZonesSendsNothing() {
        contract = "ca5cbfaaff58"
        show(zone = true)
        type("Name of the zone", "Camp")
        tap("Start the walk")
        shown(WALK_NO_ZONES)
        assertTrue("not even a start: the walk would replace the site's edge", sent.isEmpty())
    }

    /** Points of this zone walk were sent before the app stopped: "nothing was sent" is not said of it. */
    @Test
    fun aZoneWalkSentBeforeIsNotCalledUnsent() {
        contract = "ca5cbfaaff58"
        keptWalk(zone = "Camp")
        show(zone = true)
        tap("Go on with the walk")
        shown(WALK_NO_ZONES_YET)
        absent("Nothing was sent")
        assertTrue(sent.isEmpty())
    }

    /** The fingerprint question of the close does not open: the points were sent, so only "not signed" is said. */
    @Test
    fun aQuestionThatDidNotOpenNeverCallsAWalkUnsent() {
        show()
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        keyAnswer = keyOutcome(null, LockResult.Trouble(FINGERPRINT_NOT_OPENED))
        tap("Save with your fingerprint")
        shown(WALK_NOT_SIGNED)
        absent("Nothing was sent")
    }

    /** After "Sign out" a new walk is neither kept nor started; a walk that had begun is never called unsent. */
    @Test
    fun onceASignOutIsConfirmedNoWalkIsTaken() {
        signingOut = true
        answers += Reply.Answer(401) // the phone's own: the call does not leave ([Account])
        show()
        tap("Start the walk")
        shown(com.example.erp.core.Why.SIGNED_OUT.sentence)
        absent("Nothing was sent")
        assertNull("not kept", stored)
        assertEquals("nothing after the refused start", listOf(BoundaryWalk.START), sent.map { it.method })
    }

    @Test
    fun aWalkUnderWayWhenASignOutIsConfirmedIsNotCalledUnsent() {
        show()
        fixes += listOf(fix(0), fix(1), fix(2))
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        val before = stored
        signingOut = true
        answers += Reply.Answer(401)
        tap("Save with your fingerprint")
        shown(com.example.erp.core.Why.SIGNED_OUT.sentence)
        absent("Nothing was sent")
        assertEquals("as it was, for the wipe", before, stored)
    }

    @Test
    fun aZoneWalkIsOfferedOnlyOnAZoneServer() {
        grants = listOf(Grant.SiteBoundary("SITE-A", "Site A", LocalDateTime.of(2026, 12, 12, 10, 0), 3600))
        contract = "ca5cbfaaff58"
        compose.setContent { ErpTheme(Palettes.LIGHT) { WalkInvitesScreen(server, place, onLeave = {}) } }
        shown("Walk the edge of Site A")
        compose.waitForIdle()
        absent("Walk a new zone")
    }

    @Test
    fun aZoneWalkIsOfferedOnAZoneServer() {
        grants = listOf(Grant.SiteBoundary("SITE-A", "Site A", LocalDateTime.of(2026, 12, 12, 10, 0), 3600))
        contract = "5e492f859333"
        compose.setContent { ErpTheme(Palettes.LIGHT) { WalkInvitesScreen(server, place, onLeave = {}) } }
        shown("Walk a new zone of Site A")
    }

    @Test
    fun aWalkTheServerEndedIsNeverMixedIntoANewOne() {
        keptWalk()
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "session" to "FSBS-2", "settings" to SETTINGS))
        show()
        tap("Go on with the walk")
        shown(WALK_NEW)
        shown("Points: 0")
        assertTrue("the old points are not sent to the new walk", sentPoints().isEmpty())
    }

    @Test
    fun aKeptSignedCloseIsSettledByReadingTheBoundaryFirst() {
        keptWalk(signed = true)
        history = """[{"name": "FSBS-1", "recorded_by": "walker@example.com", "closed_at": "2026-12-10 09:10:00", "area_m2": 1200.0}]"""
        show()
        tap("Go on with the walk")
        shown(BoundaryWalk.CLOSED)
        assertTrue("no new start and no second close", sent.isEmpty())
        assertNull(stored)
    }

    @Test
    fun aKeptSignedCloseNotYetAcceptedIsSentAgainAsSigned() {
        keptWalk(signed = true)
        serverCount = 3
        show()
        tap("Go on with the walk")
        shown(BoundaryWalk.CLOSED)
        val close = sent.single()
        assertEquals(BoundaryWalk.CLOSE, close.method)
        assertEquals("eyJ4IjoxfQ", close.args["signed"])
        assertTrue("no second fingerprint", signedDocs.isEmpty())
    }

    @Test
    fun onAnOlderServerTheWalkHeldOnThePhoneMayBeCancelled() {
        // S8 (no seq): `start` refuses with the code only.
        contract = "5e492f859333"
        keptWalk()
        answers += Reply.Answer(409, "open", mapOf("ok" to "false", "code" to "session_open"))
        show()
        tap("Go on with the walk")
        shown(WALK_OPEN_HERE)
        tap("Cancel this walk")
        shown(BoundaryWalk.CANCELLED)
        assertEquals(mapOf("session" to "FSBS-1"), sent.single { it.method == BoundaryWalk.CANCEL }.args)
    }

    @Test
    fun aKeptSignedZoneCloseIsNotSentWhereTheWalkTakesNoZone() {
        contract = "ca5cbfaaff58"
        keptWalk(signed = true, zone = "Camp")
        show(zone = true)
        tap("Go on with the walk")
        shown(WALK_NO_ZONES_YET)
        absent("Nothing was sent") // its points were sent before, and its close may have been
        assertTrue(sent.isEmpty())
    }

    @Test
    fun aKeptZoneWalkThatCannotGoOnHereMayBeRemovedAfterAQuestion() {
        contract = "ca5cbfaaff58"
        keptWalk(signed = true, zone = "Camp")
        show(zone = true)
        tap("Go on with the walk")
        shown(WALK_NO_ZONES_YET)
        tap("Remove the walk from this phone")
        shown("Its points are thrown away.")
        assertTrue("asked first", stored != null)
        tap("Yes, remove it")
        shown(WALK_REMOVED)
        assertNull(stored)
        assertTrue(sent.isEmpty())
    }

    /** P370 row 8: a kept walk that cannot be read (damaged, or not opened: [Safe.read]'s "") is asked about, never replaced by a start. */
    @Test
    fun p370_row8_aKeptWalkThatCannotBeReadIsAskedAboutBeforeItIsReplaced() {
        stored = ""
        show()
        shown(WALK_UNREADABLE)
        absent("Start the walk")
        assertEquals("left as it is", "", stored)
        tap("Remove the walk from this phone")
        assertEquals("asked first", "", stored)
        tap("No, keep it")
        assertEquals("", stored)
        tap("Remove the walk from this phone")
        tap("Yes, remove it")
        shown(WALK_REMOVED)
        assertNull(stored)
        assertTrue(sent.isEmpty())
    }

    @Test
    fun signedOutWhileSettlingAKeptZoneCloseIsSaidAsSignedOut() {
        bootstrap = Reply.Answer(401)
        keptWalk(signed = true, zone = "Camp")
        show(zone = true)
        tap("Go on with the walk")
        shown(com.example.erp.core.Why.SIGNED_OUT.sentence)
        absent(WALK_NO_ZONES_YET)
        assertTrue(sent.isEmpty())
    }

    @Test
    fun aCancelOfAWalkAlreadyEndedPromisesNothing() {
        contract = "5e492f859333"
        keptWalk()
        answers += Reply.Answer(409, "open", mapOf("ok" to "false", "code" to "session_open"))
        answers += Reply.Answer(409, "closed", mapOf("ok" to "false", "code" to "session_closed"))
        show()
        tap("Go on with the walk")
        tap("Cancel this walk")
        shown(WALK_ALREADY_ENDED)
        absent(BoundaryWalk.CANCELLED)
    }

    @Test
    fun aKeptSignedZoneCloseGoesAgainOnAZoneServer() {
        contract = "5e492f859333"
        keptWalk(signed = true, zone = "Camp")
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-3", "zone_status" to "Approved"))
        show(zone = true)
        tap("Go on with the walk")
        shown(BoundaryWalk.ZONE_APPROVED)
        assertEquals("Camp", sent.single { it.method == BoundaryWalk.CLOSE }.args["zone"])
    }

    @Test
    fun aCloseSentAgainAndRefusedAsClosedOffersNoCancel() {
        keptWalk(signed = true)
        answers += Reply.Answer(409, "closed", mapOf("ok" to "false", "code" to "session_closed"))
        show()
        tap("Go on with the walk")
        shown(BoundaryWalk.CLOSE_NOT_KNOWN)
        compose.waitForIdle()
        absent("Cancel this walk")
    }

    @Test
    fun aRefusedSignatureOffersToCancel() {
        fixes += listOf(fix(0), fix(1), fix(2))
        show()
        tap("Start the walk")
        shown("Points: 3")
        shown("All points are sent.")
        tap("Finish the walk")
        answers += Reply.Answer(409, "bad", mapOf("ok" to "false", "code" to "signature_mismatch"))
        tap("Save with your fingerprint")
        shown("The signed points differ from the ones the company system kept.")
        tap("Cancel this walk")
        shown(BoundaryWalk.CANCELLED)
    }

    @Test
    fun walkASiteIsInMoreOnlyWithAnInvitation() {
        val phoneCheck = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phoneCheck, "Test Phone", "0.1.0", true, true, false, lux = 24f, walk = server),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        absent(Tool.WALK.title)
        compose.runOnIdle { grants = listOf(Grant.SiteBoundary("SITE-A", "Site A", LocalDateTime.of(2026, 12, 12, 10, 0), 3600)) }
        shown(Tool.WALK.title)
    }

    @Test
    fun aWalkIsCancelledAfterAQuestion() {
        show()
        fixes += fix(0)
        tap("Start the walk")
        shown("Points: 1")
        tap("Cancel the walk")
        shown("Every point recorded is thrown away.")
        tap("Yes, cancel the walk")
        shown(BoundaryWalk.CANCELLED)
        assertEquals(mapOf("session" to "FSBS-1"), sent.single { it.method == BoundaryWalk.CANCEL }.args)
        assertNull(stored)
    }

    // ---- P302: corner points.

    private fun cornerServer(on: String = "yes", max: Int = 50, minStood: Int = 3) {
        contract = BoundaryWalk.CORNER_CONTRACTS.first()
        bootstrap = Reply.Answer(200, fields = mapOf("user" to "walker@example.com", "contract" to contract,
            "settings" to """{"boundary_corner_points": "$on", "boundary_corner_offset_max_m": $max, "boundary_corner_min_stood": $minStood}"""))
    }

    private fun sentRows(): List<JSONObject> = sent.filter { it.method == BoundaryWalk.ADD_POINTS }.flatMap { s -> JSONArray(s.args["points"]).let { a -> (0 until a.length()).map(a::getJSONObject) } }

    @Test
    fun theCornerWayIsOfferedOnlyWhereTheServerTakesItAndTheAdminAllows() {
        show()
        shown(WALK_WHAT)
        compose.waitForIdle()
        absent("Tap the corners")
    }

    @Test
    fun theCornerWayIsNotOfferedWhileTheAdminSwitchedItOff() {
        cornerServer(on = "no")
        show()
        shown(WALK_WHAT)
        compose.waitForIdle()
        absent("Tap the corners")
    }

    private fun cornersAndSave() {
        cornerServer()
        show()
        shown(BoundaryWalk.CORNERS_WHAT)
        tap("Tap the corners")
        shown(BoundaryWalk.CORNER_STAND)
        shown("No corner yet.")
        assertEquals("corners", sent.first { it.method == BoundaryWalk.START }.args["way"])
        tapTargets("tapping the corners")
        // Nothing by itself: a fix is read only for a tap.
        give(fix(0))
        compose.waitForIdle()
        shown("Corners: 0")
        tap("This is a corner")
        shown("Corner 1 recorded, within 5 m.")
        // A rough place is said and never taken silently.
        fixes += fix(5, accuracyM = 35.0)
        tap("This is a corner")
        shown("This phone's place is known only within 35 m; a corner needs 20 m. Not used.")
        shown("Corners: 1")
        fixes += fix(5)
        tap("This is a corner")
        shown("Corner 2 recorded")
        // A corner nobody can reach: typed from here, the direction picked (no compass in the test phone).
        tap("This corner cannot be reached")
        shown(BoundaryWalk.CORNER_TYPED_WHAT)
        shown(BoundaryWalk.NO_COMPASS)
        shown("Type a distance from 1 to 15 m.")
        type("Distance to the corner, in metres", "60")
        shown("A corner may be at most 50 m from where you stand. Go nearer and try again.")
        type("Distance to the corner, in metres", "20")
        shown("Without the compass, a corner may be at most 15 m away. Go nearer and try again.")
        type("Distance to the corner, in metres", "12.5")
        tap("South-west")
        shown("Direction: south-west, chosen by you.")
        tapTargets("typing a corner")
        fixes += fix(5)
        tap("Record this corner")
        shown("Corner 3 recorded: about 12.5 m to the south-west of where you stood. Your place was known within 5 m.")
        shown("All points are sent.")
        val rows = sentRows()
        assertEquals(3, rows.size)
        assertEquals(12.5, rows[2].getDouble("offset_m"), 0.0)
        assertEquals(225.0, rows[2].getDouble("offset_bearing"), 0.0)
        assertEquals("hand", rows[2].getString("offset_by"))
        assertTrue(!rows[0].has("offset_m"))
        // W34: 2 corners stood on, 3 needed: the typed one does not count.
        shown(BoundaryWalk.stoodTooFew(3))
        tap("All corners are done")
        absent("Save with your fingerprint")
        fixes += fix(10)
        tap("This is a corner")
        shown("Corner 4 recorded")
        absent(BoundaryWalk.stoodTooFew(3))
        tap("All corners are done")
        tap("Save with your fingerprint")
        shown(BoundaryWalk.CLOSED)
        val doc = JSONObject(String(java.util.Base64.getUrlDecoder().decode(signedDocs.single()), Charsets.UTF_8))
        val signedRows = doc.getJSONArray("points")
        assertEquals(5, signedRows.getJSONArray(0).length())
        assertEquals(8, signedRows.getJSONArray(2).length())
        assertEquals(225.0, signedRows.getJSONArray(2).getDouble(6), 0.0)
    }

    @Test
    fun cornersAreTappedATypedCornerIsSentWithItsDistanceAndDirectionAndSignedOnce() = cornersAndSave()

    @Test
    @Config(fontScale = 2.0f)
    fun cornersAtDoubleFontSize() = cornersAndSave()

    @Test
    fun aKeptCornerWalkGoesOnAsCorners() {
        cornerServer()
        keptWalk()
        stored = JSONObject(stored!!).put("corners", true).apply {
            getJSONArray("points").put(JSONArray().put(12.9719).put(77.5946).put(5.0).put("2026-12-10 09:00:03").put(10.0).put(90.0).put("compass"))
        }.toString()
        show()
        shown("Corners kept on this phone: 4.")
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "session_open", "yours" to "true", "session" to "FSBS-1", "count" to "3"))
        tap("Go on with the corners")
        shown("Corners: 4")
        shown("All points are sent.")
        val rows = sentRows()
        assertEquals(1, rows.size)
        assertEquals(10.0, rows[0].getDouble("offset_m"), 0.0)
    }

    @Test
    fun theAdminSwitchedTheCornersOffMeanwhile() {
        cornerServer()
        show()
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "corner_points_off"))
        tap("Tap the corners")
        shown(BoundaryWalk.CORNERS_OFF)
    }

    @Test
    fun onlyTheCornersTheServerNamesAreRecordedAgainInTheirPlaces() {
        cornerServer()
        show()
        tap("Tap the corners")
        fixes += listOf(fix(0), fix(5))
        tap("This is a corner")
        shown("Corner 1 recorded")
        tap("This is a corner")
        shown("Corner 2 recorded")
        shown("All points are sent.")
        // Corner 3 typed; the admin lowered the limit meanwhile: the server names it, the others stay.
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "offset_too_far", "count" to "2", "bad" to "[3]"))
        tap("This corner cannot be reached")
        type("Distance to the corner, in metres", "12")
        tap("North-east")
        fixes += fix(10)
        tap("Record this corner")
        shown("Corner 3 is now too far for the admin's limit. Record it again.")
        shown("Corners: 2")
        absent("Cancel this walk")
        // Recorded again in its place, stood on this time, and sent from walking number 3.
        fixes += fix(15)
        tap("This is a corner")
        shown("Corner 3 recorded, within 5 m.")
        shown("Corners: 3")
        shown("All points are sent.")
        absent("Corner 3 is now too far")
        val last = sent.last { it.method == BoundaryWalk.ADD_POINTS }
        assertEquals("3", last.args["seq"])
        val rows = JSONArray(last.args["points"])
        assertEquals(1, rows.length())
        assertTrue("the corner recorded again stood on, not typed", !rows.getJSONObject(0).has("offset_m"))
    }

    @Test
    fun aKeptWalkGoesOnInTheWayTheServerStartedIt() {
        cornerServer()
        keptWalk()
        serverCount = 3
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "session_open", "yours" to "true", "session" to "FSBS-1", "count" to "3", "way" to "corners"))
        show()
        tap("Go on with the walk")
        shown("Corners: 3")
        shown("This is a corner")
    }

    @Test
    fun aTypedCornerRefusedByAnEdgeWalkStopsWithItsOwnSentence() {
        cornerServer()
        show()
        tap("Tap the corners")
        fixes += fix(0)
        tap("This is a corner")
        shown("All points are sent.")
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "way_mismatch"))
        tap("This corner cannot be reached")
        type("Distance to the corner, in metres", "12")
        tap("North-east")
        fixes += fix(5)
        tap("Record this corner")
        shown(BoundaryWalk.WAY_MISMATCH)
        absent("Record it again.")
    }

    @Test
    fun theAdminsFewestCornersStoodOnIsShownBeforeFinishing() {
        cornerServer(minStood = 4)
        show()
        tap("Tap the corners")
        fixes += listOf(fix(0), fix(5), fix(10))
        repeat(3) { tap("This is a corner") }
        shown("Corners: 3")
        shown(BoundaryWalk.stoodTooFew(4))
        tap("All corners are done")
        absent("Save with your fingerprint")
    }

    @Test
    fun aCloseRefusedForTooFewCornersStoodOnGoesBackToTheCornersAndIsSignedAgain() {
        cornerServer()
        show()
        tap("Tap the corners")
        fixes += listOf(fix(0), fix(5), fix(10))
        repeat(3) { tap("This is a corner") }
        shown("All points are sent.")
        tap("All corners are done")
        // The admin raised the number meanwhile: the server's own number is said, and the walk goes on.
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "too_few_stood", "least" to "4"))
        tap("Save with your fingerprint")
        shown(BoundaryWalk.stoodTooFew(4))
        fixes += fix(15)
        tap("This is a corner")
        shown("Corner 4 recorded")
        shown("All points are sent.")
        tap("All corners are done")
        tap("Save with your fingerprint")
        shown(BoundaryWalk.CLOSED)
        assertEquals("signed again over the 4 corners", 2, signedDocs.size)
        assertEquals(4, JSONObject(String(java.util.Base64.getUrlDecoder().decode(signedDocs.last()), Charsets.UTF_8)).getJSONArray("points").length())
    }

    @Test
    fun theServersHigherNumberHoldsTheFinishUntilEnoughCornersAreStoodOn() {
        cornerServer()
        show()
        tap("Tap the corners")
        fixes += listOf(fix(0), fix(5), fix(10), fix(15))
        repeat(4) { tap("This is a corner") }
        shown("All points are sent.")
        tap("All corners are done")
        // The admin raised the number from 3 to 5 meanwhile: 4 stood on is not enough.
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "too_few_stood", "least" to "5"))
        tap("Save with your fingerprint")
        shown(BoundaryWalk.stoodTooFew(5))
        tap("All corners are done")
        absent("Save with your fingerprint")
        assertEquals("no second signature before a 5th corner", 1, signedDocs.size)
        fixes += fix(20)
        tap("This is a corner")
        shown("Corner 5 recorded")
        shown("All points are sent.")
        tap("All corners are done")
        tap("Save with your fingerprint")
        shown(BoundaryWalk.CLOSED)
        assertEquals(2, signedDocs.size)
    }

    @Test
    fun standingOnOneSpotAgainAndAgainCountsOnceAsOnTheServer() {
        // #430: tap at A, type, tap at A, type, tap at A is one corner stood on, not three.
        cornerServer()
        show()
        tap("Tap the corners")
        fixes += fix(0)
        tap("This is a corner")
        shown("Corner 1 recorded")
        for (n in listOf(2, 4)) {
            tap("This corner cannot be reached")
            type("Distance to the corner, in metres", "12")
            tap("East")
            fixes += fix(0)
            tap("Record this corner")
            shown("Corner $n recorded")
            fixes += fix(0)
            tap("This is a corner")
            shown("Corner ${n + 1} recorded")
        }
        shown("Corners: 5")
        shown(BoundaryWalk.stoodTooFew(3))
        tap("All corners are done")
        absent("Save with your fingerprint")
    }
}
