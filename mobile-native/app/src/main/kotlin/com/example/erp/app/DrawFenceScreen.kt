package com.example.erp.app

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.boundsInParent
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.example.erp.core.Attendance
import com.example.erp.core.Building
import com.example.erp.core.Drawing
import com.example.erp.core.DrawnFence
import com.example.erp.core.FenceShape
import com.example.erp.core.Format
import com.example.erp.core.NoPlace
import com.example.erp.core.PlaceRead
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.Why
import com.example.erp.core.ZoneApproval
import com.example.erp.core.Zones
import java.time.LocalDateTime
import java.util.UUID
import kotlin.coroutines.resume
import kotlin.math.ceil
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * The map behind "Draw the fence on the map" (b144). The page's rules never see a map library: a tap gives a place, a
 * corner dragged gives its index and new place, a corner tapped is picked (the page offers "Delete corner N"), and the
 * page draws again from its
 * [Drawing]. A real build uses [MapLibreFenceMap] on the site's own map file; tests use a stand-in.
 */
interface FenceMap {
    /** Whether this phone can show the map (its graphics). */
    fun ready(context: android.content.Context): Boolean

    /**
     * [site]'s map over [modifier], its [photo] or its buildings drawn, opened where [DrawnFence.opensAt] says, the phone's place [here] on it with the ring of its accuracy, and the site's point [saved] as a pin with its radius; [drawing] and its extra-room band [margin] on it,
     * its line dashed red while [wrong], corner [picked] ringed and brought to the middle, the building [marked] with a thick edge, a closed shape shown whole. The map's own
     * buttons (zoom, tilt, "Where am I": it goes to [here] and calls [onWhere]) are always there. It answers [middle] while it is shown.
     */
    @Composable
    fun Show(
        modifier: Modifier, site: SiteMapGot.Ready, photo: Boolean, here: PlaceRead.Fix?, saved: DrawnFence.SavedPoint?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?, marked: Building?,
        middle: MapMiddle, onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit, onWhere: () -> Unit,
    )
}

/**
 * The place under the page's cross, the middle of the map: [at] hands it over (latitude, longitude). On a tilted map nothing
 * is handed over; the map turns flat first, as for a touch. [covered]: the pixels at the map's foot under the page's credit,
 * for a closed shape to be shown above them; [credit]: that panel's place on the map. [drawn]: the map was drawn completely once;
 * until then no corner changes. [cross]: the same place as it is now, to mark the building there; [show] brings corners whole
 * into view with their middle under the cross. [bearing]: how far the map is turned, in degrees, for the next map when the phone is turned.
 */
class MapMiddle {
    var at: (use: (Double, Double) -> Unit) -> Unit = {}
    var cross by mutableStateOf<FenceShape.Corner?>(null)
    var show: (List<FenceShape.Corner>) -> Unit = {}
    var covered by mutableIntStateOf(0)
    var credit = Rect.Zero
    var bearing = 0.0
    var drawn by mutableStateOf(false)

    /** The map left the page (also when the phone is turned: another one comes): its middle is no place any more. */
    fun gone() {
        at = {}
        cross = null
        show = {}
        drawn = false
    }
}

/** After this long without a drawn map the page says so; the map still counts when it comes later. */
internal const val MAP_LATE_MS = 10_000L

/** The map of a real build (Google's maps left out: their terms forbid tracing outlines from their pictures). */
internal fun buildFenceMap(): FenceMap? = MapLibreFenceMap

/** The fingerprint question of a drawn fence. */
internal const val SIGN_DRAWN = "Sign the fence"

// The short sentences (owner, 28 December 2026, #225, 8145928105); the others of this page are in core DrawnFence.
internal const val DRAW_HOW = "Tap each corner, or use the cross and Add corner."
internal const val DRAW_MORE = "At least 3 corners."
internal const val DRAW_MOVE = "Put the cross on the new place, tap Move."
internal const val DRAW_NO_KEY = "This phone holds no sign-in key for you, so the fence cannot be signed. Ask your admin for a new key."
internal const val DRAW_NOT_KEPT = "This phone could not keep the fence. Keep this page open until it is saved."
internal const val DRAW_NO_USER = "The app does not know who is signed in, so the fence cannot be signed. Sign in again."

/**
 * One drawn fence at a site (b144; rules in core `DrawnFence`, F1-F16). The server's capability is read first
 * (`bootstrap` `drawn_zones`); the corners come from taps on the map; the fence is signed once with the walk's key and
 * sent as a zone proposal. The signed proposal is kept sealed in the safe until an answer came, and a lost or busy
 * answer sends the same proposal again by itself (the same `drawing`, so never a second zone).
 */
internal class DrawRun(private val server: ServerWalk, private val scope: CoroutineScope, val site: String, private val label: String) {
    enum class Check { READING, NO_ANSWER, SIGNED_OUT, NOT_ON_SERVER, READY }

    var check by mutableStateOf(Check.READING)
        private set
    var limits = FenceShape.DEFAULT_LIMITS
        private set
    var drawing by mutableStateOf(Drawing())
        private set

    /** F22: the site's saved point, when the start answer has it. */
    var saved by mutableStateOf<DrawnFence.SavedPoint?>(null)
        private set
    var name by mutableStateOf("")
    var reason by mutableStateOf("")

    /** What is wrong with the shape as it stands, said while it is drawn; under 3 corners the page says so itself. */
    val problem: String? by derivedStateOf { if (drawing.closed || drawing.corners.size < 3) null else FenceShape.problem(drawing.corners, limits, drawn = true) }

    /** The corner tapped on the map: the page offers "Delete corner N" (a brush with a glove deletes nothing). */
    var picked by mutableStateOf<Int?>(null)
        private set
    var told by mutableStateOf<String?>(null)
        private set

    /** P379: what the last tap on "Use this building" did, until the next change of the drawing. */
    var said by mutableStateOf<Pair<StatusKind, List<String>>?>(null)
        private set

