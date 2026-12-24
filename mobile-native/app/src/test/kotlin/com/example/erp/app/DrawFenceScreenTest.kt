package com.example.erp.app

import android.content.Context
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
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
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.Drawing
import com.example.erp.core.DrawnFence
import com.example.erp.core.FenceShape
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
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
 * "Draw the fence on the map" (b144) against a pretend server and a stand-in map (buttons that tap the map at fixed
 * places): no map or no server support offers the walk, corners drawn and closed, a crossing refused, one signature and
 * one proposal marked drawn, a lost answer sent again by itself with the same drawing, a kept proposal sent on opening,
 * tap targets and every look.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class DrawFenceScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val LIMITS = """{"min_area_m2": 100.0, "max_area_m2": 50000000.0, "max_points": 500}"""
        const val LAT = 12.97
        const val LON = 77.59
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signedDocs = CopyOnWriteArrayList<String>()

    @Volatile
    private var drawnZones: String? = LIMITS

    @Volatile
    private var stored: String? = null

    /** The safe locked: the sealed copy is there ([stored]) but cannot be opened. */
    @Volatile
    private var locked = false

    /** The sealed copy cannot be opened although the app is open (a damaged seal). */
    @Volatile
    private var sealBroken = false

    /** Runs at every read of the kept fences (to lock the app between two reads). */
    @Volatile
    private var onRead: (() -> Unit)? = null

    /** Runs just before every write of the kept fences, after their read. */
    @Volatile
    private var onSave: (() -> Unit)? = null

    /** Runs inside a sending call (to try a second sender at the same time). */
    @Volatile
    private var during: (() -> Unit)? = null
    private var walked = 0

    /** #225: the questions that also ask for the approval; with [hold] one stays open until [open] is called. */
    private val questions = CopyOnWriteArrayList<String>()
    private var hold = false
    private var open: () -> Unit = {}

    /** One more: the page starts anew, as after the app was stopped. */
    private var starts by mutableIntStateOf(0)

    /** Which sign-in this is (null: nobody's), and the lock a sign-out's wipe takes. */
    @Volatile
    private var signIn: Int? = 1
    private val wipeLock = Any()

    private val reader = Transport { method, _, _ ->
        if (method == ServerAttendance.BOOTSTRAP) Reply.Answer(200, fields = mapOf("user" to "admin@example.com", "drawn_zones" to drawnZones)) else Reply.Answer(404)
    }

    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        during?.invoke()
        answers.poll() ?: Reply.Answer(200, fields = mapOf("ok" to "true", "zone" to "FSZ-9", "label" to (args["label"] ?: ""), "status" to "Proposed", "area_m2" to "12000.0"))
    }

    private val siteMap = DrawnFence.SiteMap(
        "m.site_map_file", mapOf("site" to "SITE-A"), "v1", LAT - 0.01, LON - 0.01, LAT + 0.01, LON + 0.01, 10, "0".repeat(64),
        DrawnFence.credit(null, "2026-11-12 10:00:00"), java.time.LocalDate.of(2026, 11, 12),
    )

    /** The site maps: [gotMaps] answered in turn (the last one again), opens, closes and removals counted. */
    private val gotMaps = ConcurrentLinkedQueue<SiteMapGot>()
    private val mapCalls = CopyOnWriteArrayList<String>()
    private val maps = object : SiteMapSource {
        override fun open(site: String): SiteMapGot = (if (gotMaps.size > 1) gotMaps.poll() else gotMaps.peek()).also { mapCalls += "open $site" } ?: SiteMapGot.Ready(java.io.File("site.pmtiles"), siteMap, false)
        override fun close() { mapCalls += "close" }
        override fun remove(site: String) { mapCalls += "remove $site" }
    }

    private val server = ServerWalk(
        reader, writer, Tracer(), user = { "admin@example.com" }, grants = { emptyList() }, load = { null }, save = { true },
        sign = { _, _, _ -> error("the walk's question is never asked here") },
        signDrawn = { _, signed, done -> signedDocs += signed; done(KeyOutcome.Done(byteArrayOf(1, 2, 3))) },
        loadDrawn = { onRead?.invoke(); if (locked || sealBroken) null else stored }, saveDrawn = { text ->
            onSave?.invoke()
            // As the real safe: removing needs no key (works while locked); writing does.
            if (text == null) true.also { stored = null } else if (locked) false else true.also { stored = text }
        },
        drawnStored = { stored != null }, sessionOpen = { !locked }, siteMaps = maps,
        // As Account.transportFor: once that sign-in is over, every call answers 401 and nothing goes.
        signApproval = { _, drawn, what, signed, done ->
            assertTrue("the drawing's own first line", drawn)
            questions += what
            signedDocs += signed
            open = { done(KeyOutcome.Done(byteArrayOf(1, 2, 3))) }
            if (!hold) open()
        },
        clockOffsetS = { 7 },
        drawnWriter = { signIn?.let { made -> Transport { m, a, i -> if (signIn == made) writer.call(m, a, i) else Reply.Answer(401) } } },
        drawnLock = wipeLock,
    )

    private val place = PlaceReader { done -> done(PlaceRead.Fix(LAT, LON, 5.0, LocalDateTime.of(2026, 12, 19, 10, 0), false)) }

    /** The stand-in map: one button per place to tap, one that moves corner 1, one that taps corner 2 (taken away). */
    private class StandIn(private val taps: List<Pair<Double, Double>>) : FenceMap {
        override fun ready(context: Context) = true

        @Composable
        override fun Show(
            modifier: Modifier, site: SiteMapGot.Ready, start: FenceShape.Corner?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?,
            onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit,
        ) {
            Column(modifier.verticalScroll(rememberScrollState())) {
                Text("Map around ${start?.latitude}")
                taps.forEachIndexed { i, (lat, lon) -> MainButton("Map place ${i + 1}", { onTap(lat, lon) }) }
                MainButton("Drag corner 1", { onMove(0, LAT - 0.0002, LON) })
                MainButton("Tap corner 2", { onPick(1) })
                Text("Band ${margin.size}${if (wrong) ", wrong" else ""}")
            }
        }
    }

    private val square = listOf(LAT to LON, LAT to LON + 0.001, LAT + 0.001 to LON + 0.001, LAT + 0.001 to LON)
    private val bowtie = listOf(LAT to LON, LAT + 0.001 to LON + 0.001, LAT to LON + 0.001, LAT + 0.001 to LON)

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

    private fun show(map: FenceMap?, palette: Palette = Palettes.LIGHT, mayDecide: Boolean = false, approveSigned: Boolean = false) = compose.setContent {
        ErpTheme(palette) { key(starts) { DrawFencePage(server, "SITE-A", "Site A", place, mayDecide = mayDecide, approveSigned = approveSigned, map = map, onWalk = { walked++ }, onBack = {}) } }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        // By its click action, not a touch: the map's solid panels (spec M2) take touches under them, as on a phone.
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performSemanticsAction(SemanticsActions.OnClick)
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }

    private fun tapTargets(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
    }

    private fun drawAndClose(places: List<Pair<Double, Double>> = square, mayDecide: Boolean = false, approveSigned: Boolean = false) {
        show(StandIn(places), mayDecide = mayDecide, approveSigned = approveSigned)
        shown(DRAW_HOW)
        shown("Map around $LAT")
        for (i in places.indices) tap("Map place ${i + 1}")
        shown("Corners: ${places.size}")
        tap("Close the shape")
    }

    private fun proposals() = sent.filter { it.method == DrawnFence.PROPOSE }

    @Test
    fun noMapInThisBuildOffersTheWalk() {
        show(null)
        shown(DrawnFence.NOT_SET_UP)
        tapTargets("no map")
        tap("Walk the edge instead")
        assertEquals(1, walked)
        assertTrue("nothing asked of the server", sent.isEmpty())
    }

    @Test
    fun aServerWithoutDrawnFencesOffersTheWalk() {
        drawnZones = null
        show(StandIn(square))
        shown(DrawnFence.NOT_ON_SERVER)
        tap("Walk the edge instead")
        assertEquals(1, walked)
        assertEquals(0, compose.onAllNodesWithText("Map place 1").fetchSemanticsNodes().size)
    }

    private fun drawSignAndSend() {
        drawAndClose()
        shown("Area: About 1.2 hectares")
        shown("The shape is closed.")
        tapTargets("closed")
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("North yard")
        tap("Save with your fingerprint")
        shown("Saved. The zone waits for approval.")
        shown(DrawnFence.CONFIRM_ON_SITE)
        val one = proposals().single()
        assertEquals("SITE-A", one.args["site"])
        assertEquals("North yard", one.args["label"])
        assertEquals("AQID", one.args["signature"])
        assertEquals(signedDocs.single(), one.args["signed"])
        assertEquals(4, JSONArray(one.args["points"]).length())
        val doc = JSONObject(String(java.util.Base64.getUrlDecoder().decode(signedDocs.single()), Charsets.UTF_8))
        assertEquals("drawn", doc.getString("source"))
        assertEquals("admin@example.com", doc.getString("user"))
        assertEquals(one.args["request_id"], doc.getString("request_id"))
        assertEquals("the tracking ID is the request ID (the server's X-Request-ID check)", one.args["request_id"], one.id)
        assertEquals(LAT, doc.getJSONArray("points").getJSONArray(0).getDouble(1), 0.0)
        assertNull("nothing kept once answered", stored)
    }

    @Test
    fun aFenceIsDrawnClosedSignedOnceAndProposedAsDrawn() = drawSignAndSend()

    @Test
    @Config(fontScale = 2.0f)
    fun aFenceAtDoubleFontSize() = drawSignAndSend()

    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun aFenceOnATablet() = drawSignAndSend()

    @Test
    fun crossingSidesAreRefusedBeforeAnythingIsSigned() {
        drawAndClose(bowtie)
        shown(FenceShape.CROSSES)
        shown("Band 4, wrong")
        assertEquals(0, compose.onAllNodesWithText("The shape is closed.").fetchSemanticsNodes().size)
        tap("Undo")
        shown("Corners: 3")
        assertTrue(signedDocs.isEmpty() && proposals().isEmpty())
    }

    @Test
    fun aMovedCornerIsTheOneSent() {
        show(StandIn(square))
        for (i in square.indices) tap("Map place ${i + 1}")
        tap("Drag corner 1")
        tap("Close the shape")
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("Yard")
        tap("Save with your fingerprint")
        shown("Saved.")
        assertEquals(LAT - 0.0002, JSONArray(proposals().single().args["points"]).getJSONObject(0).getDouble("latitude"), 1e-9)
    }

    @Test
    fun aLostAnswerIsSentAgainByItselfWithTheSameDrawing() {
        answers += Reply.NoConnection("timeout", sent = true)
        drawAndClose()
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("Yard")
        tap("Save with your fingerprint")
        shown("No answer yet. The fence is kept on this phone and is sent by itself.")
        assertTrue("kept sealed while waiting", stored != null)
        passNow()
        shown("Saved. The zone waits for approval.")
        assertEquals(2, proposals().size)
        assertEquals("the same proposal again", proposals()[0].args, proposals()[1].args)
        assertEquals("one fingerprint", 1, signedDocs.size)
    }

    private fun type(label: String, text: String) = reach(compose.onNode(hasSetTextAction() and hasText(label, substring = true))).performTextInput(text)
    private fun signedDoc() = JSONObject(String(java.util.Base64.getUrlDecoder().decode(signedDocs.single()), Charsets.UTF_8))

    // #225: one fingerprint for the fence and its approval; the question names all of it, the reason whole and last.
    @Test
    fun aTypedReasonAsksOnceAndSignsTheApprovalToo() {
        answers += Reply.NoConnection("timeout", sent = true)
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "status" to "Approved", "may_decide" to "true"))
        drawAndClose(mayDecide = true, approveSigned = true)
        type("Name of the zone", " North  yard ")
        type("Why?", " Agreed with \"the owner\" ")
        val before = System.currentTimeMillis()
        tap("Save with your fingerprint")
        shown("No answer yet. The fence is kept on this phone and is sent by itself.")
        passNow()
        shown("Saved. The zone is in use now.")
        val asked = questions.single().lines()
        assertEquals(listOf("Zone \"North yard\" at Site A", "Area: About 1.2 hectares", "You approve it now."), asked.take(3))
        assertEquals("Why: Agreed with \"the owner\"", asked.last())
        val doc = signedDoc()
        assertEquals("North yard", doc.getString("label"))
        assertEquals("Agreed with \"the owner\"", doc.getString("reason"))
        assertEquals(7, doc.getInt("clock_offset_s"))
        assertTrue(java.time.OffsetDateTime.parse(doc.getString("signed_at")).toInstant().toEpochMilli() in before - 1_000..System.currentTimeMillis())
        assertEquals("sent again unchanged", proposals()[0].args, proposals()[1].args)
        assertEquals("North yard", proposals()[0].args["label"])
        assertEquals("Agreed with \"the owner\"", proposals()[0].args["reason"])
    }

    // F4 of the review: a field changed while the question is open changes nothing that is signed, asked or sent.
    @Test
    fun aFieldChangedWhileTheQuestionIsOpenChangesNothing() {
        drawAndClose(mayDecide = true, approveSigned = true)
        type("Name of the zone", "Yard")
        type("Why?", "Agreed on site")
        hold = true
        tap("Save with your fingerprint")
        type("Name of the zone", "Other ")
        type("Why?", "Something else ")
        compose.runOnUiThread { open() }
        shown("Saved.")
        val one = proposals().single()
        val doc = signedDoc()
        assertEquals(listOf("Yard", "Agreed on site"), listOf(one.args["label"], one.args["reason"]))
        assertEquals(listOf("Yard", "Agreed on site"), listOf(doc.getString("label"), doc.getString("reason")))
        assertTrue("\"Yard\"" in questions.single() && questions.single().endsWith("Why: Agreed on site"))
    }

    // The review of 38cceb64a: the kept copy and the page after a new start show what was signed, not the changed fields.
    @Test
    fun afterANewStartThePageShowsWhatWasSigned() {
        answers += Reply.NoConnection("timeout", sent = true)
        drawAndClose(mayDecide = true, approveSigned = true)
        type("Name of the zone", "Yard")
        type("Why?", "Agreed on site")
        hold = true
        tap("Save with your fingerprint")
        type("Name of the zone", "Other ")
        type("Why?", "Something else ")
        tap("Drag corner 1")
        compose.runOnUiThread { open() }
        shown("No answer yet. The fence is kept on this phone and is sent by itself.")
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "zone_label_taken"))
        server.sendDrawn()
        compose.runOnUiThread { starts++ }
        shown("This site already has a zone with this name.")
        val fields = compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().map { it.config[SemanticsProperties.EditableText].text }
        assertEquals(listOf("Yard", "Agreed on site"), fields)
        tap("Save with your fingerprint")
        compose.runOnUiThread { open() }
        shown("Saved.")
        assertEquals("the signed corners", proposals()[0].args["points"], proposals().last().args["points"])
    }

    /** #225: without a reason, for a person who may not approve, and on an older server: today's signature and question. */
    private fun plain(mayDecide: Boolean, approveSigned: Boolean, reason: String?) {
        drawAndClose(mayDecide = mayDecide, approveSigned = approveSigned)
        type("Name of the zone", "Yard")
        reason?.let { type("Why?", it) }
        tap("Save with your fingerprint")
        shown("Saved.")
        assertTrue(questions.isEmpty())
        assertFalse("reason" in signedDoc().keys().asSequence().toSet())
        assertEquals(reason, proposals().single().args["reason"])
    }

    @Test
    fun withoutAReasonOnlyTheFenceIsSigned() = plain(mayDecide = true, approveSigned = true, reason = null)

    @Test
    fun onAnOlderServerOnlyTheFenceIsSigned() = plain(mayDecide = true, approveSigned = false, reason = "Agreed on site")

    @Test
    fun aPersonWhoMayNotApproveSignsOnlyTheFence() = plain(mayDecide = false, approveSigned = true, reason = null)

    @Test
    fun aFenceOnlySavedSaysWhereToApproveIt() {
        answers += Reply.Answer(200, fields = mapOf("ok" to "true", "status" to "Proposed", "may_decide" to "true"))
        drawAndClose(mayDecide = true, approveSigned = true)
        type("Name of the zone", "Yard")
        tap("Save with your fingerprint")
        shown(Zones.APPROVE_IT)
        shown(DrawnFence.CONFIRM_ON_SITE)
    }

    // The two 401 of the key-phone rule are said by their code; any other 401 stays signed out and keeps the fence.
    @Test
    fun aSuspendedKeyOrADayAwayIsNeverSaidAsSignedOut() {
        answers += Reply.Answer(401, "x", mapOf("ok" to "false", "code" to "key_suspended"))
        answers += Reply.Answer(401, "x", mapOf("ok" to "false", "code" to "send_only"))
        drawAndClose(mayDecide = true, approveSigned = true)
        type("Name of the zone", "Yard")
        type("Why?", "Agreed on site")
        tap("Save with your fingerprint")
        shown(Presence.refusal("key_suspended")!!)
        assertEquals(0, compose.onAllNodesWithText(Why.SIGNED_OUT.sentence).fetchSemanticsNodes().size)
        assertNull("spent, never sent again", stored)
        tap("Save with your fingerprint")
        shown(Why.SIGNED_OUT.sentence)
        assertTrue("kept for the next sign-in", stored != null)
        answers += Reply.Answer(401, "x", mapOf("ok" to "false", "code" to "away_today"))
        server.sendDrawn()
        assertEquals(Presence.refusal("away_today")!!, JSONObject(stored!!).let { it.getJSONObject(it.keys().next()) }.getString("refused"))
    }

    @Test
    fun aRefusalIsSaidAndTheFenceCanBeSignedAgain() {
        answers += Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "zone_label_taken"))
        drawAndClose()
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("Yard")
        tap("Save with your fingerprint")
        shown("This site already has a zone with this name.")
        assertNull(stored)
        shown("Save with your fingerprint")
    }

    @Test
    fun aProposalKeptFromBeforeIsSentOnOpening() {
        val args = DrawnFence.proposeArgs("SITE-A", "Yard", "draw-request-0001", square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoxfQ", "AQID", "")
        stored = JSONObject().put("draw-request-0001", kept("SITE-A", "Yard", args)).toString()
        show(StandIn(square))
        shown("Saved. The zone waits for approval.")
        assertEquals(args, proposals().single().args)
        assertTrue("no new signature", signedDocs.isEmpty())
    }

    private fun kept(site: String, name: String, args: Map<String, String?>) = JSONObject().put("site", site).put("name", name)
        .put("reason", "").put("args", JSONObject(args)).put("corners", JSONArray(square.map { JSONArray().put(it.first).put(it.second) }))

    // M1 of the Opus review: a second signed fence never writes over the first; the recovery pass sends each once.
    @Test
    fun twoWaitingFencesAreBothKeptAndBothSentByTheRecoveryPass() {
        val one = DrawnFence.proposeArgs("SITE-A", "Yard", "draw-request-0001", square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoxfQ", "AQID", "")
        val two = DrawnFence.proposeArgs("SITE-B", "Gate", "draw-request-0002", square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoyfQ", "AQID", "")
        assertTrue(server.keepDrawn("draw-request-0001", kept("SITE-A", "Yard", one)))
        assertTrue(server.keepDrawn("draw-request-0002", kept("SITE-B", "Gate", two)))
        assertEquals(setOf("draw-request-0001", "draw-request-0002"), (server.drawnKept() as DrawnStore.Kept).all.keys)
        assertEquals(2, DrawnWaiting.count)
        answers += Reply.NoConnection("timeout", sent = true)
        assertTrue("no answer: both still wait", server.sendDrawn())
        assertEquals(2, DrawnWaiting.count)
        assertFalse("answered: nothing waits", server.sendDrawn())
        assertNull(stored)
        assertEquals("the first twice (no answer, then again), the second once", listOf("draw-request-0001", "draw-request-0001", "draw-request-0002"), proposals().map { it.args["request_id"].orEmpty() }.sorted())
        assertTrue("each sent under its own request ID", proposals().all { it.id == it.args["request_id"] })
    }

    // The Opus review of fd78b039 (2): the page and the recovery pass never send a fence at the same time.
    @Test
    fun onlyOneSenderAtATime() {
        val one = DrawnFence.proposeArgs("SITE-A", "Yard", "draw-request-0001", square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoxfQ", "AQID", "")
        assertTrue(server.keepDrawn("draw-request-0001", kept("SITE-A", "Yard", one)))
        var second: Reply? = Reply.NoConnection("not tried")
        during = { during = null; second = server.proposeDrawn(one) }
        assertFalse(server.sendDrawn())
        assertNull("the page waits while the recovery pass sends", second)
        assertEquals(1, proposals().size)
        assertTrue("free again afterwards", server.proposeDrawn(one) is Reply.Answer)
    }

    // The Opus review of fd78b039 (3): a locked safe is never read as "nothing kept": nothing is dropped or written over.
    @Test
    fun aLockedCopyIsNeitherDroppedNorWrittenOver() {
        val one = DrawnFence.proposeArgs("SITE-A", "Yard", "draw-request-0001", square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoxfQ", "AQID", "")
        assertTrue(server.keepDrawn("draw-request-0001", kept("SITE-A", "Yard", one)))
        val before = stored
        locked = true
        assertEquals(DrawnStore.Locked, server.drawnKept())
        server.dropDrawn("draw-request-0001")
        server.dropDrawn(null)
        assertFalse(server.keepDrawn("draw-request-0002", kept("SITE-B", "Gate", one)))
        server.sendDrawn()
        assertTrue("nothing sent while locked", proposals().isEmpty())
        show(StandIn(square))
        compose.waitForIdle()
        assertEquals(0, compose.onAllNodesWithText(DrawnFence.SAVED_NOT_KNOWN).fetchSemanticsNodes().size)
        assertEquals("the kept copy is as it was", before, stored)
    }

    // The Opus review of 6e5997a0 (2): the app locking between two reads never erases the kept fences.
    @Test
    fun theAppLockingBetweenReadsNeverErasesTheKeptFences() {
        val one = DrawnFence.proposeArgs("SITE-A", "Yard", "draw-request-0001", square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoxfQ", "AQID", "")
        assertTrue(server.keepDrawn("draw-request-0001", kept("SITE-A", "Yard", one)))
        assertTrue(server.keepDrawn("draw-request-0002", kept("SITE-B", "Gate", one)))
        var reads = 0
        onRead = { if (++reads > 1) locked = true } // the first read sees the copy; the app is locked from the next one
        server.dropDrawn("draw-request-0001")
        val left = JSONObject(stored!!).keys().asSequence().toSet()
        assertEquals(setOf("draw-request-0002"), left)
        server.dropDrawn("draw-request-0002")
        server.dropDrawn(null)
        assertFalse(server.keepDrawn("draw-request-0003", kept("SITE-C", "Pit", one)))
        assertEquals("nothing changed while locked", left, JSONObject(stored!!).keys().asSequence().toSet())
    }

    private fun twoKept() {
        for ((id, site) in listOf("draw-request-0001" to "SITE-A", "draw-request-0002" to "SITE-B")) {
            assertTrue(server.keepDrawn(id, kept(site, "Yard", DrawnFence.proposeArgs(site, "Yard", id, square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoxfQ", "AQID", ""))))
        }
    }

    // The Opus review of 00ba1dffb (1): a refusal that arrives after the sign-out's wipe puts nothing back into the safe
    // (the next person's by then), and the earlier person's next fence is not sent.
    @Test
    fun aRefusalAfterTheWipeWritesNothingAndSendsNoMore() {
        twoKept()
        during = { stored = null }
        repeat(2) { answers += Reply.Answer(409, fields = mapOf("code" to "duplicate_label")) }
        assertFalse(server.sendDrawn())
        assertNull("nothing of the earlier person comes back", stored)
        assertEquals("the second fence is not sent", 1, proposals().size)
    }

    // The same (1): the sign-in ended and another began while the first fence went; the fences stay for their own person.
    @Test
    fun aPassNeverGoesOnUnderAnotherSignIn() {
        twoKept()
        during = { signIn = 2 }
        assertTrue("the second still waits", server.sendDrawn())
        assertEquals("only the first was sent", 1, proposals().size)
        assertEquals(setOf("draw-request-0002"), JSONObject(stored!!).keys().asSequence().toSet())
        signIn = null
        assertTrue(server.sendDrawn())
        assertEquals("nobody signed in: nothing sent", 1, proposals().size)
    }

    // The same (1): no wipe fits between the read of the kept fences and the write of the changed ones.
    @Test
    fun aWipeNeverFitsBetweenTheReadAndTheWrite() {
        for (change in listOf<() -> Unit>({ server.keepDrawn("draw-request-0003", JSONObject()) }, { server.dropDrawn("draw-request-0001") })) {
            twoKept()
            var wipe: Thread? = null
            onSave = {
                onSave = null
                wipe = Thread { synchronized(wipeLock) { stored = null } }.apply { start(); join(500) }
            }
            change()
            wipe!!.join(10_000)
            assertNull("the wipe came after the write, so nothing is left", stored)
        }
    }

    // The Opus review of 6e5997a0 (4): a sealed copy that cannot be opened while the app is open is damaged, and said.
    @Test
    fun aBrokenSealWhileTheAppIsOpenIsSaid() {
        stored = JSONObject().put("draw-request-0001", JSONObject().put("site", "SITE-A")).toString()
        sealBroken = true
        assertEquals(DrawnStore.Damaged, server.drawnKept())
        show(StandIn(square))
        shown(DrawnFence.SAVED_NOT_KNOWN)
        assertNull(stored)
    }

    // The Opus review of 6e5997a0 (5): the page's fence waits while the recovery pass sends another, then goes by itself.
    @Test
    fun thePageWaitsWhileTheRecoveryPassSendsAndThenSendsByItself() {
        val other = DrawnFence.proposeArgs("SITE-B", "Gate", "draw-request-0009", square.map { FenceShape.Corner(it.first, it.second) }, "eyJ4IjoyfQ", "AQID", "")
        assertTrue(server.keepDrawn("draw-request-0009", kept("SITE-B", "Gate", other)))
        val inside = java.util.concurrent.CountDownLatch(1)
        val go = java.util.concurrent.CountDownLatch(1)
        during = { during = null; inside.countDown(); go.await(10, java.util.concurrent.TimeUnit.SECONDS) }
        val pass = Thread { server.sendDrawn() }.apply { start() }
        assertTrue(inside.await(10, java.util.concurrent.TimeUnit.SECONDS))
        drawAndClose()
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("Yard")
        tap("Save with your fingerprint")
        shown("No answer yet. The fence is kept on this phone and is sent by itself.")
        assertEquals("only the recovery pass has sent", listOf("draw-request-0009"), proposals().map { it.args["request_id"] })
        go.countDown()
        pass.join(10_000)
        passNow()
        shown("Saved. The zone waits for approval.")
        assertEquals(listOf("SITE-B", "SITE-A"), proposals().map { it.args["site"] })
    }

    // The Opus review of fd78b039 (small): an entry that cannot be read is never sent and never crashes the app.
    @Test
    fun anUnreadableEntryIsMarkedNotSent() {
        stored = JSONObject().put("draw-request-0001", JSONObject().put("site", "SITE-A").put("args", "not an object")).toString()
        assertFalse(server.sendDrawn())
        assertTrue(proposals().isEmpty())
        assertEquals(DrawnFence.SAVED_NOT_KNOWN, JSONObject(stored!!).getJSONObject("draw-request-0001").getString("refused"))
    }

    @Test
    fun aDamagedKeptFenceIsSaidNotSilentlyDropped() {
        stored = "{not json"
        show(StandIn(square))
        shown(DrawnFence.SAVED_NOT_KNOWN)
        assertNull(stored)
    }

    @Test
    fun theCreditAndThePhotoDateAreOnTheMap() {
        show(StandIn(square))
        shown("Contains modified Copernicus Sentinel data 2026")
        shown("Photo from")
        tap("Map data")
        shown(MAP_SOURCES)
        shown(DrawnFence.ROUGH)
        tap("Map place 1")
        shown("Band 1")
        assertEquals(listOf("open SITE-A"), mapCalls)
    }

    @Test
    fun aSiteWithoutAMapOffersTheWalk() {
        gotMaps += SiteMapGot.NotReady
        show(StandIn(square))
        shown(DrawnFence.MAP_NOT_READY)
        assertEquals(0, compose.onAllNodesWithText("Map place 1").fetchSemanticsNodes().size)
        tap("Walk the edge instead")
        assertEquals(1, walked)
    }

    @Test
    fun aMapWithoutAnAnswerIsAskedForAgainByItself() {
        gotMaps += SiteMapGot.NoAnswer
        gotMaps += SiteMapGot.Ready(java.io.File("site.pmtiles"), siteMap, true)
        show(StandIn(square))
        shown("No answer yet. The app asks again by itself.")
        passNow()
        shown("No signal: the map saved on this phone.")
        assertEquals(2, mapCalls.count { it.startsWith("open") })
    }

    @Test
    fun aTappedCornerGoesAndClearEmptiesTheDrawing() {
        show(StandIn(square))
        for (i in 0 until 3) tap("Map place ${i + 1}")
        tap("Tap corner 2")
        shown("Corners: 3")
        tap("Delete corner 2")
        shown("Corners: 2")
        tap("Clear")
        shown("Corners: 0")
        tap("Undo")
        shown("Corners: 2")
    }

    @Test
    fun theSavedMapCanBeRemoved() {
        show(StandIn(square))
        tap("Remove the saved map from this phone")
        compose.waitUntil(WAIT_MS) { "remove SITE-A" in mapCalls }
    }

    private fun look(palette: Palette) {
        show(StandIn(square), palette)
        shown(DRAW_HOW)
        tapTargets("look")
    }

    @Test
    fun inTheDarkLook() = look(Palettes.DARK)

    @Test
    fun inTheOutdoorLook() = look(Palettes.OUTDOOR)
}
