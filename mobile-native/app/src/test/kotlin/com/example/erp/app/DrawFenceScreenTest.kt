package com.example.erp.app

import android.content.Context
import androidx.activity.OnBackPressedDispatcher
import androidx.activity.compose.LocalActivityResultRegistryOwner
import androidx.activity.compose.LocalOnBackPressedDispatcherOwner
import androidx.activity.result.ActivityResultRegistry
import androidx.activity.result.ActivityResultRegistryOwner
import androidx.activity.result.contract.ActivityResultContract
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.WindowInfo
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.click
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.core.app.ActivityOptionsCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.erp.core.Drawing
import com.example.erp.core.DrawnFence
import com.example.erp.core.FenceShape
import com.example.erp.core.NoPlace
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
        val MIDDLE = LAT + 0.0005 to LON - 0.0005
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signedDocs = CopyOnWriteArrayList<String>()

    @Volatile
    private var drawnZones: String? = LIMITS

    /** The start answer's sites where the person checks in, with their saved points. */
    @Volatile
    private var checkInSites: String? = null

    @Volatile
    private var stored: String? = null

    /** The safe locked: the sealed copy is there ([stored]) but cannot be opened. */
    @Volatile
    private var locked = false

    /** A sign-out was confirmed: no write is taken ([Account.whileIn]) and every call answers 401 on the phone. */
    @Volatile
    private var signingOut = false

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

    /** The fingerprint question stays open until [finger] is called. */
    private var fingerWaits = false
    private var finger: (() -> Unit)? = null

    /** Which sign-in this is (null: nobody's), and the lock a sign-out's wipe takes. */
    @Volatile
    private var signIn: Int? = 1
    private val wipeLock = Any()

    private val reader = Transport { method, _, _ ->
        if (method == ServerAttendance.BOOTSTRAP) Reply.Answer(200, fields = mapOf("user" to "admin@example.com", "drawn_zones" to drawnZones, "check_in_sites" to checkInSites)) else Reply.Answer(404)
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
        signDrawn = { _, signed, done ->
            signedDocs += signed
            val answer = { done(KeyOutcome.Done(byteArrayOf(1, 2, 3))) }
            if (fingerWaits) finger = answer else answer()
        },
        loadDrawn = { onRead?.invoke(); if (locked || sealBroken) null else stored }, saveDrawn = { text ->
            onSave?.invoke()
            // As the real safe: removing needs no key (works while locked); writing does.
            if (text == null) true.also { stored = null } else if (locked || signingOut) false else true.also { stored = text }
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
        drawnWriter = { signIn?.let { made -> Transport { m, a, i -> if (signIn == made && !signingOut) writer.call(m, a, i) else Reply.Answer(401) } } },
        drawnLock = wipeLock,
    )

    private fun fix(latitude: Double = LAT, accuracy: Double = 5.0, mock: Boolean = false) = PlaceRead.Fix(latitude, LON, accuracy, LocalDateTime.of(2026, 12, 19, 10, 0), mock)

    /** What the phone answers now, and how often it was asked. */
    @Volatile
    private var phoneSays: PlaceRead = fix()

    @Volatile
    private var placeReads = 0
    private val place = PlaceReader { done -> placeReads++; done(phoneSays) }

    /** The app in front, or in the background. */
    private val app = object : LifecycleOwner {
        override val lifecycle = LifecycleRegistry(this)
    }

    private var backs: OnBackPressedDispatcher? = null

    /** Whether the page is open; its own ways out close it. */
    private var pageOpen by mutableStateOf(true)

    /**
     * The stand-in map: one button per place to tap, one that moves corner 1, one that taps corner 2. Its middle is [MIDDLE],
     * behind the real map's own rule for a tilted view ([tilt], degrees). [draws]: it gets drawn, as a map whose file is good.
     */
    private class StandIn(private val taps: List<Pair<Double, Double>>, var tilt: Double = 0.0, draws: Boolean = true) : FenceMap {
        var draws by mutableStateOf(draws)

        override fun ready(context: Context) = true

        @Composable
        override fun Show(
            modifier: Modifier, site: SiteMapGot.Ready, photo: Boolean, here: PlaceRead.Fix?, saved: DrawnFence.SavedPoint?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?,
            middle: MapMiddle, onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit, onWhere: () -> Unit,
        ) {
            if (draws) SideEffect { middle.drawn = true }
            DisposableEffect(Unit) { onDispose { middle.gone() } }
            middle.at = { use -> MapLibreFenceMap.onFlat(tilt, { tilt = 0.0 }) { use(MIDDLE.first, MIDDLE.second) } }
            Column(modifier.verticalScroll(rememberScrollState())) {
                Text("The phone at ${here?.latitude}")
                Text("The pin at ${saved?.at?.latitude}, ${saved?.radiusM}")
                MainButton("Where am I", onWhere)
                Text(if (photo) "The photo is shown" else "The blocks are shown")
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
        ErpTheme(palette) {
            backs = LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher
            LaunchedEffect(Unit) { app.lifecycle.currentState = Lifecycle.State.RESUMED }
            if (pageOpen) key(starts) { CompositionLocalProvider(LocalLifecycleOwner provides app) {
                DrawFencePage(server, "SITE-A", "Site A", place, mayDecide = mayDecide, approveSigned = approveSigned, map = map, onWalk = { walked++; pageOpen = false }, onBack = { pageOpen = false })
            } } else Text("The page is closed")
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        // By its click action, not a touch: the map's solid panels (spec M2) take touches under them, as on a phone.
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performSemanticsAction(SemanticsActions.OnClick)
        compose.waitForIdle()
    }
    private fun press(words: String) = compose.onNodeWithContentDescription(words).performSemanticsAction(SemanticsActions.OnClick).also { compose.waitForIdle() }
    /** A button with exactly this word. */
    private fun word(word: String) = compose.onNodeWithText(word).performSemanticsAction(SemanticsActions.OnClick).also { compose.waitForIdle() }
    private fun fromMenu(action: String) {
        press("Menu")
        tap(action)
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
        shown("The phone at $LAT")
        for (i in places.indices) tap("Map place ${i + 1}")
        shown("Corners: ${places.size}")
        tap("Done")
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
        show(StandIn(bowtie))
        for (i in bowtie.indices) tap("Map place ${i + 1}")
        shown(FenceShape.CROSSES)
        shown("Band 4, wrong")
        assertEquals(0, compose.onAllNodesWithText("The shape is closed.").fetchSemanticsNodes().size)
        compose.onNodeWithText("Done").assertIsNotEnabled()
        tap("Undo")
        gone(FenceShape.CROSSES)
        shown("Corners: 3")
        assertTrue(signedDocs.isEmpty() && proposals().isEmpty())
    }

    @Test
    fun aMovedCornerIsTheOneSent() {
        show(StandIn(square))
        for (i in square.indices) tap("Map place ${i + 1}")
        tap("Drag corner 1")
        tap("Done")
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

    /** After "Sign out" a new fence is neither kept nor sent; one already on its way is never called unsent. */
    @Test
    fun onceASignOutIsConfirmedNoFenceIsTaken() {
        drawAndClose()
        type("Name of the zone", "Yard")
        signingOut = true
        tap("Save with your fingerprint")
        shown(Why.SIGNED_OUT.sentence)
        gone("Nothing was sent")
        assertNull("not kept", stored)
        assertTrue("no call began", proposals().isEmpty())
    }

    @Test
    fun aFenceSentBeforeASignOutIsConfirmedIsNotCalledUnsent() {
        answers += Reply.NoConnection("timeout", sent = true)
        drawAndClose()
        type("Name of the zone", "Yard")
        tap("Save with your fingerprint")
        shown("No answer yet. The fence is kept on this phone and is sent by itself.")
        val before = stored
        signingOut = true
        passNow()
        shown(Why.SIGNED_OUT.sentence)
        gone("Nothing was sent")
        assertEquals("as it was, for the wipe", before, stored)
        assertEquals("not sent again", 1, proposals().size)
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
        tap("Map data")
        shown("Photo from") // on this small screen only behind the tap
        shown(MAP_SOURCES)
        shown(DrawnFence.ROUGH)
        tap("Map place 1")
        shown("Band 1")
        assertEquals(listOf("open SITE-A"), mapCalls)
    }

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi")
    fun thePhotoDateStandsOnTheMapWhereThereIsRoom() {
        show(StandIn(square))
        shown("Photo from") // without a tap on "Map data"
        assertEquals("the credit is not opened", 0, compose.onAllNodesWithText(MAP_SOURCES).fetchSemanticsNodes().size)
    }

    /** A map file with one building (made-up places), as the server's map-maker writes it. */
    private fun withBuildings() = SiteMapGot.Ready(java.io.File("site.pmtiles"), siteMap, false, SiteShapes.read(SiteShapesTest.file(SiteShapesTest.ONE)))

    @Test
    fun aSiteWithBuildingsOpensOnThemAndThePhotoIsOneTapAway() {
        gotMaps += withBuildings()
        show(StandIn(square))
        shown("The blocks are shown")
        tapTargets("blocks")
        assertEquals("said only under Map data", 0, compose.onAllNodesWithText(MAP_BLOCKS).fetchSemanticsNodes().size)
        tap("Map data")
        shown(MAP_BLOCKS)
        shown(siteMap.credit)
        assertEquals("the photo's date only with the photo", 0, compose.onAllNodesWithText("Photo from", substring = true).fetchSemanticsNodes().size)
        word(SHOW_PHOTO)
        shown("The photo is shown")
        shown("Photo from")
        word(SHOW_MAP)
        shown("The blocks are shown")
    }

    @Test
    fun aSiteWithoutBuildingsOpensOnThePhotoAsBefore() {
        show(StandIn(square))
        shown("The photo is shown")
        tap("Map data")
        for (words in listOf(SHOW_PHOTO, SHOW_MAP, MAP_BLOCKS)) assertEquals(words, 0, compose.onAllNodesWithText(words).fetchSemanticsNodes().size)
    }

    /** Roads and water but no building: the photo first, the drawn map one tap away, nothing said about buildings. */
    @Test
    fun aSiteWithRoadsButNoBuildingOpensOnThePhoto() {
        val road = SiteShapesTest.outline("[[10.0,20.0],[10.1,20.0]]", type = "LineString")
        gotMaps += SiteMapGot.Ready(java.io.File("site.pmtiles"), siteMap, false, SiteShapes.read(SiteShapesTest.file("""{"roads":{"features":[$road]}}""")))
        show(StandIn(square))
        shown("The photo is shown")
        tap("Map data")
        assertEquals(0, compose.onAllNodesWithText(MAP_BLOCKS).fetchSemanticsNodes().size)
        word(SHOW_MAP)
        shown("The blocks are shown")
    }

    /** A map that adds a corner wherever it is touched. */
    private object TouchMap : FenceMap {
        override fun ready(context: Context) = true

        @Composable
        override fun Show(
            modifier: Modifier, site: SiteMapGot.Ready, photo: Boolean, here: PlaceRead.Fix?, saved: DrawnFence.SavedPoint?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?,
            middle: MapMiddle, onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit, onWhere: () -> Unit,
        ) {
            SideEffect { middle.drawn = true }
            Box(modifier.testTag("map").clickable { onTap(LAT, LON) })
        }
    }

    // Found on a phone, 24 Dec 2026: the panels lie over the map; a touch on one is never a corner behind it.
    @Test
    fun aTouchOnAPanelNeverAddsACorner() {
        gotMaps += withBuildings()
        show(TouchMap)
        waitFor("Corners: 0")
        fun touch(text: String) = reach(compose.onAllNodesWithText(text, substring = true).onFirst()).performTouchInput { click() }.also { compose.waitForIdle() }
        touch(DrawnFence.shortCredit(siteMap.credit))
        compose.onNodeWithText("Site A").performTouchInput { click() }
        touch(MAP_BLOCKS.take(20))
        // The panel's own rim, beside its words.
        compose.onNodeWithTag("map").performTouchInput { click(androidx.compose.ui.geometry.Offset(16.dp.toPx(), height - 20.dp.toPx())) }
        compose.waitForIdle()
        shown("Corners: 0")
        compose.onNodeWithTag("map").performTouchInput { click(androidx.compose.ui.geometry.Offset(width - 4.dp.toPx(), 4.dp.toPx())) }
        shown("Corners: 1")
    }

    /** The credit's panel is under the cross, above the dock and beside the map's own buttons, short or whole. */
    private fun creditIsClear() {
        val map = bounds("map")
        val credit = bounds("credit")
        val strip = with(compose.density) { mapButtonsStrip(map.height.toDp()).toPx() }
        val free = with(compose.density) { bounds("cross").inflate(8.dp.toPx()) }
        assertFalse("clear of the cross and what is around it", credit.overlaps(free) || compose.onNodeWithText("Site A").fetchSemanticsNode().boundsInRoot.overlaps(free))
        assertTrue("above the dock", credit.bottom <= bounds("dock").top)
        assertTrue("the buttons' strip stays free", credit.right <= map.right - strip)
        assertTrue("still to be tapped", credit.height >= with(compose.density) { 48.dp.toPx() } - 1)
    }

    /** With the long credit of a real file (464 characters covered two thirds of the map on a phone, 24 Dec 2026). */
    private fun theCredit() {
        gotMaps += withBuildings().copy(map = siteMap.copy(credit = realCredit))
        show(TouchMap)
        val sentence = "Contains modified Copernicus Sentinel data 2026"
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(sentence).fetchSemanticsNodes().isNotEmpty() }
        creditIsClear()
        assertEquals("the whole sentence without scrolling", 0f, compose.onNodeWithTag("credit").fetchSemanticsNode().config[SemanticsProperties.VerticalScrollAxisRange].maxValue(), 0f)
        nothingCutOff()
        wholeCreditCanBeRead(realCredit)
        tap("Map data")
        compose.onNodeWithText(sentence).assertIsDisplayed()
        // Also once the dock is small.
        compose.onNodeWithTag("map").performTouchInput { click(androidx.compose.ui.geometry.Offset(width - 4.dp.toPx(), height * 0.6f)) }
        shown("Corners: 1")
        creditIsClear()
    }

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi")
    fun theCreditIsASmallPanelClearOfEverything() = theCredit()

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi", fontScale = 2.0f)
    fun theCreditAtDoubleFontSize() = theCredit()

    /** A credit without the Sentinel sentence is on the map whole, without a tap, and still covers nothing. */
    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi")
    fun aCreditWithoutTheSentenceIsShownWhole() = anotherCredit(realCredit.substringAfter("; "))

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi", fontScale = 2.0f)
    fun aCreditWithoutTheSentenceIsShownWholeAtDoubleFontSize() = anotherCredit(realCredit.substringAfter("; "))

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi", fontScale = 2.0f)
    fun aMiddlingCreditIsShownWhole() = anotherCredit(realCredit.substringAfter("; ").take(131).trim())

    private fun anotherCredit(other: String) {
        gotMaps += withBuildings().copy(map = siteMap.copy(credit = other))
        show(TouchMap)
        shown(other)
        creditIsClear()
        wholeCreditCanBeRead(other)
    }

    /** "Map data" opens the whole credit at its first line, covering nothing; scrolled to the end, the last line shows. */
    private fun wholeCreditCanBeRead(credit: String) {
        tap("Map data")
        creditIsClear()
        val box = bounds("credit")
        fun line(words: String) = compose.onNodeWithText(words, substring = true, useUnmergedTree = true).fetchSemanticsNode()
        assertEquals("starts at the first line", box.top + with(compose.density) { 8.dp.toPx() }, line(credit).positionInRoot.y, 2f)
        assertTrue("room for a few lines: ${box.height}", box.height >= with(compose.density) { 96.dp.toPx() })
        val panel = compose.onNodeWithTag("credit")
        // At its first line and at its end: whole lines only, the last one too.
        val end = panel.fetchSemanticsNode().config[SemanticsProperties.VerticalScrollAxisRange].maxValue()
        for (at in listOf(0f, end)) {
            panel.performSemanticsAction(SemanticsActions.ScrollBy) { it(0f, at) }
            compose.waitForIdle()
            val words = line(credit)
            val laid = mutableListOf<TextLayoutResult>().also { words.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()
            val top = words.config[SemanticsProperties.VerticalScrollAxisRange].value()
            val bottom = top + words.size.height
            for (i in 0 until laid.lineCount) {
                val out = laid.getLineBottom(i) <= top + 4 || laid.getLineTop(i) >= bottom - 4
                assertTrue("line $i of the credit is cut", out || (laid.getLineTop(i) >= top - 4 && laid.getLineBottom(i) <= bottom + 4))
            }
            if (at == end) assertEquals("the last line", laid.getLineBottom(laid.lineCount - 1), bottom, 2f)
        }
        for (more in listOf(MAP_SOURCES, MAP_BLOCKS)) line(more)
        compose.onNodeWithText("Map data", useUnmergedTree = true).assertIsDisplayed()
    }

    /** As the map-maker writes it (464 characters). */
    private val realCredit = "Contains modified Copernicus Sentinel data 2026; Building footprints: Microsoft Global ML Building Footprints (CDLA Permissive 2.0); " +
        "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS " +
        "by the European Union and ESA; all rights reserved. The organisations in charge of the Copernicus programme by law or by " +
        "delegation do not incur any liability for any use of the Copernicus WorldDEM-30"

    private fun bounds(tag: String) = compose.onNodeWithTag(tag).fetchSemanticsNode().boundsInRoot

    /** The buttons of the dock with their whole words, on the screen without scrolling, side by side or in two rows. */
    private fun buttons(vararg words: String) = words.forEach { compose.onNodeWithText(it).assertIsDisplayed() }.also { nothingCutOff() }

    /** Every text on the page has the room it needs (the site's own name may be shortened on one line at the usual sizes). [scrolls]: a text that may, its words still whole. */
    private fun nothingCutOff(scrolls: String? = null, where: String = "") {
        for (node in compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()) {
            val it = laidOut(node)
            val words = it.layoutInput.text.text
            if (words != scrolls) assertTrue("$where cut off: $words", it.getLineBottom(it.lineCount - 1) <= it.size.height + 1 && !it.isLineEllipsized(it.lineCount - 1))
            for (line in 0 until it.lineCount - 1) {
                val end = it.getLineEnd(line)
                assertFalse("$where broken inside a word: $words", words[end - 1].isLetterOrDigit() && words[end].isLetterOrDigit())
            }
        }
    }

    private fun laidOut(node: SemanticsNode) = mutableListOf<TextLayoutResult>().also { node.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()

    /** The first line of [words] is whole on the screen, without scrolling: what is cut away by its panel or the scrolling does not count. [more]: other words may follow. */
    private fun firstLineInSight(words: String, where: String, more: Boolean = false) {
        val node = compose.onNodeWithText(words, substring = more, useUnmergedTree = true).fetchSemanticsNode()
        val seen = node.boundsInRoot
        assertEquals("$where not at its start: $words", node.positionInRoot.y, seen.top, 1f)
        assertEquals("$where scrolled: $words", 0f, node.config.getOrNull(SemanticsProperties.VerticalScrollAxisRange)?.value?.invoke() ?: 0f, 0f)
        assertTrue("$where only ${seen.height} px of a line of: $words", seen.height >= laidOut(node).getLineBottom(0) - 1)
    }

    /** On the MD's phone (720x1600 at 300 dpi): the map's share of the page at the start and once drawing, and what stands where. */
    private fun fullScreen(atStart: Double, drawing: Double) {
        gotMaps += withBuildings().copy(map = siteMap.copy(credit = realCredit))
        show(TouchMap)
        waitFor(DRAW_HOW)
        val root = compose.onAllNodes(isRoot()).onFirst().fetchSemanticsNode().boundsInRoot
        fun share() = (bounds("map").height / root.height).toDouble()
        assertTrue("at the start: ${share()}", share() >= atStart)
        assertEquals("from the top", 0f, bounds("map").top, 1f)
        // The count and what is missing, without scrolling.
        for (said in listOf("Corners: 0", "A fence needs at least 3 corners before it can be closed.")) compose.onNodeWithText(said).assertIsDisplayed()
        shown(DrawnFence.ROUGH)
        buttons("Undo", "Add corner", "Done")
        compose.onNodeWithText("Undo").assertIsNotEnabled()
        compose.onNodeWithText("Done").assertIsNotEnabled()
        val touch = { compose.onNodeWithTag("map").performTouchInput { click(androidx.compose.ui.geometry.Offset(width - 4.dp.toPx(), height * 0.6f)) } }
        touch()
        shown("Corners: 1")
        gone(DRAW_HOW)
        shown("A fence needs at least 3 corners before it can be closed.")
        assertTrue("while drawing: ${share()}", share() >= drawing)
        val map = bounds("map")
        val dock = bounds("dock")
        assertEquals("the dock right under the map, never over it", map.bottom, dock.top, 1f)
        assertEquals("the dock at the bottom", root.bottom, dock.bottom, 1f)
        assertEquals("the cross in the middle", map.center.x, bounds("cross").center.x, 1f)
        assertEquals("the cross in the middle", map.center.y, bounds("cross").center.y, 1f)
        creditIsClear()
        for (said in listOf("Corners: 1", "A fence needs at least 3 corners before it can be closed.")) compose.onNodeWithText(said).assertIsDisplayed()
        tapTargets("full screen")
        press("Menu")
        for (action in listOf("Clear", "Walk the edge instead", "Remove the saved map from this phone")) compose.onNodeWithText(action).assertIsDisplayed()
        nothingCutOff()
    }

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi")
    fun theMapFillsAPhone() = fullScreen(atStart = 0.6, drawing = 0.75)

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi", fontScale = 2.0f)
    fun theMapFillsAPhoneAtDoubleFontSize() = fullScreen(atStart = 0.5, drawing = 0.55)

    /** The cross marks the place that Add corner takes: a corner at the middle of the map, and Undo takes it away. */
    @Test
    fun addCornerPutsACornerUnderTheCross() {
        show(StandIn(square))
        shown(DRAW_CROSS)
        compose.onNodeWithTag("cross").assertIsDisplayed()
        tap("Add corner")
        shown("Corners: 1")
        for (i in 0 until 3) tap("Map place ${i + 2}")
        tap("Done")
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("Yard")
        tap("Save with your fingerprint")
        shown("Saved.")
        val first = JSONArray(proposals().single().args["points"]).getJSONObject(0)
        assertEquals(MIDDLE.first, first.getDouble("latitude"), 1e-9)
        assertEquals(MIDDLE.second, first.getDouble("longitude"), 1e-9)
    }

    /** Until the map was drawn once no corner changes; when that takes long the page says so, and goes on when it comes. */
    @Test
    fun noCornerChangesBeforeTheMapIsDrawn() {
        val map = StandIn(square, draws = false)
        show(map)
        waitFor("Corners: 0")
        compose.onNodeWithText("Add corner").assertIsNotEnabled()
        // Waiting it is readable, never faded: the pale ground of the pair LookTest asserts.
        val button = compose.onNodeWithText("Add corner").captureToImage().toPixelMap()
        assertEquals(0xFF000000 or Palettes.LIGHT.soft, button[button.width / 2, button.height / 6].toArgb().toLong() and 0xFFFFFFFF)
        assertEquals(0, compose.onAllNodesWithText(DrawnFence.MAP_NOT_READY).fetchSemanticsNodes().size)
        compose.mainClock.advanceTimeBy(MAP_LATE_MS + 500)
        shown(DrawnFence.MAP_NOT_READY)
        press("Menu")
        shown("Walk the edge instead")
        compose.runOnIdle { map.draws = true }
        gone(DrawnFence.MAP_NOT_READY)
        compose.onNodeWithText("Add corner").assertIsEnabled()
    }

    /** From the fingerprint question on, what was signed is what is shown, kept and sent. */
    @Test
    fun nothingChangesWhileTheFingerprintIsAsked() {
        fingerWaits = true
        val run = DrawRun(server, kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Unconfined), "SITE-A", "Site A")
        for ((lat, lon) in square) run.tap(lat, lon)
        run.close()
        run.name = "Yard"
        run.signAndSend(null, approves = false)
        val signed = run.drawing
        assertTrue(signed.closed)
        for ((what, change) in listOf<Pair<String, () -> Unit>>(
            "undo" to run::undo, "clear" to run::clear, "close" to run::close, "a tap" to { run.tap(LAT, LON) }, "a move" to { run.move(0, LAT + 0.002, LON) },
            "a delete" to { run.remove(0) }, "a pick" to { run.pick(1) }, "a second signature" to { run.signAndSend(null, approves = false) },
        )) {
            change()
            assertEquals(what, signed, run.drawing)
            assertNull(what, run.picked)
        }
        assertEquals("asked once", 1, signedDocs.size)
        run.name = "Another name"
        var keptThen: String? = null
        during = { keptThen = stored }
        finger!!()
        compose.waitUntil(WAIT_MS) { run.done != null }
        val entry = JSONObject(keptThen!!).let { it.getJSONObject(it.keys().next()) }
        assertEquals("Yard", entry.getString("name"))
        assertEquals(square.map { DrawnFence.corner(it.first, it.second) }, entry.getJSONArray("corners").let { a -> a.indices().map { FenceShape.Corner(a.getJSONArray(it).getDouble(0), a.getJSONArray(it).getDouble(1)) } })
    }

    @Test
    fun theShapeCannotBeOpenedWhileTheFingerprintIsAsked() {
        fingerWaits = true
        drawAndClose()
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("Yard")
        tap("Save with your fingerprint")
        for (button in listOf("Save with your fingerprint", "Change the shape")) reach(compose.onNodeWithText(button)).assertIsNotEnabled()
        compose.runOnIdle { finger!!() }
        shown("Saved.")
    }

    /** The largest number of corners is said, not silently kept to: the one past it stands until Undo. */
    @Test
    fun oneCornerTooManyIsSaid() {
        drawnZones = """{"min_area_m2": 100.0, "max_area_m2": 50000000.0, "max_points": 3}"""
        show(StandIn(square))
        for (i in square.indices) tap("Map place ${i + 1}")
        shown(FenceShape.tooMany(3))
        compose.onNodeWithText("Done").assertIsNotEnabled()
        tap("Undo")
        gone(FenceShape.tooMany(3))
        shown("Corners: 3")
    }

    /**
     * The north button beside the four others on maps from a small phone's with large text to a tablet's: whole, clear of each other, of
     * the top row, the cross and the credit; the others stay where they are when it comes. On a very low map it stands for "3D".
     */
    @Test
    @Config(qualifiers = "w840dp-h1100dp")
    fun theNorthButtonHasItsPlaceOnEveryMap() {
        var high by mutableStateOf(190.dp)
        var turned by mutableStateOf(false)
        var north = 0
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                Box(Modifier.size(320.dp, high).testTag("map")) { MapButtons(high, true, turned, { 37f }, {}, {}, {}, {}, { north++ }) }
            }
        }
        val four = listOf("Zoom in", "Zoom out", "Tilt or flat", "Where am I")
        fun at(words: String) = compose.onNodeWithContentDescription(words).fetchSemanticsNode().boundsInRoot
        for (h in (190..420 step 5) + listOf(545, 700, 1000)) {
            compose.runOnIdle { high = h.dp; turned = false }
            compose.waitForIdle()
            assertEquals(0, compose.onAllNodes(hasContentDescription(TO_NORTH)).fetchSemanticsNodes().size)
            val before = four.associateWith(::at)
            compose.runOnIdle { turned = true }
            compose.waitForIdle()
            val stay = if (h < 252) four - "Tilt or flat" else four
            for (one in stay) assertEquals("$h: $one", before[one], at(one))
            val all = (stay + TO_NORTH).associateWith(::at)
            with(compose.density) {
                val map = bounds("map")
                val cross = androidx.compose.ui.geometry.Rect(map.center.x - 22.dp.toPx(), map.center.y - 22.dp.toPx(), map.center.x + 22.dp.toPx(), map.center.y + 22.dp.toPx())
                val credit = androidx.compose.ui.geometry.Rect(12.dp.toPx(), map.center.y + 32.dp.toPx(), map.right - mapButtonsStrip(h.dp).toPx(), map.bottom)
                for ((words, box) in all) {
                    assertEquals("$h: $words is whole", 52.dp.toPx(), box.height, 1f)
                    assertTrue("$h: $words is on the map, under the top row", box.top >= 64.dp.toPx() - 1 && box.bottom <= map.bottom && box.right <= map.right - 12.dp.toPx() + 1)
                    assertFalse("$h: $words on the cross", box.overlaps(cross))
                    assertFalse("$h: $words on the credit", box.overlaps(credit))
                    for ((other, its) in all) if (other != words) assertFalse("$h: $words on $other", box.overlaps(its))
                }
                assertTrue("$h: clear of the site's name", all.getValue(TO_NORTH).let { it.top >= map.center.y || it.left >= map.right - mapNameStrip(h.dp).toPx() })
            }
        }
        press(TO_NORTH)
        assertEquals(1, north)
    }

    /** On a tilted map Add corner and Move change nothing: the map turns flat first, the next tap counts. */
    @Test
    fun onATiltedMapNoCornerChanges() {
        val map = StandIn(square, tilt = 45.0)
        show(map)
        tap("Add corner")
        shown("Corners: 0")
        assertEquals("flat now", 0.0, map.tilt, 0.0)
        tap("Add corner")
        shown("Corners: 1")
        tap("Map place 2")
        tap("Tap corner 2")
        map.tilt = 45.0
        tap("Move")
        assertEquals("flat now", 0.0, map.tilt, 0.0)
        shown(drawMove(2)) // still picked, still where it was
        tap("Move")
        gone(drawMove(2))
        shown("Corners: 2")
    }

    private fun aPickedCorner() {
        show(StandIn(square))
        for (i in square.indices) tap("Map place ${i + 1}")
        tap("Tap corner 2")
        shown(drawMove(2))
        buttons("Delete corner 2", "Move", "Cancel")
        tapTargets("picked")
        for (other in listOf("Undo", "Add corner", "Done")) assertEquals(other, 0, compose.onAllNodesWithText(other).fetchSemanticsNodes().size)
        tap("Cancel")
        shown("Corners: 4")
        buttons("Undo", "Add corner", "Done")
        tap("Tap corner 2")
        tap("Move")
        buttons("Undo", "Add corner", "Done")
        tap("Undo")
        tap("Tap corner 2")
        tap("Delete corner 2")
        shown("Corners: 3")
    }

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi")
    fun aPickedCornerHasItsOwnRow() = aPickedCorner()

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi", fontScale = 2.0f)
    fun aPickedCornerHasItsOwnRowsAtDoubleFontSize() = aPickedCorner()

    /** A map with its real buttons, turned, that is worked by the test. */
    private class Hands : FenceMap {
        lateinit var tap: (Double, Double) -> Unit
        lateinit var pick: (Int) -> Unit

        override fun ready(context: Context) = true

        @Composable
        override fun Show(
            modifier: Modifier, site: SiteMapGot.Ready, photo: Boolean, here: PlaceRead.Fix?, saved: DrawnFence.SavedPoint?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?,
            middle: MapMiddle, onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit, onWhere: () -> Unit,
        ) {
            SideEffect { middle.drawn = true; tap = onTap; pick = onPick }
            BoxWithConstraints(modifier.testTag("map")) { if (!drawing.closed) MapButtons(maxHeight, true, true, { 37f }, {}, {}, {}, onWhere, {}) }
        }
    }

    /**
     * Found by the readability audit, 24 Dec 2026: on small phones the buttons' words broke ("Und / o") and the row with Back and
     * the menu was squeezed to a strip. Every state of the page, upright and lying down, up to double text size, in the plain look and
     * in Outdoor (its letters are larger). At least one whole line of the credit is always on the map, and a tap shows all of it; why
     * "Done" waits, and what a picked corner asks for, start in sight.
     */
    @Test
    @Config(qualifiers = "w900dp-h900dp")
    fun everyWordIsWholeAndEveryButtonFullOnSmallPhones() {
        gotMaps += withBuildings().copy(map = siteMap.copy(credit = realCredit))
        var phone by mutableStateOf(Triple(IntSize(320, 480), 1f, Palettes.LIGHT))
        val map = Hands()
        val dense = compose.density.density
        compose.setContent {
            val (size, scale, look) = phone
            // The phone's text size outside the theme, as in the app: Outdoor's own cap counts.
            CompositionLocalProvider(LocalDensity provides Density(dense, scale)) { ErpTheme(look) {
                LaunchedEffect(Unit) { app.lifecycle.currentState = Lifecycle.State.RESUMED }
                val info = object : WindowInfo {
                    override val isWindowFocused = true
                    override val containerSize = IntSize((size.width * dense).toInt(), (size.height * dense).toInt())
                }
                CompositionLocalProvider(LocalLifecycleOwner provides app, LocalWindowInfo provides info) {
                    key(phone) { Box(Modifier.size(size.width.dp, size.height.dp)) { DrawFencePage(server, "SITE-A", "Site A", place, mayDecide = true, map = map, onWalk = {}, onBack = {}) } }
                }
            } }
        }
        val sizes = listOf(IntSize(320, 480), IntSize(320, 640), IntSize(360, 640), IntSize(360, 740), IntSize(568, 320), IntSize(640, 360), IntSize(740, 360), IntSize(853, 384))
        for (size in sizes) for (scale in listOf(1f, 1.3f, 2f)) for (look in listOf(Palettes.LIGHT, Palettes.OUTDOOR)) {
            compose.runOnIdle { phone = Triple(size, scale, look) }
            val where = "$size at $scale${if (look == Palettes.OUTDOOR) ", Outdoor" else ""}:"
            val credit = DrawnFence.shortCredit(realCredit)
            // Over the drawn map and over the photo, which has its date to say too.
            fun bothViews(check: () -> Unit) {
                compose.waitForIdle()
                check()
                word(SHOW_PHOTO)
                check()
                word(SHOW_MAP)
            }
            fun whole(vararg words: String) = bothViews {
                for (word in words) assertTrue("$where $word in sight", compose.onNodeWithText(word).fetchSemanticsNode().let { it.boundsInRoot.height >= it.size.height - 1 && it.size.height >= 48 * dense - 1 })
                for (button in listOf("Menu", "Zoom in", "Zoom out", "Where am I", TO_NORTH) + if (size.width < size.height) listOf("Back") else emptyList()) {
                    val box = compose.onNodeWithContentDescription(button).fetchSemanticsNode().boundsInRoot
                    assertTrue("$where $button is ${box.width} x ${box.height}", minOf(box.width, box.height) >= 52 * dense - 1)
                }
                assertTrue("$where the site's name", compose.onAllNodesWithText("Site A", substring = true).fetchSemanticsNodes().isNotEmpty())
                tapTargets(where)
                firstLineInSight(credit, where)
                nothingCutOff(scrolls = credit, where = where)
            }
            waitFor("Corners: 0")
            whole("Undo", "Add corner", "Done")
            // The whole credit: in its panel, or on a low map in a window of its own.
            fun creditTap() = compose.onNodeWithTag("credit").performSemanticsAction(SemanticsActions.OnClick)
            firstLineInSight(DRAW_MORE, where)
            bothViews {
                val photo = compose.onAllNodesWithText(SHOW_MAP).fetchSemanticsNodes().isNotEmpty()
                creditTap()
                waitFor(MAP_SOURCES)
                firstLineInSight(realCredit, "$where opened,", more = true)
                assertEquals("$where the photo's date", photo, compose.onAllNodesWithText("Photo from", substring = true).fetchSemanticsNodes().isNotEmpty())
                if (compose.onAllNodesWithText("Back").fetchSemanticsNodes().isEmpty()) creditTap() else word("Back")
                gone(MAP_SOURCES)
            }
            // Sides that cross: "Done" waits, and the reason starts in sight.
            compose.runOnIdle { for ((latitude, longitude) in bowtie) map.tap(latitude, longitude) }
            waitFor(FenceShape.CROSSES)
            compose.onNodeWithText("Done").assertIsNotEnabled()
            whole("Undo", "Add corner", "Done")
            firstLineInSight(FenceShape.CROSSES, where)
            repeat(bowtie.size) { word("Undo") }
            waitFor("Corners: 0")
            compose.runOnIdle { for ((latitude, longitude) in square) map.tap(latitude, longitude) }
            waitFor("Corners: 4")
            whole("Undo", "Add corner", "Done")
            compose.runOnIdle { map.pick(1) }
            waitFor(drawMove(2))
            whole("Delete corner 2", "Move", "Cancel")
            firstLineInSight(drawMove(2), where)
            word("Cancel")
            word("Done")
            waitFor("The shape is closed.")
            bothViews {
                firstLineInSight(credit, "$where closed,")
                nothingCutOff(scrolls = credit, where = "$where closed,")
            }
        }
    }

    /** The opened credit of a map that gets low closes: no window comes up unasked. */
    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi", fontScale = 2.0f)
    fun theOpenCreditClosesWhenTheMapGetsLow() {
        gotMaps += withBuildings()
        var high by mutableStateOf(853.dp)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                LaunchedEffect(Unit) { app.lifecycle.currentState = Lifecycle.State.RESUMED }
                CompositionLocalProvider(LocalLifecycleOwner provides app) {
                    Box(Modifier.size(384.dp, high)) { DrawFencePage(server, "SITE-A", "Site A", place, map = TouchMap, onWalk = {}, onBack = {}) }
                }
            }
        }
        tap("Map data")
        shown(MAP_SOURCES)
        compose.runOnIdle { high = 480.dp }
        gone(MAP_SOURCES)
        gone("Map data")
        assertEquals("no window", 0, compose.onAllNodesWithText("Back").fetchSemanticsNodes().size)
        compose.onNodeWithTag("credit").performSemanticsAction(SemanticsActions.OnClick)
        shown(MAP_SOURCES)
        word("Back")
        gone(MAP_SOURCES)
    }

    /** After Done the sheet: the name, the empty reason, the note, the signature; Back or "Change the shape" leads to the same corners. */
    private fun theSheet() {
        show(StandIn(square), mayDecide = true)
        for (i in square.indices) tap("Map place ${i + 1}")
        tap("Done")
        shown("The shape is closed.")
        assertTrue("the shape stays in sight", bounds("dock").height <= compose.onAllNodes(isRoot()).onFirst().fetchSemanticsNode().boundsInRoot.height * 0.56f)
        shown("Band 4") // the map with the shape
        val top = compose.onNodeWithContentDescription("Back").fetchSemanticsNode().boundsInRoot.bottom
        assertTrue("room for the shape between the top row and the credit", bounds("credit").top - top >= with(compose.density) { 64.dp.toPx() })
        assertEquals("the credit's sentence whole", 0f, compose.onNodeWithTag("credit").fetchSemanticsNode().config[SemanticsProperties.VerticalScrollAxisRange].maxValue(), 0f)
        assertEquals("nothing to add now", 0, compose.onAllNodes(hasTestTag("cross") or hasText("Add corner")).fetchSemanticsNodes().size)
        shown(Zones.REASON_OPTIONAL)
        assertEquals("the reason starts empty", listOf("", ""), compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().map { it.config[SemanticsProperties.EditableText].text })
        shown(DrawnFence.CONFIRM_ON_SITE)
        val off = "A line drawn on this picture can be 10 to 20 m off."
        val said = reach(compose.onNodeWithText(off)).assertIsDisplayed().fetchSemanticsNode().positionInRoot.y
        assertTrue("above the signature", said < compose.onNodeWithText("Save with your fingerprint").fetchSemanticsNode().positionInRoot.y)
        reach(compose.onNodeWithText("Save with your fingerprint")).assertIsNotEnabled()
        reach(compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true))).performTextInput("Yard")
        nothingCutOff()
        compose.runOnUiThread { backs!!.onBackPressed() }
        shown("Corners: 4")
        shown("Add corner")
        tap("Done")
        tap("Change the shape")
        shown("Corners: 4")
        tap("Done")
        shown("Yard")
        tap("Save with your fingerprint")
        shown("Saved.")
        assertEquals(square.map { DrawnFence.corner(it.first, it.second) }, JSONArray(proposals().single().args["points"]).let { a -> a.indices().map { FenceShape.Corner(a.getJSONObject(it).getDouble("latitude"), a.getJSONObject(it).getDouble("longitude")) } })
    }

    /** Once the map is gone nothing answers for its middle. */
    @Test
    fun aMapThatIsGoneHasNoMiddle() {
        val middle = MapMiddle().apply { at = { use -> use(0.0, 0.0) }; drawn = true }
        middle.gone()
        middle.at { _, _ -> error("a corner from a map that is gone") }
        assertFalse(middle.drawn)
    }

    private fun JSONArray.indices() = 0 until length()

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi")
    fun theSheetKeepsTheCorners() = theSheet()

    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi", fontScale = 2.0f)
    fun theSheetKeepsTheCornersAtDoubleFontSize() = theSheet()

    /** A kept fence the server refused comes back closed; it can still be changed. */
    @Test
    fun aRefusedKeptFenceCanBeChanged() {
        stored = JSONObject().put("draw-request-0001", kept("SITE-A", "Yard", emptyMap()).put("refused", DrawnFence.REFUSED)).toString()
        show(StandIn(square))
        shown(DrawnFence.REFUSED)
        tap("Change the shape")
        tap("Tap corner 2")
        tap("Delete corner 2")
        shown("Corners: 3")
    }

    /** From 840 dp: the words and buttons at the left (40 %), the same clean map at the right (60 %). */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun onATabletTheMapKeepsItsSide() {
        gotMaps += withBuildings()
        show(TouchMap)
        shown(DRAW_HOW)
        val map = bounds("map")
        val root = compose.onAllNodes(isRoot()).onFirst().fetchSemanticsNode().boundsInRoot
        assertEquals("the map's share", 0.6, (map.width / root.width).toDouble(), 0.01)
        assertEquals("its full height", root.height, map.height, 1f)
        buttons("Undo", "Add corner", "Done")
        assertTrue(compose.onNodeWithText("Done").fetchSemanticsNode().boundsInRoot.right <= map.left)
        compose.onNodeWithTag("map").performTouchInput { click(androidx.compose.ui.geometry.Offset(4.dp.toPx(), height * 0.4f)) }
        shown("Corners: 1")
        shown(DRAW_HOW)
        press("Menu")
        tap("Walk the edge instead")
        assertEquals(1, walked)
    }

    /** The phone turned: the app redraws itself (the manifest's `configChanges`), and the drawing is still there. */
    @Test
    @Config(qualifiers = "w384dp-h853dp-300dpi")
    fun theDrawingSurvivesATurnOfThePhone() {
        val upright = IntSize(720, 1600)
        var window by mutableStateOf(upright)
        val map = StandIn(square)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val info = object : WindowInfo {
                    override val isWindowFocused = true
                    override val containerSize get() = window
                }
                LaunchedEffect(Unit) { app.lifecycle.currentState = Lifecycle.State.RESUMED }
                CompositionLocalProvider(LocalLifecycleOwner provides app, LocalWindowInfo provides info) {
                    DrawFencePage(server, "SITE-A", "Site A", place, map = map, onWalk = {}, onBack = {})
                }
            }
        }
        for (i in 0 until 3) tap("Map place ${i + 1}")
        assertEquals("upright: the dock under the map", 1, compose.onAllNodes(hasTestTag("dock")).fetchSemanticsNodes().size)
        compose.runOnIdle { window = IntSize(1600, 720) }
        compose.waitForIdle()
        assertEquals("lying down: beside it", 0, compose.onAllNodes(hasTestTag("dock")).fetchSemanticsNodes().size)
        shown("Corners: 3")
        compose.runOnIdle { window = upright }
        shown("Corners: 3")
        // The cross stands on the new map: a corner goes to its middle, never to the old one's.
        tap("Add corner")
        shown("Corners: 4")
        tap("Undo")
        tap("Done")
        shown("The shape is closed.")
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
        shown("Corners: 3") // a tap on a corner takes nothing away
        tap("Delete corner 2")
        shown("Corners: 2")
        fromMenu("Clear")
        shown("Corners: 0")
        // One Undo per step, the deleted corner too.
        for (corners in listOf(2, 3, 2, 1, 0)) {
            tap("Undo")
            shown("Corners: $corners")
        }
    }

    @Test
    fun theSavedMapCanBeRemoved() {
        show(StandIn(square))
        shown(DRAW_HOW)
        fromMenu("Remove the saved map from this phone")
        compose.waitUntil(WAIT_MS) { "remove SITE-A" in mapCalls }
    }

    private fun gone(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isEmpty() }

    /** The page's clock goes on: the time of several readings. */
    private fun laterOn() = compose.mainClock.advanceTimeBy(4 * HERE_GAP_MS).also { compose.waitForIdle() }

    @Test
    fun locationOffIsSaidAndThePlaceComesByItself() {
        phoneSays = PlaceRead.Missing(NoPlace.LOCATION_OFF)
        show(StandIn(square))
        shown("The phone at null")
        shown("No location: the phone's location is switched off. It is read by itself once location is switched on.")
        shown("Where am I")
        phoneSays = fix()
        waitFor("The phone at $LAT")
        gone("No location")
        phoneSays = fix(LAT + 0.001)
        waitFor("The phone at ${LAT + 0.001}")
    }

    @Test
    fun theSitesSavedPointIsAPinWithItsRadius() {
        checkInSites = """[{"name": "SITE-A", "label": "Site A", "latitude": ${LAT + 0.002}, "longitude": $LON, "radius_m": 150, "shifts": []}]"""
        show(StandIn(square))
        shown("The pin at ${LAT + 0.002}, 150.0")
        shown("The pin is the site's saved point. The dotted circle is its radius, 150 m.")
    }

    @Test
    fun withoutASavedPointNoPinIsShownOrNamed() {
        checkInSites = """[{"name": "SITE-B", "label": "Site B", "latitude": $LAT, "longitude": $LON, "radius_m": 150, "shifts": []}]"""
        show(StandIn(square))
        shown("The pin at null, null")
        assertEquals(0, compose.onAllNodesWithText("saved point", substring = true).fetchSemanticsNodes().size)
    }

    @Test
    fun aMadeUpPlaceNeverCounts() {
        phoneSays = fix(mock = true)
        show(StandIn(square))
        shown("This place comes from an app that makes up places, so it is not used.")
        shown("The phone at null")
    }

    @Test
    fun aPlaceOutsideTheMapIsSaidWhenAsked() {
        phoneSays = fix(LAT + 1)
        show(StandIn(square))
        waitFor("The phone at ${LAT + 1}")
        assertEquals(0, compose.onAllNodesWithText(DrawnFence.HERE_OFF_MAP).fetchSemanticsNodes().size)
        tap("Where am I")
        shown(DrawnFence.HERE_OFF_MAP)
        phoneSays = fix()
        gone(DrawnFence.HERE_OFF_MAP)
    }

    /** Only the approximate place allowed: the page says that the precise one is needed, not that nothing is allowed. */
    @Test
    fun anApproximatePlaceIsSaidAsSuch() {
        org.robolectric.Shadows.shadowOf(org.robolectric.RuntimeEnvironment.getApplication()).grantPermissions(android.Manifest.permission.ACCESS_COARSE_LOCATION)
        phoneSays = PlaceRead.Missing(NoPlace.PERMISSION_REFUSED)
        show(StandIn(square))
        shown(DrawnFence.HERE_ROUGH_ONLY)
        assertEquals(0, compose.onAllNodesWithText("not allowed", substring = true).fetchSemanticsNodes().size)
    }

    /** The app left while the phone's own location question is open: back on the page its answer is still heard. */
    @Test
    fun theLocationQuestionLeftOpenIsStillAnswered() {
        val asked = mutableListOf<Int>()
        val phone = object : ActivityResultRegistry() {
            override fun <I, O> onLaunch(requestCode: Int, contract: ActivityResultContract<I, O>, input: I, options: ActivityOptionsCompat?) { asked += requestCode }
        }
        val owner = object : ActivityResultRegistryOwner { override val activityResultRegistry = phone }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                LaunchedEffect(Unit) { app.lifecycle.currentState = Lifecycle.State.RESUMED }
                CompositionLocalProvider(LocalLifecycleOwner provides app, LocalActivityResultRegistryOwner provides owner) {
                    DrawFencePage(server, "SITE-A", "Site A", rememberPhoneSenses().place, map = StandIn(square), onWalk = {}, onBack = {})
                }
            }
        }
        tap("Where am I")
        shown("Finding your location…")
        compose.runOnIdle { app.lifecycle.currentState = Lifecycle.State.CREATED }
        compose.runOnIdle { app.lifecycle.currentState = Lifecycle.State.RESUMED }
        compose.waitForIdle()
        assertEquals("one question", 1, asked.size)
        compose.runOnIdle { phone.dispatchResult(asked.single(), mapOf(android.Manifest.permission.ACCESS_FINE_LOCATION to false)) }
        gone("Finding your location…")
        shown("No location: the app is not allowed to read it.")
    }

    /** A refusal is the person's to change: asked again by a tap only, never by itself, also not after the background. */
    @Test
    fun aRefusedLocationIsAskedAgainOnlyByATap() {
        phoneSays = PlaceRead.Missing(NoPlace.PERMISSION_REFUSED)
        show(StandIn(square))
        shown("No location: the app is not allowed to read it. Allow it for this app in the phone's settings.")
        laterOn()
        compose.runOnIdle { app.lifecycle.currentState = Lifecycle.State.CREATED }
        compose.runOnIdle { app.lifecycle.currentState = Lifecycle.State.RESUMED }
        laterOn()
        assertEquals(1, placeReads)
        phoneSays = fix()
        tap("Where am I")
        shown("The phone at $LAT")
    }

    @Test
    fun thePlaceIsReadOnlyWhileThePageIsOpenAndInFront() {
        show(StandIn(square))
        waitFor("The phone at $LAT")
        val first = placeReads
        laterOn()
        assertTrue("read again by itself", placeReads > first)
        compose.runOnIdle { app.lifecycle.currentState = Lifecycle.State.CREATED }
        compose.waitForIdle()
        val inBackground = placeReads
        laterOn()
        assertEquals("nothing in the background", inBackground, placeReads)
        compose.runOnIdle { app.lifecycle.currentState = Lifecycle.State.RESUMED }
        compose.waitUntil(WAIT_MS) { placeReads > inBackground }
        compose.runOnIdle { pageOpen = false }
        compose.waitForIdle()
        val closed = placeReads
        laterOn()
        assertEquals("nothing once the page closed", closed, placeReads)
    }

    /** The app's bottom bar is away while the fence is drawn, and back on [way] out. */
    private fun barComesBack(way: () -> Unit) {
        assertEquals("before", 0, MapRoom.pages)
        show(StandIn(square))
        shown(DRAW_HOW)
        assertEquals("while drawing", 1, MapRoom.pages)
        way()
        compose.waitUntil(WAIT_MS) { MapRoom.pages == 0 }
    }

    @Test
    fun theBarComesBackWithThePagesBack() = barComesBack {
        compose.onNodeWithContentDescription("Back").performSemanticsAction(SemanticsActions.OnClick)
        shown("The page is closed")
    }

    @Test
    fun theBarComesBackWithThePhonesBack() = barComesBack {
        compose.runOnUiThread { backs!!.onBackPressed() }
        shown("The page is closed")
    }

    @Test
    fun theBarComesBackWithTheWalk() = barComesBack { fromMenu("Walk the edge instead") }

    @Test
    fun theBarComesBackWhenTheMapIsRemoved() = barComesBack { fromMenu("Remove the saved map from this phone") }

    /** An alert, another place of the app or a sign-out takes the page away without its own Back. */
    @Test
    fun theBarComesBackWhenThePageIsTakenAway() = barComesBack { compose.runOnIdle { pageOpen = false } }

    /** Saved: the page says so and is still open, its map gone. */
    @Test
    fun theBarComesBackOnceTheFenceIsSaved() = barComesBack {
        for (i in square.indices) tap("Map place ${i + 1}")
        tap("Done")
        compose.onNode(hasSetTextAction() and hasText("Name of the zone", substring = true)).performTextInput("Gate")
        tap("Save with your fingerprint")
        shown(DrawnFence.CONFIRM_ON_SITE)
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