    /** P379: the building the corners there would be replaced with, while the person is asked. */
    var asked by mutableStateOf<Building?>(null)
        private set
    var done by mutableStateOf<DrawnFence.Sent.Done?>(null)
        private set
    var busy by mutableStateOf(false)
        private set
    var failing by mutableStateOf(false)
        private set
    var keyAsking by mutableStateOf(false)
        private set

    /** The signed proposal waiting for its answer (kept in the safe under [proposalId]); null: nothing sent. */
    private var proposal: Map<String, String?>? = null
    private var proposalId: String? = null
    val sending: Boolean get() = proposal != null

    /** From the fingerprint question to the answer: what was signed is what is shown, so nothing changes. */
    private val fixed: Boolean get() = sending || keyAsking

    init {
        restore()
    }

    fun read() {
        if (busy) return
        check = Check.READING
        call({ server.drawnZones() }) { (reply, found) ->
            saved = server.savedPoint(reply, site)
            check = when {
                found != null -> Check.READY.also { limits = found }
                reply is Reply.NoConnection || (reply is Reply.Answer && reply.status in 500..599) -> Check.NO_ANSWER
                reply is Reply.Answer && (reply.status == 401 || reply.status in 300..399) -> Check.SIGNED_OUT
                else -> Check.NOT_ON_SERVER
            }
            failing = check == Check.NO_ANSWER
            // A proposal kept from before goes on by itself once the server is known to take it.
            if (check == Check.READY && proposal != null) send()
        }
    }

    fun tap(latitude: Double, longitude: Double) {
        if (fixed) return
        touched()
        drawing = drawing.add(latitude, longitude, limits)
    }

    fun move(index: Int, latitude: Double, longitude: Double) {
        if (fixed) return
        touched()
        drawing = drawing.move(index, latitude, longitude)
    }

    fun undo() {
        if (fixed) return
        touched()
        drawing = drawing.undo()
    }

    fun remove(index: Int) {
        if (fixed) return
        touched()
        drawing = drawing.remove(index)
    }

    fun pick(index: Int) {
        if (fixed || index !in drawing.corners.indices) return
        touched()
        picked = index
    }

    fun clear() {
        if (fixed) return
        touched()
        drawing = drawing.clear()
    }

    fun unpick() {
        touched()
    }

    fun close() {
        if (fixed) return
        touched()
        drawing = drawing.close(limits).first
    }

    private fun touched() {
        picked = null
        said = null
    }

    /**
     * P379: the tap on "Use this building", [near] being what is at the cross. True: the drawing follows the building now. A
     * refusal is said, and with corners there already the question comes first ([asked]).
     */
    fun useBuilding(near: List<Building>): Boolean {
        if (fixed || drawing.closed) return false
        val no = DrawnFence.noUse(near, drawing, limits)
        if (no != null) return false.also { say(no) }
        val one = near.single()
        if (drawing.corners.isEmpty()) return true.also { follow(one) }
        touched()
        asked = one
        return false
    }

    fun follow(building: Building) {
        asked = null
        if (fixed || drawing.closed) return
        touched()
        drawing = drawing.follow(building)
        said = StatusKind.OK to listOfNotNull(DrawnFence.useFollows(drawing.corners.size), DrawnFence.USE_YARD.takeIf { building.yards.isNotEmpty() }, DrawnFence.ROUGH)
    }

    fun keepCorners() {
        asked = null
    }

    /** Why the tap on "Use this building" changed nothing. */
    fun say(words: String) {
        said = StatusKind.INFO to listOf(words)
    }

    /** Another building is at the cross, or none: why the last tap changed nothing is no longer true. */
    fun otherBuilding() {
        if (said?.first == StatusKind.INFO) said = null
    }

    /**
     * One fingerprint, then the proposal goes; a name and a typed reason are checked first. [approves] (Z14): with a
     * reason, that fingerprint approves the zone too. The name, the reason, the corners and the time are taken once,
     * before the question: a field changed while it is open changes nothing that is asked, signed or sent.
     */
    fun signAndSend(activity: FragmentActivity?, approves: Boolean) {
        if (busy || fixed || !drawing.closed) return
        val zone = Zones.label(name).takeIf { it.isNotEmpty() } ?: return run { told = "Give the zone a name." }
        val why = reason.trim()
        Zones.optionalReasonProblem(why)?.let { told = it; return }
        val user = server.user() ?: return run { told = DRAW_NO_USER }
        told = null
        val id = UUID.randomUUID().toString()
        val drawn = drawing
        val corners = drawn.corners
        val approval = if (approves && why.isNotEmpty()) ZoneApproval(zone, why, System.currentTimeMillis(), java.time.ZoneId.systemDefault(), server.clockOffsetS()) else null
        val signed = DrawnFence.signed(user, site, id, zone, corners, Attendance.serverTime(LocalDateTime.now(), 0), approval)
        keyAsking = true
        val answered: (KeyOutcome<ByteArray>) -> Unit = { outcome ->
            keyAsking = false
            when (outcome) {
                is KeyOutcome.Done -> {
                    val signature = java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(outcome.value)
                    proposal = DrawnFence.proposeArgs(site, zone, id, corners, signed, signature, why)
                    proposalId = id
                    // The page and the kept copy show what was signed.
                    name = zone
                    reason = why
                    drawing = drawn
                    keep(corners, zone, why)
                    send()
                }
                KeyOutcome.Cancelled -> told = "Not signed. Nothing was sent."
                KeyOutcome.Gone -> told = DRAW_NO_KEY
                is KeyOutcome.Trouble -> told = outcome.sentence
                else -> told = "Not signed. Nothing was sent."
            }
        }
        if (approval == null) server.signDrawn(activity, signed, answered)
        else server.signApproval(activity, true, approval.question(label, FenceShape.areaM2(corners)), signed, answered)
    }

    /** The app's recovery pass: what waits for an answer goes again. */
    fun retry() {
        if (!failing || busy) return
        failing = false
        if (check == Check.NO_ANSWER) read() else send()
    }

