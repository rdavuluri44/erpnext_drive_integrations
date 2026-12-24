package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.fragment.app.FragmentActivity
import com.example.erp.core.Attendance
import com.example.erp.core.Drawing
import com.example.erp.core.DrawnFence
import com.example.erp.core.FenceShape
import com.example.erp.core.Format
import com.example.erp.core.PlaceRead
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.Why
import com.example.erp.core.ZoneApproval
import com.example.erp.core.Zones
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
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
     * [site]'s map over [modifier], around [start] when it lies on it; [drawing] and its extra-room band [margin] on it,
     * its line dashed red while [wrong], corner [picked] ringed.
     */
    @Composable
    fun Show(
        modifier: Modifier, site: SiteMapGot.Ready, start: FenceShape.Corner?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?,
        onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit,
    )
}

/** The map of a real build (Google's maps left out: their terms forbid tracing outlines from their pictures). */
internal fun buildFenceMap(): FenceMap? = MapLibreFenceMap

/** The fingerprint question of a drawn fence. */
internal const val SIGN_DRAWN = "Sign the fence"

internal const val DRAW_HOW = "Tap the map at each corner of the place, one after the other around it. Drag a corner to move it. Tap a corner to delete it."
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
    var name by mutableStateOf("")
    var reason by mutableStateOf("")
    var problem by mutableStateOf<String?>(null)
        private set

    /** The corner tapped on the map: the page offers "Delete corner N" (a brush with a glove deletes nothing). */
    var picked by mutableStateOf<Int?>(null)
        private set
    var told by mutableStateOf<String?>(null)
        private set
    var done by mutableStateOf<String?>(null)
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

    init {
        restore()
    }

    fun read() {
        if (busy) return
        check = Check.READING
        call({ server.drawnZones() }) { (reply, found) ->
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
        if (sending) return
        problem = null
        picked = null
        drawing = drawing.add(latitude, longitude, limits)
    }

    fun move(index: Int, latitude: Double, longitude: Double) {
        if (sending) return
        problem = null
        picked = null
        drawing = drawing.move(index, latitude, longitude)
    }

    fun undo() {
        if (sending) return
        problem = null
        picked = null
        drawing = drawing.undo()
    }

    fun remove(index: Int) {
        if (sending) return
        problem = null
        picked = null
        drawing = drawing.remove(index)
    }

    fun pick(index: Int) {
        if (!sending && index in drawing.corners.indices) picked = index
    }

    fun clear() {
        if (sending) return
        problem = null
        picked = null
        drawing = drawing.clear()
    }

    fun close() {
        picked = null
        val (next, why) = drawing.close(limits)
        drawing = next
        problem = why
    }

    /**
     * One fingerprint, then the proposal goes; a name and a typed reason are checked first. [approves] (Z14): with a
     * reason, that fingerprint approves the zone too. The name, the reason, the corners and the time are taken once,
     * before the question: a field changed while it is open changes nothing that is asked, signed or sent.
     */
    fun signAndSend(activity: FragmentActivity?, approves: Boolean) {
        if (busy || sending || !drawing.closed) return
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
                    keep()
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
                    done = sent.sentence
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

    private fun keep() {
        val args = proposal ?: return
        val json = JSONObject().put("site", site).put("name", name).put("reason", reason).put("args", JSONObject(args))
            .put("corners", JSONArray(drawing.corners.map { JSONArray().put(it.latitude).put(it.longitude) }))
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
 * No map on this phone, none on the server, or no drawn fences there: the plain sentence and [onWalk]. From 840 dp the
 * steps stay at the left (40 %) and the map at the right (60 %). [mayDecide]: a reason may put the zone in use at once,
 * with [approveSigned] (the server's `approve_signed`) by the one fingerprint that signs the drawing (Z14).
 */
@Composable
internal fun DrawFencePage(server: ServerWalk, site: String, label: String, place: PlaceReader, mayDecide: Boolean = false, approveSigned: Boolean = false, map: FenceMap? = buildFenceMap(), onWalk: () -> Unit, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val activity = LocalActivity.current as? FragmentActivity
    val context = LocalContext.current
    val run = remember(site) { DrawRun(server, scope, site, label) }
    val maps = server.siteMaps
    val mapReady = remember(map) { map != null && maps != null && map.ready(context) }
    var start by remember { mutableStateOf<FenceShape.Corner?>(null) }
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
        // The map opens where the phone is when that lies on the site's map; else on the site.
        place.read { read -> (read as? PlaceRead.Fix)?.takeIf { !it.mock }?.let { start = FenceShape.Corner(it.latitude, it.longitude) } }
    }
    LaunchedEffect(run.check) { if (run.check == DrawRun.Check.READY && got == null) openMap() }
    val title = "Draw a new zone: $label"
    val leave = { if (!run.busy) onBack() }
    val wide = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.width.toDp() } >= 840.dp
    val ready = got as? SiteMapGot.Ready
    val remove: () -> Unit = {
        if (maps != null && !opening) scope.launch {
            withContext(Dispatchers.IO) { maps.remove(site) }
            onBack()
        }
    }
    if (!mapReady || run.check != DrawRun.Check.READY || ready == null || run.done != null) {
        AdminPage(leave, title) { DrawSteps(run, mapReady, got, mayDecide, approveSigned, activity, onWalk, onBack, null) }
        return
    }
    KeepOffScreenshots()
    BackHandler(onBack = leave)
    val margin = remember(run.drawing, run.limits) { FenceShape.grown(run.drawing.corners, run.limits.marginM ?: DRAW_BAND_M) }
    val mapView: @Composable (Modifier) -> Unit = { m ->
        Box(m) {
            map!!.Show(Modifier.fillMaxSize(), ready, start, run.drawing, margin, run.problem != null, run.picked, run::tap, run::move, run::pick)
            // M2: the site and the photo's date at the top, the picture's credit at the bottom, always on solid panels.
            MapPanel(Modifier.align(Alignment.TopStart).padding(12.dp)) {
                Text(label, style = MaterialTheme.typography.titleMedium, color = Look.Ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                ready.map.photoDay?.let { Text("Photo from ${Format.date(it)}", style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold, color = Look.Ink) }
                if (ready.fromCopy) Text("No signal: the map saved on this phone.", style = MaterialTheme.typography.bodySmall, color = Look.Ink)
            }
            MapPanel(Modifier.align(Alignment.BottomStart).fillMaxWidth().padding(12.dp)) {
                var sources by remember { mutableStateOf(false) }
                Text(ready.map.credit, style = MaterialTheme.typography.bodySmall, color = Look.Ink)
                if (sources) Text(MAP_SOURCES, style = MaterialTheme.typography.bodySmall, color = Look.Ink)
                TextButton({ sources = !sources }, Modifier.heightIn(min = 48.dp)) {
                    Text("Map data", style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Bold, color = Look.Accent, textDecoration = TextDecoration.Underline)
                }
            }
        }
    }
    val steps: @Composable ColumnScope.() -> Unit = {
        Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        DrawSteps(run, true, got, mayDecide, approveSigned, activity, onWalk, onBack, remove)
    }
    if (wide) {
        Row(Modifier.fillMaxSize()) {
            Column(Modifier.weight(0.4f).fillMaxHeight().imePadding().padding(Look.Gap)) {
                TopBar(onBack = leave)
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp), content = steps)
            }
            mapView(Modifier.weight(0.6f).fillMaxHeight())
        }
    } else {
        // The map outside the scrolling part, so dragging the map never scrolls the page.
        Column(Modifier.fillMaxSize().imePadding()) {
            TopBar(Modifier.padding(horizontal = Look.Gap), onBack = leave)
            mapView(Modifier.weight(0.5f).fillMaxWidth())
            Column(Modifier.weight(0.5f).verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp), content = steps)
        }
    }
}