    private fun send() {
        val args = proposal ?: return
        if (busy) return
        call({ server.proposeDrawn(args) }) { reply ->
            // The recovery pass is sending kept fences now: this one goes again by itself, never twice at once.
            if (reply == null) return@call run { failing = true }
            if (signedOutAnswer(reply)) {
                // Kept: it goes again once signed in and this page is open.
                told = Why.SIGNED_OUT.sentence
                return@call
            }
            when (val sent = DrawnFence.afterPropose(reply)) {
                DrawnFence.Sent.Again -> failing = true
                is DrawnFence.Sent.Done -> {
                    forget()
                    done = sent
                }
                is DrawnFence.Sent.Refused -> {
                    // The signed proposal is spent: the fence stays drawn, to be changed and signed again.
                    forget()
                    told = sent.sentence
                }
            }
        }
    }

    /** One call off the main thread; [then] gets its answer on the main thread. */
    private fun <T> call(work: () -> T, then: (T) -> Unit) {
        busy = true
        scope.launch {
            val got = try {
                withContext(Dispatchers.IO) { work() }
            } finally {
                busy = false
            }
            then(got)
        }
    }

    private fun forget() {
        proposal = null
        server.dropDrawn(proposalId ?: return)
        proposalId = null
    }

    // ---- The signed proposals kept on the phone, one per request ID (sealed in the safe; ServerWalk.drawnKept).

    /** [corners], [name] and [reason] exactly as they were signed. */
    private fun keep(corners: List<FenceShape.Corner>, name: String, reason: String) {
        val args = proposal ?: return
        val json = JSONObject().put("site", site).put("name", name).put("reason", reason).put("args", JSONObject(args))
            .put("corners", JSONArray(corners.map { JSONArray().put(it.latitude).put(it.longitude) }))
        if (!server.keepDrawn(proposalId ?: return, json)) told = DRAW_NOT_KEPT
    }

    /**
     * This site's first kept fence comes back on the page: one still waiting goes on; one the server refused while the
     * page was closed is said and taken off (the shape stays, to change and sign again). A kept copy that cannot be
     * read is said ([DrawnFence.SAVED_NOT_KNOWN], A21), then cleared: it cannot be sent.
     */
    private fun restore() {
        val all = when (val got = server.drawnKept()) {
            DrawnStore.Locked -> return // locked now: kept as it is, read again when the page opens unlocked
            DrawnStore.Damaged -> {
                told = DrawnFence.SAVED_NOT_KNOWN
                server.dropDrawn(null)
                return
            }
            is DrawnStore.Kept -> got.all
        }
        val (id, json) = all.entries.firstOrNull { it.value.optString("site") == site } ?: return
        try {
            name = json.getString("name")
            reason = json.optString("reason")
            val rows = json.getJSONArray("corners")
            drawing = Drawing((0 until rows.length()).map { i -> rows.getJSONArray(i).let { FenceShape.Corner(it.getDouble(0), it.getDouble(1)) } }, closed = true)
            if (json.has("refused")) {
                told = json.getString("refused")
                server.dropDrawn(id)
                return
            }
            val args = json.getJSONObject("args")
            proposal = args.keys().asSequence().associateWith { args.getString(it) }
            proposalId = id
        } catch (e: JSONException) {
            told = DrawnFence.SAVED_NOT_KNOWN
            server.dropDrawn(id)
        }
    }
}

/**
 * "Draw a new zone on the map" at [site] (b144): the same people as the walk ([server] is the walk's, the server
 * decides). The server's capability first, then the site's own map file ([ServerWalk.siteMaps], sealed on the phone).
 * No map on this phone, none on the server, or no drawn fences there: the plain sentence and [onWalk]. On a phone the map
 * fills the page (MD, 24 Dec 2026) and what is said and done stands in a dock under it, never over it: the corners, then,
 * once the shape is closed, its name and the signature. From 840 dp, and on a phone lying down, the dock stays at the left
 * (40 %) and the map at the right (60 %). [mayDecide]: a reason may put the zone in use at once,
 * with [approveSigned] (the server's `approve_signed`) by the one fingerprint that signs the drawing (Z14).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun DrawFencePage(server: ServerWalk, site: String, label: String, place: PlaceReader, mayDecide: Boolean = false, approveSigned: Boolean = false, map: FenceMap? = buildFenceMap(), onWalk: () -> Unit, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val activity = LocalActivity.current as? FragmentActivity
    val context = LocalContext.current
    val run = remember(site) { DrawRun(server, scope, site, label) }
    val maps = server.siteMaps
    val mapReady = remember(map) { map != null && maps != null && map.ready(context) }
    var got by remember(site) { mutableStateOf<SiteMapGot?>(null) }
    var opening by remember { mutableStateOf(false) }
    val openMap: () -> Unit = {
        if (!opening && maps != null) {
            opening = true
            scope.launch {
                got = try {
                    withContext(Dispatchers.IO) { maps.open(site) }
                } finally {
                    opening = false
                }
            }
        }
    }
    DisposableEffect(Unit) {
        onDispose {
            FingerprintQuestion.left(run.keyAsking)
            // The plain copy handed to the map engine goes with the page.
            maps?.let { Thread { it.close() }.start() }
        }
    }
    AutoRecover(run.failing && !run.busy) { run.retry() }
    AutoRecover(got == SiteMapGot.NoAnswer && !opening) { openMap() }
    LaunchedEffect(mapReady) {
        if (!mapReady) return@LaunchedEffect
        run.read()
    }
    LaunchedEffect(run.check) { if (run.check == DrawRun.Check.READY && got == null) openMap() }
    val title = "Draw a new zone: $label"
    val leave = { if (!run.busy) onBack() }
    val window = LocalWindowInfo.current.containerSize
    val wide = window.width > window.height || with(LocalDensity.current) { window.width.toDp() } >= 840.dp
    val big = bigText()
    val ready = got as? SiteMapGot.Ready
    val remove: () -> Unit = {
        if (maps != null && !opening) scope.launch {
            withContext(Dispatchers.IO) { maps.remove(site) }
            onBack()
        }
    }
    val drawingNow = mapReady && run.check == DrawRun.Check.READY && ready != null && run.done == null
    var asks by remember { mutableIntStateOf(0) }
    var askedWhere by remember { mutableStateOf(false) }
    val found = rememberHere(place, drawingNow, asks)
    if (!mapReady || run.check != DrawRun.Check.READY || ready == null || run.done != null) {
        // Once it is saved, Back stays in sight under the words.
        val saved: (@Composable () -> Unit)? = if (run.done == null) null else ({
            Box(Modifier.padding(horizontal = Look.Gap, vertical = 8.dp).widthIn(max = 640.dp)) { MainButton("Back", onBack) }
        })
        AdminPage(leave, title, foot = saved, test = TestPage.DRAW_FENCE) { DrawSteps(run, mapReady, got, onWalk, onBack) }
        return
    }
    KeepOffScreenshots(TestPage.DRAW_FENCE)
    // From the closed shape one step back is the drawing, its corners as they were; never while it is signed or sent.
    val closed = run.drawing.closed
    val back = { if (closed && !run.sending && !run.keyAsking) run.undo() else leave() }
    BackHandler(onBack = back)
    RoomForTheMap()
    val margin = remember(run.drawing, run.limits) { FenceShape.grown(run.drawing.corners, run.limits.marginM ?: DRAW_BAND_M) }
    // The buildings, sharp at every zoom, when the file has them; a site in open land opens on the photo.
    var photo by remember(ready) { mutableStateOf(ready.shapes?.buildings == null) }
    val middle = remember { MapMiddle() }
    // P379: only where the outlines are seen. The building at the cross; the page is drawn again only when it is another one.
    val outlines = ready.shapes?.outlines.orEmpty()
    val offered = outlines.isNotEmpty() && !photo && !closed && run.picked == null
    val near by remember(ready) { derivedStateOf { middle.cross?.let { Building.near(outlines, it) }.orEmpty() } }
    val marked = if (offered) near.singleOrNull() else null
    LaunchedEffect(near, offered) { run.otherBuilding() }
    val useBuilding: @Composable () -> Unit = {
        OutlineButton(DrawnFence.USE_BUILDING, {
            var flat = false
            // The building with the thick edge, not what the cross reached while the map still glides.
            middle.at { _, _ ->
                flat = true
                if (run.useBuilding(near)) middle.show(run.drawing.corners)
            }
            if (!flat) run.say(DrawnFence.USE_FLAT_NOW)
        }, enabled = middle.drawn, inside = PaddingValues(horizontal = 12.dp, vertical = 8.dp))
    }
    run.asked?.let { building ->
        AppAlertDialog(
            onDismissRequest = run::keepCorners,
            text = { Text(DrawnFence.useQuestion(run.drawing.corners.size), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
            confirmButton = { SmallAction(DrawnFence.USE_REPLACE, { run.follow(building); middle.show(run.drawing.corners) }) },
            dismissButton = { SmallAction(DrawnFence.USE_KEEP, run::keepCorners) },
        )
    }
    var late by remember { mutableStateOf(false) }
    LaunchedEffect(middle.drawn) {
        late = false
        if (!middle.drawn) {
            delay(MAP_LATE_MS)
            late = true
        }
    }
    // The person may have allowed the approximate place only: that says what to switch on.
    val roughOnly = remember(found) { ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED }
    val here = DrawnFence.hereLine(ready.map, found, askedWhere, roughOnly)
    val notes = listOfNotNull(DrawnFence.MAP_NOT_READY.takeIf { late }, here, if (ready.fromCopy) "No signal: the map saved on this phone." else null)
    val mapView: @Composable (Modifier, Boolean) -> Unit = { m, nameBelow ->
        BoxWithConstraints(m) {
            map!!.Show(Modifier.fillMaxSize(), ready, photo, DrawnFence.here(found), run.saved, run.drawing, margin, run.problem != null, run.picked, marked, middle, run::tap, run::move, run::pick) {
                askedWhere = true
                // Only a refused location waits for the person; everything else is read again by itself.
                if ((found as? PlaceRead.Missing)?.why == NoPlace.PERMISSION_REFUSED) asks++
            }
            if (!closed) Cross(Modifier.align(Alignment.Center))
            // M2: the site at the top, the credit at the bottom, always on solid panels, never under the map's buttons at the
            // right and never over the cross. A closed shape has neither: the credit takes the width, and on a map left low by
            // the keyboard the whole height beside Back, which is always there.
            val strip = if (closed) 12.dp else mapButtonsStrip(maxHeight)
            val nameStrip = mapNameStrip(maxHeight)
            val low = closed && maxHeight < 190.dp
            val backHere = !wide || maxHeight < LOW_PAGE
            val siteName = @Composable { MapPanel(maxHeight / 2 - CROSS, Modifier) { Text(label, Modifier.verticalScroll(rememberScrollState()), style = MaterialTheme.typography.titleMedium, color = Look.Ink, maxLines = if (big) Int.MAX_VALUE else 1, overflow = TextOverflow.Ellipsis) } }
            if (!low) Column(Modifier.align(Alignment.TopStart).heightIn(max = (maxHeight - CROSS) / 2).padding(start = 12.dp, top = 12.dp, end = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (backHere) MapButton("Back", R.drawable.ic_back, CircleShape, onClick = back)
                    Box(Modifier.weight(1f)) { if (!big) siteName() }
                    if (ready.shapes != null) MapWord(if (photo) SHOW_MAP else SHOW_PHOTO) { photo = !photo }
                    if (!closed) MapMenu(
                        listOfNotNull(("Clear" to run::clear).takeIf { middle.drawn && run.drawing.corners.isNotEmpty() }, "Walk the edge instead" to onWalk, "Remove the saved map from this phone" to remove),
                    )
                }
                if (big && !closed && !nameBelow) Box(Modifier.padding(end = nameStrip - 12.dp)) { siteName() }
            } else Box(Modifier.align(Alignment.TopStart).padding(12.dp)) { MapButton("Back", R.drawable.ic_back, CircleShape, onClick = back) }
            // One button: the credit always, and with a tap on it everything about the map's data.
            val room = if (low) maxHeight - 24.dp else if (closed) maxHeight - 100.dp else maxHeight / 2 - CROSS
            // On a low map there is no room for "Map data" too: at least one whole line of the credit, and the tap opens all of it in
            // a window. Beside two columns of map buttons large words need every dp: "Copernicus" stays whole.
            val small = MaterialTheme.typography.bodySmall
            // A line is drawn on whole pixels, rounded up.
            val line = with(LocalDensity.current) { ceil(small.lineHeight.toPx()).toDp() }
            val tight = room < line * 2 + 20.dp
            // Closed again when the map gets low, or high: no window opens that nobody asked for.
            var sources by remember(tight) { mutableStateOf(false) }
            val all = listOfNotNull(ready.map.credit, MAP_SOURCES, MAP_BLOCKS.takeIf { ready.shapes?.buildings != null }).joinToString("\n")
            val photoFrom = ready.map.photoDay?.takeIf { photo }?.let { "Photo from ${Format.date(it)}" }
            val snug = big && strip > 100.dp
            val start = if (low) 72.dp else if (snug) 4.dp else 12.dp
            val side = if (snug) 8.dp else 14.dp
            // The photo's date stands beside or under "Map data" (its rows measured) only where a line of the credit still fits; else it is
            // with the words behind the tap.
            val measurer = rememberTextMeasurer()
            val dated = !tight && photoFrom != null && with(LocalDensity.current) {
                val width = (maxWidth - start - strip - side * 2).roundToPx()
                val date = small.copy(fontWeight = FontWeight.SemiBold)
                val beside = measurer.measure("Map data", small.copy(fontWeight = FontWeight.Bold)).size.width + 16.dp.roundToPx() + measurer.measure(photoFrom, date).size.width < width
                val rows = if (beside) 1 else 1 + measurer.measure(photoFrom, date, constraints = Constraints(maxWidth = width.coerceAtLeast(1))).lineCount
                room >= line * (1 + rows) + 20.dp
            }
            MapPanel(room, Modifier.align(Alignment.BottomStart).padding(start = start, end = strip, bottom = 12.dp).onGloballyPositioned { middle.covered = it.size.height; middle.credit = it.boundsInParent() }.testTag("credit").heightIn(min = 48.dp).clip(PANEL).clickable { sources = !sources }, side) {
                val words = if (!sources || tight) DrawnFence.shortCredit(ready.map.credit) else listOfNotNull(all, photoFrom.takeIf { !dated }).joinToString("\n")
                // Every line equally high, the first and the last too: whole lines also at the end of the scrolling.
                val even = small.copy(lineHeightStyle = LineHeightStyle(LineHeightStyle.Alignment.Proportional, LineHeightStyle.Trim.None), textDecoration = if (tight) TextDecoration.Underline else null)
                Text(words, Modifier.weight(1f, fill = false).wholeLines(words, even).verticalScroll(rememberScrollState()), style = even, color = if (tight) Look.Accent else Look.Ink) // alone, it looks like the button it is
                if (!tight) FlowRow(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                    Text("Map data", style = small, fontWeight = FontWeight.Bold, color = Look.Accent, textDecoration = TextDecoration.Underline)
                    if (dated) photoFrom?.let { Text(it, style = small, fontWeight = FontWeight.SemiBold, color = Look.Ink) }
                }
            }
            if (sources && tight) AppAlertDialog(
                onDismissRequest = { sources = false },
                text = { Text(listOfNotNull(all, photoFrom).joinToString("\n"), Modifier.verticalScroll(rememberScrollState()), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) },
                confirmButton = { SmallAction("Back", { sources = false }) },
                dismissButton = {},
            )
        }
    }
    // What was just said stands first; words scrolled away come back to it.
    val reading = rememberScrollState()
    LaunchedEffect(run.told, run.said, run.problem, run.picked, closed) { reading.scrollTo(0) }
    BoxWithConstraints(if (wide) Modifier.fillMaxSize() else Modifier.fillMaxSize().imePadding()) {
        val page = maxHeight
        // Large text on a low page: no room for the site's name over the map. It stands after the words, lying down in the title.
        val nameBelow = big && page < if (wide) 312.dp else 780.dp
        // Large words need half of a phone lying down.
        val left = if (big && with(LocalDensity.current) { window.width.toDp() } < 840.dp) 0.5f else 0.4f
        // The buttons always stay in sight (owner, 28 December 2026, #225, 8145928105); the words take what is left and scroll.
        // The keyboard itself, not the field's focus: that stays when the keyboard is closed.
        val typing = WindowInsets.isImeVisible
        val signing: @Composable (Modifier, Boolean, @Composable () -> Unit) -> Unit = { m, fills, around ->
            SignSteps(run, mayDecide, approveSigned, activity, here, m, fills, reading, typing, around)
        }
        if (wide) {
            // A phone lying down has no height to give away: Back stands on the map, less space around and between the parts.
            val low = page < LOW_PAGE
            val (edge, apart) = if (low) 8.dp to 8.dp else Look.Gap to 12.dp
            // There the title comes last: why "Done" waits must be in sight.
            val titleLast = big || low
            val heading = @Composable { Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink) }
            Row(Modifier.fillMaxSize()) {
                Column(Modifier.weight(left).fillMaxHeight().imePadding().padding(edge), verticalArrangement = Arrangement.spacedBy(apart)) {
                    if (!low) TopBar(onBack = back)
                    if (closed) signing(Modifier.weight(1f), true, heading)
                    else Column(Modifier.weight(1f).verticalScroll(reading), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        if (!titleLast) heading()
                        DrawWords(run, notes, guide = true, offered)
                        if (titleLast) heading()
                    }
                    if (offered) useBuilding()
                    if (!closed) DrawButtons(run, middle)
                }
                mapView(Modifier.weight(1 - left).fillMaxHeight(), nameBelow)
            }
        } else Column {
            mapView(Modifier.weight(1f).fillMaxWidth(), nameBelow)
            Surface(Modifier.fillMaxWidth().testTag("dock"), color = Look.Surface, contentColor = Look.Ink) {
                Column {
                    HorizontalDivider(thickness = Look.LineWidth, color = Look.Line)
                    // Longer words scroll, so the map always keeps its part.
                    if (closed) {
                        // On a low page the field typed in, or a refusal, comes before the map, and on a very low one both buttons in
                        // large letters do; else the map keeps its least height.
                        val most = if ((typing || run.told != null || (big && page < 380.dp)) && page < LOW_PAGE) page * 0.7f else maxOf(page * if (big) 0.45f else 0.55f, minOf(page - LEAST_MAP, 268.dp))
                        signing(Modifier.heightIn(max = most).padding(Look.Gap), false) {
                            if (big) Text(label, style = MaterialTheme.typography.titleMedium, color = Look.Ink) // no room for it over the shape
                        }
                    } else Column(Modifier.heightIn(max = page - minOf(LEAST_MAP, page * 0.6f)).padding(horizontal = Look.Gap, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        val empty = run.drawing.corners.isEmpty()
                        if (offered) useBuilding()
                        // The words give that button its room, not the map: the credit's sentence needs that.
                        Column(Modifier.weight(1f, fill = false).heightIn(max = page * if (offered) 0.175f else if (empty) 0.25f else 0.4f).verticalScroll(reading), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            DrawWords(run, notes, guide = empty, offered)
                            if (nameBelow) Text(label, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                        }
                        DrawButtons(run, middle)
                    }
                }
            }
        }
    }
}

/**
 * The phone's place, read again [HERE_GAP_MS] after each answer while [active] and the app is in front: nothing is asked
 * once the page closed or the app went to the background (a question already with the phone ends by itself within its 20 s,
 * its answer unused), and nothing is kept or sent. A refused permission is not asked for again by itself, only when [asks]
 * goes up (the person's tap) or once it was allowed in the phone's settings.
 */