/** "Map data": where the picture comes from (M2). */
internal const val MAP_SOURCES = "Picture: Copernicus Sentinel-2, made into one file per site by the company system."

/** A solid panel over the map photo (M2): never text straight on the picture. */
@Composable
private fun MapPanel(modifier: Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(modifier, shape = RoundedCornerShape(16.dp), color = Look.Surface, border = BorderStroke(Look.LineWidth, Look.Line)) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(4.dp), content = content)
    }
}

/** The extra room shown around a drawn line when the server sends no margin (the plan's 30-50 m). */
internal const val DRAW_BAND_M = 40.0

@Composable
private fun DrawSteps(run: DrawRun, mapReady: Boolean, got: SiteMapGot?, mayDecide: Boolean, approveSigned: Boolean, activity: FragmentActivity?, onWalk: () -> Unit, onBack: () -> Unit, onRemoveMap: (() -> Unit)?) {
    run.done?.let {
        Notice(StatusKind.OK, it)
        Status(StatusKind.INFO, DrawnFence.CONFIRM_ON_SITE)
        MainButton("Back", onBack)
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
        run.check == DrawRun.Check.READING -> return Status(StatusKind.WAIT, "Checking whether the company system takes a drawn fence.")
        run.check == DrawRun.Check.NO_ANSWER || got == SiteMapGot.NoAnswer -> {
            Status(StatusKind.NONE, "No answer yet. The app asks again by itself.")
            OutlineButton("Walk the edge instead", onWalk)
            return
        }
        got == null -> return Status(StatusKind.WAIT, "Getting the site map.")
    }
    run.told?.let { Notice(StatusKind.WARN, it) }
    val drawing = run.drawing
    if (run.sending) {
        Status(if (run.failing) StatusKind.NONE else StatusKind.WAIT, if (run.failing) "No answer yet. The fence is kept on this phone and is sent by itself." else "Signed. Sending the fence.")
        return
    }
    Text(DRAW_HOW, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    Text(DrawnFence.ROUGH, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    DrawnFence.marginWords(run.limits)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    Text("Corners: ${drawing.corners.size}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    if (drawing.corners.size >= 3) Text("Area: ${FenceShape.areaWords(drawing.areaM2)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    run.problem?.let { Notice(StatusKind.BAD, it) }
    if (!drawing.closed) {
        if (drawing.corners.size < 3) Text("A fence needs at least 3 corners before it can be closed.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        run.picked?.let { i -> OutlineButton("Delete corner ${i + 1}", { run.remove(i) }, danger = true) }
        MainButton("Close the shape", run::close, enabled = drawing.corners.size >= 3)
        if (drawing.canUndo) OutlineButton("Undo", run::undo)
        if (drawing.corners.isNotEmpty()) OutlineButton("Clear", run::clear)
        OutlineButton("Walk the edge instead", onWalk)
        onRemoveMap?.let { OutlineButton("Remove the saved map from this phone", it) }
        return
    }
    Status(StatusKind.OK, "The shape is closed.")
    Field("Name of the zone", run.name, { run.name = it.take(Zones.LABEL_MAX + 10) })
    if (mayDecide) ReasonField(run.reason, { run.reason = Presence.limit(it) }, Zones.REASON_OPTIONAL)
    else Text(Zones.WAITS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    Text(DrawnFence.CONFIRM_ON_SITE, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    if (run.busy) Status(StatusKind.WAIT, "Sending.")
    else {
        MainButton("Save with your fingerprint", { run.signAndSend(activity, mayDecide && approveSigned) }, enabled = Zones.label(run.name).isNotEmpty() && !run.keyAsking)
        OutlineButton("Change the shape", run::undo)
    }
}