@Composable
private fun rememberHere(reader: PlaceReader, active: Boolean, asks: Int): PlaceRead? {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var found by remember { mutableStateOf<PlaceRead?>(null) }
    var refusedAt by remember { mutableIntStateOf(-1) }
    LaunchedEffect(reader, active, asks, lifecycle) {
        if (!active) return@LaunchedEffect
        // STARTED, not RESUMED: the phone's own permission question only pauses the app.
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            val allowed = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
            if (refusedAt == asks && !allowed) return@repeatOnLifecycle
            // Back from the background: the place from before is not shown as if it were now.
            found = null
            while (true) {
                val got = suspendCancellableCoroutine { going -> reader.read { if (going.isActive) going.resume(it) } }
                found = got
                if ((got as? PlaceRead.Missing)?.why == NoPlace.PERMISSION_REFUSED) {
                    refusedAt = asks
                    break
                }
                delay(HERE_GAP_MS)
            }
        }
    }
    return found
}

/** The wait between two readings of the phone's place while the map is open. */
internal const val HERE_GAP_MS = 2_000L

/** "Map data": where the picture comes from (M2). */
internal const val MAP_SOURCES = "Picture: Copernicus Sentinel-2, made into one file per site by the company system."

/** The heights that are not known (`SiteShapes`; agreed: owner, 24 December 2026, #225, 8030625296). */
internal const val HEIGHT_GUESSED = "Where no height is known, it is guessed from the size of the building. It is not measured."

/** "Map data", for a file with buildings: whose outlines they are, and that the height is mostly not a real one. */
internal const val MAP_BLOCKS = "Buildings: outlines from Microsoft, found by computer in satellite pictures. Some may be missing or old. $HEIGHT_GUESSED"
internal const val SHOW_PHOTO = "Photo"
internal const val SHOW_MAP = "Map"

/** The cross in the middle of the map, where "Add corner" and "Move" put a corner: thin, in the text's colour on its casing. A touch goes through it. */
@Composable
private fun Cross(modifier: Modifier) {
    val casing = Look.Surface
    val ink = Look.Ink
    Canvas(modifier.size(CROSS).testTag("cross")) {
        for ((color, thick) in listOf(casing to 5.dp.toPx(), ink to 2.dp.toPx())) {
            drawLine(color, Offset(0f, center.y), Offset(size.width, center.y), thick)
            drawLine(color, Offset(center.x, 0f), Offset(center.x, size.height), thick)
        }
    }
}

private val CROSS = 44.dp

/** The photo or the drawn map: the button names the other one. */
@Composable
private fun MapWord(word: String, onClick: () -> Unit) {
    Surface(onClick, shape = RoundedCornerShape(14.dp), color = Look.Surface, border = BorderStroke(Look.LineWidth, Look.Line), contentColor = Look.Ink) {
        Box(Modifier.heightIn(min = 52.dp).padding(horizontal = 14.dp), contentAlignment = Alignment.Center) { Text(word, style = MaterialTheme.typography.labelLarge) }
    }
}

/** The rare actions of the page, behind one button of the map. */
@Composable
private fun MapMenu(actions: List<Pair<String, () -> Unit>>) {
    var open by remember { mutableStateOf(false) }
    Box {
        MapButton("Menu", R.drawable.ic_more, CircleShape) { open = true }
        DropdownMenu(open, { open = false }, containerColor = Look.Surface, border = BorderStroke(Look.LineWidth, Look.Line)) {
            // P317: the menu is a window of its own; the app's text size again.
            KeepTextSize {
                for ((words, act) in actions) DropdownMenuItem({ Text(words, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }, { open = false; act() }, Modifier.heightIn(min = Look.Touch))
            }
        }
    }
}

/** Text this large needs its own row for the site's name: beside the map's buttons it no longer fits. */
@Composable
private fun bigText() = LocalDensity.current.fontScale >= 1.15f

/** The map keeps this height while corners are drawn: its top row, the cross, its own buttons and one line of the credit at double text size need it. The words under it scroll. */
private val LEAST_MAP = 212.dp

/** A page under this height, as on a phone lying down, has no row to give to Back alone. */
private val LOW_PAGE = 480.dp

private val PANEL = RoundedCornerShape(16.dp)

/** A solid panel over the map photo (M2): never text straight on the picture, never higher than its [room]. */
@Composable
private fun MapPanel(room: Dp, modifier: Modifier, side: Dp = 14.dp, content: @Composable ColumnScope.() -> Unit) {
    Surface(modifier.heightIn(max = room.coerceAtLeast(48.dp)), shape = PANEL, color = Look.Surface, border = BorderStroke(Look.LineWidth, Look.Line)) {
        Column(Modifier.padding(horizontal = side, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp), content = content)
    }
}

/** No more than whole lines of [words] in view: a line cut through its letters cannot be read. The rest scrolls. */
@Composable
private fun Modifier.wholeLines(words: String, style: TextStyle): Modifier {
    val measurer = rememberTextMeasurer()
    return layout { text, room ->
        val laid = measurer.measure(words, style, constraints = Constraints(maxWidth = room.maxWidth))
        val fits = (0 until laid.lineCount).map { laid.getLineBottom(it).toInt() }.lastOrNull { it <= room.maxHeight }
        val shown = text.measure(if (fits == null || laid.size.height <= room.maxHeight) room else room.copy(maxHeight = fits))
        layout(shown.width, shown.height) { shown.place(0, 0) }
    }
}

/** The extra room shown around a drawn line when the server sends no margin (the plan's 30-50 m). */
internal const val DRAW_BAND_M = 40.0

/** The corners and the area on one line, where it fits. */
@Composable
private fun Counts(drawing: Drawing) = FlowRow(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
    Text("Corners: ${drawing.corners.size}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    if (drawing.corners.size >= 3) Text("Area: ${FenceShape.areaWords(drawing.areaM2)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
}

/** What is said while the corners are drawn: first what is wrong or picked (why "Done" waits, also that corners are missing), then how many, the lines about the map ([notes]), and with [guide] how to draw. [offered]: "Use this building" is there. */
@Composable
private fun DrawWords(run: DrawRun, notes: List<String>, guide: Boolean, offered: Boolean) {
    run.problem?.let { Status(StatusKind.BAD, it, style = MaterialTheme.typography.bodyMedium) }
    run.told?.let { Notice(StatusKind.WARN, it) }
    run.said?.let { (kind, words) ->
        Status(kind, words.first(), style = MaterialTheme.typography.bodyMedium)
        for (line in words.drop(1)) Text(line, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
    }
    if (run.picked != null) Text(DRAW_MOVE, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
    if (run.drawing.corners.size < 3) Text(DRAW_MORE, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    Counts(run.drawing)
    for (note in notes) Text(note, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
    val words = if (!guide) emptyList() else listOfNotNull(DRAW_HOW, DrawnFence.USE_HOW.takeIf { offered && run.drawing.corners.isEmpty() }, DrawnFence.ROUGH.takeIf { run.said?.first != StatusKind.OK }, run.saved?.let(DrawnFence::savedLine), DrawnFence.marginWords(run.limits))
    for (line in words) Text(line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
}

/**
 * The width each of two or three [words] needs as a button with [side] beside its words, and which of them stand together in each
 * row of [width] pixels. Two that do not fit on one line each stand beside each other in two lines, broken between words.
 */
@Composable
private fun buttonRows(words: List<String>, width: Int, side: Dp): Pair<List<Int>, List<List<Int>>> {
    val measurer = rememberTextMeasurer()
    val style = MaterialTheme.typography.labelLarge
    val edges = with(LocalDensity.current) { (side * 2).roundToPx() } + 2 // and a pixel each side for rounding
    val gap = with(LocalDensity.current) { 8.dp.roundToPx() }
    val need = { text: String -> measurer.measure(text, style, maxLines = 1).size.width + edges }
    val needs = words.map(need)
    val widest = needs.indexOf(needs.max())
    if (needs.sum() + (words.size - 1) * gap <= width) return needs to listOf(words.indices.toList())
    if (words.size == 2) {
        val broken = words.map { text ->
            val parts = text.split(" ")
            (1 until parts.size).minOfOrNull { maxOf(need(parts.take(it).joinToString(" ")), need(parts.drop(it).joinToString(" "))) } ?: need(text)
        }
        if (broken.sum() + gap <= width) return broken to listOf(listOf(0, 1))
    } else if (needs.sum() - needs[widest] + gap <= width) return needs to listOf(listOf(widest), listOf(0, 1, 2) - widest)
    return needs to words.indices.map { listOf(it) }
}

/** The [buttons] in the [rows] that [buttonRows] measured. */
@Composable
private fun ButtonRows(buttons: List<Pair<String, @Composable (String, Modifier) -> Unit>>, needs: List<Int>, rows: List<List<Int>>, modifier: Modifier = Modifier) =
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (row in rows) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (one in row) buttons[one].let { (word, button) -> button(word, Modifier.weight(needs[one].toFloat())) }
        }
    }

/**
 * Undo, Add corner, Done, once the map was drawn; with a corner picked, what can be done with it. Each word stays whole on one line:
 * all in one row where they fit (measured, as [Segmented]), else the widest over the two others, else one under the other.
 */
@Composable
private fun DrawButtons(run: DrawRun, middle: MapMiddle) {
    val i = run.picked
    val inside = PaddingValues(horizontal = 12.dp, vertical = 8.dp)
    val buttons: List<Pair<String, @Composable (String, Modifier) -> Unit>> = if (i == null) listOf(
        "Undo" to { word, m -> OutlineButton(word, run::undo, m, enabled = middle.drawn && run.drawing.canUndo, inside = inside) },
        "Add corner" to { word, m -> MainButton(word, { middle.at(run::tap) }, m, enabled = middle.drawn, inside = inside) },
        "Done" to { word, m -> MainButton(word, run::close, m, enabled = middle.drawn && run.drawing.corners.size >= 3 && run.problem == null, inside = inside) },
    ) else listOf(
        "Delete corner ${i + 1}" to { word, m -> OutlineButton(word, { run.remove(i) }, m, danger = true, enabled = middle.drawn, inside = inside) },
        "Move" to { word, m -> OutlineButton(word, { middle.at { latitude, longitude -> run.move(i, latitude, longitude) } }, m, enabled = middle.drawn, inside = inside) },
        "Cancel" to { word, m -> OutlineButton(word, run::unpick, m, inside = inside) },
    )
    BoxWithConstraints {
        val (needs, rows) = buttonRows(buttons.map { it.first }, constraints.maxWidth, 12.dp)
        // Three rows of large words on the lowest page scroll, never cut.
        ButtonRows(buttons, needs, rows, Modifier.verticalScroll(rememberScrollState()))
    }
}

/** The page without its map: waiting, not offered, saved. */
@Composable
private fun DrawSteps(run: DrawRun, mapReady: Boolean, got: SiteMapGot?, onWalk: () -> Unit, onBack: () -> Unit) {
    run.done?.let {
        Notice(StatusKind.OK, it.sentence)
        if (it.confirm) Status(StatusKind.INFO, DrawnFence.CONFIRM_ON_SITE)
        return
    }
    val unavailable = when {
        !mapReady -> DrawnFence.NOT_SET_UP
        run.check == DrawRun.Check.NOT_ON_SERVER -> DrawnFence.NOT_ON_SERVER
        run.check == DrawRun.Check.SIGNED_OUT -> Why.SIGNED_OUT.sentence
        got == SiteMapGot.NotReady -> DrawnFence.MAP_NOT_READY
        got is SiteMapGot.Failed -> got.sentence
        else -> null
    }
    if (unavailable != null) {
        Notice(StatusKind.INFO, unavailable)
        MainButton("Walk the edge instead", onWalk)
        OutlineButton("Back", onBack)
        return
    }
    when {
        run.check == DrawRun.Check.READING -> Status(StatusKind.WAIT, "Checking whether the company system takes a drawn fence.")
        run.check == DrawRun.Check.NO_ANSWER || got == SiteMapGot.NoAnswer -> {
            Status(StatusKind.NONE, "No answer yet. The app asks again by itself.")
            OutlineButton("Walk the edge instead", onWalk)
        }
        got == null -> Status(StatusKind.WAIT, "Getting the site map.")
    }
}

/**
 * The closed shape: what was refused or waits, then [top] (the title or the site), the name, the reason and what is said ([note]: the line about the phone's place)
 * scroll in what the two buttons leave; the buttons stay. Only while the keyboard is open ([typing]) on a page too low for the buttons and one line
 * of the field above it do they stand at the end of the words. [fills]: the words take all the height there is.
 */
@Composable
private fun SignSteps(
    run: DrawRun, mayDecide: Boolean, approveSigned: Boolean, activity: FragmentActivity?, note: String?, modifier: Modifier, fills: Boolean,
    reading: ScrollState, typing: Boolean, top: @Composable () -> Unit,
) = BoxWithConstraints(modifier) {
    val scope = rememberCoroutineScope()
    val send: () -> Unit = {
        // The same refusal again changes nothing on the page, so it is brought back into sight here.
        scope.launch { reading.scrollTo(0) }
        run.signAndSend(activity, mayDecide && approveSigned)
    }
    val inside = PaddingValues(8.dp)
    val buttons: List<Pair<String, @Composable (String, Modifier) -> Unit>> = listOf(
        "Sign and save" to { word, m -> MainButton(word, send, m, enabled = Zones.label(run.name).isNotEmpty() && !run.keyAsking, inside = inside) },
        "Change shape" to { word, m -> OutlineButton(word, run::undo, m, enabled = !run.keyAsking, inside = inside) },
    )
    val (needs, rows) = buttonRows(buttons.map { it.first }, constraints.maxWidth, 8.dp)
    val measurer = rememberTextMeasurer()
    val style = MaterialTheme.typography.labelLarge
    val density = LocalDensity.current
    val line = with(density) { MaterialTheme.typography.bodyMedium.lineHeight.toDp() }
    // A field of one line with its edges.
    val field = with(density) { MaterialTheme.typography.bodyLarge.lineHeight.toDp() } + 32.dp
    // What the buttons leave: each row as high as its words, and the gap above it.
    val above = rows.fold(maxHeight) { rest, row ->
        val words = row.maxOf { measurer.measure(buttons[it].first, style, constraints = Constraints(maxWidth = with(density) { ((if (row.size == 1) minOf(needs[it], constraints.maxWidth) else needs[it]) - 16.dp.roundToPx()).coerceAtLeast(1) })).size.height }
        rest - maxOf(Look.Touch, with(density) { words.toDp() } + 16.dp) - 8.dp
    }
    val stay = !typing || above >= field
    val room = if (stay) above else maxHeight
    val asks = !run.sending && !run.busy
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Column(Modifier.weight(1f, fill = fills).verticalScroll(reading), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            // With too little height for the card's edges a refusal stands without them: its first line is always in sight.
            run.told?.let { if (room < line + Look.Gap * 2) Status(StatusKind.WARN, it, style = MaterialTheme.typography.bodyMedium) else Notice(StatusKind.WARN, it) }
            if (run.sending) Status(if (run.failing) StatusKind.NONE else StatusKind.WAIT, if (run.failing) "No answer yet. The fence is kept on this phone and is sent by itself." else "Signed. Sending the fence.")
            top()
            if (!run.sending) SignWords(run, mayDecide, note)
            if (asks && !stay) ButtonRows(buttons, needs, rows)
        }
        if (asks && stay) ButtonRows(buttons, needs, rows)
    }
}

@Composable
private fun SignWords(run: DrawRun, mayDecide: Boolean, note: String?) {
    Counts(run.drawing)
    Status(StatusKind.OK, "The shape is closed.")
    Field("Name of the zone", run.name, { run.name = it.take(Zones.LABEL_MAX + 10) })
    if (mayDecide) ReasonField(run.reason, { run.reason = Presence.limit(it) }, Zones.REASON_OPTIONAL)
    else Text(Zones.WAITS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    DrawnFence.marginWords(run.limits)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    Text(DrawnFence.CONFIRM_ON_SITE, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    // Read again before signing (agreed: owner, 24 December 2026 (#225, 8032500598)); about the drawing, so before the line about the phone's place.
    Text(DrawnFence.ROUGH_OFF, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
    note?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Ink) }
    if (run.busy) Status(StatusKind.WAIT, "Sending.")
}
