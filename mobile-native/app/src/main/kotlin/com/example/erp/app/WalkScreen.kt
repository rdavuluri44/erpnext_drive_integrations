package com.example.erp.app

import android.hardware.GeomagneticField
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import androidx.activity.compose.LocalActivity
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.input.KeyboardType
import androidx.fragment.app.FragmentActivity
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.BoundaryWalk
import com.example.erp.core.BoundaryWalk.Next
import com.example.erp.core.DrawnFence
import com.example.erp.core.FenceShape
import com.example.erp.core.Format
import com.example.erp.core.Grant
import com.example.erp.core.PlaceRead
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import com.example.erp.core.ZoneApproval
import com.example.erp.core.Zones
import java.time.LocalDateTime
import java.util.UUID
import kotlin.coroutines.resume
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
 * The site boundary walk and the zone walk against the server (P177, S5; P215, S8; b91, cleanup 3.56 a). The rules of
 * what is sent next are core `BoundaryWalk` (W1-W25); this only calls the server and keeps the walk on the phone.
 * [reader] for `bootstrap` and `boundary` (GET), [writer] for the steps through the one [Saver] with its trace. The
 * walk's calls take no request ID: `seq` makes `add_points` safe to send again, `start` names an open walk, and a
 * close is never done twice (BoundaryWalk). [user] is the sign-in ID the close signs; [grants] the open invitations
 * of `bootstrap` `granted`; [load] and [save] the one walk kept sealed in the safe (null: removed), so a walk goes on
 * after the app was stopped; [sign] the app key's signature of the walk (one fingerprint).
 */
class ServerWalk(
    private val reader: Transport,
    private val writer: Transport,
    private val tracer: Tracer,
    val user: () -> String?,
    val grants: () -> List<Grant.SiteBoundary>,
    private val load: () -> String?,
    private val save: (String?) -> Boolean,
    val sign: (FragmentActivity?, String, (KeyOutcome<ByteArray>) -> Unit) -> Unit,
    // b144: the fence drawn on the map: its own fingerprint question with the same key, and its signed proposals kept
    // sealed in the safe ([DRAWN]), one per request ID, until the server answered.
    val signDrawn: (FragmentActivity?, String, (KeyOutcome<ByteArray>) -> Unit) -> Unit = sign,
    private val loadDrawn: () -> String? = { null },
    private val saveDrawn: (String?) -> Boolean = { true },
    // Whether a sealed copy of the drawn fences is on the phone at all: with [loadDrawn] null it is locked or unreadable
    // now, never "nothing kept" (the Opus review of fd78b039, 3).
    private val drawnStored: () -> Boolean = { false },
    // Whether the app is open now ([Session.isOpen]): a sealed copy that cannot be read while it is open is damaged.
    private val sessionOpen: () -> Boolean = { true },
    // b144: where the draw page gets the site's map file (sealed on the phone); null: no map.
    val siteMaps: SiteMapSource? = null,
    // P298 (Opus review of 00ba1dffb, 1): the sender of one recovery pass, bound to the sign-in the pass began under, so a
    // fence never goes under the next one; null: nobody is signed in, nothing is sent.
    private val drawnWriter: () -> Transport? = { writer },
    // The same review: held over every read and change of the kept fences. The app gives the lock the sign-out's wipe
    // takes ([Account]), so no sign-out's wipe fits between a read and its write.
    private val drawnLock: Any = Any(),
    // #225: one fingerprint for a new zone and its approval: whether it is a drawing (else a walk), what the question
    // says (core ZoneApproval.question), the document. Not wired: nothing is signed.
    val signApproval: (FragmentActivity?, Boolean, String, String, (KeyOutcome<ByteArray>) -> Unit) -> Unit = { _, _, _, _, done -> done(KeyOutcome.Trouble("This screen cannot ask for the fingerprint.")) },
    // The server's clock less the phone's, as every signed decision carries it; null: not known.
    val clockOffsetS: () -> Long? = { null },
) {
    /** One step, traced; the server's own reply, for the rules. */
    fun post(label: String, method: String, args: Map<String, String?>, id: String = UUID.randomUUID().toString(), by: Transport = writer): Reply {
        var reply: Reply? = null
        Saver(tracer, Transport { m, a, i -> by.call(m, a, i).also { reply = it } }).save(id, label, method, args)
        return reply ?: Reply.NoConnection("not sent")
    }

    fun read(method: String, args: Map<String, String?>): Reply = reader.call(method, args, UUID.randomUUID().toString())

    /**
     * b91 review 1: whether this server records a zone walk (S8: `start` and `close` take `zone`). Null when `bootstrap`
     * could not be read: no zone walk is offered then. Elsewhere Frappe drops `zone` and the walk would replace the edge.
     */
    fun zoneWalks(): Boolean? = (read(ServerAttendance.BOOTSTRAP, emptyMap()) as? Reply.Answer)?.takeIf { it.status in 200..299 }?.let { Zones.zonesServer(it.fields["contract"]) }

    /**
     * P302 (W27): the longest typed distances to a corner when this server records corners and the admin's switch is on;
     * null (also when `bootstrap` could not be read): only the walk is offered.
     */
    fun cornerWay(): BoundaryWalk.CornerLimits? = (read(ServerAttendance.BOOTSTRAP, emptyMap()) as? Reply.Answer)?.takeIf { it.status in 200..299 }?.let { answer ->
        val settings = (ServerAttendance.nested(answer.fields["settings"]) as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value }
        BoundaryWalk.cornerWay(answer.fields["contract"], AppSettings.parse(settings ?: emptyMap()).settings)
    }

    /**
     * b144 (F10): the server's limits for a fence drawn on the map (`bootstrap` `drawn_zones`, server piece P298) with
     * the reply they came in: limits null with a good reply means this server takes no drawn fence.
     */
    fun drawnZones(): Pair<Reply, FenceShape.Limits?> = read(ServerAttendance.BOOTSTRAP, emptyMap()).let { reply ->
        reply to (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.let { DrawnFence.limits(ServerAttendance.nested(it.fields["drawn_zones"])) }
    }

    /** P298 (F22): [site]'s saved point in the start answer [drawnZones] read; nothing more is asked for it. */
    fun savedPoint(start: Reply, site: String): DrawnFence.SavedPoint? =
        (start as? Reply.Answer)?.let { DrawnFence.saved(mapOf("check_in_sites" to ServerAttendance.nested(it.fields["check_in_sites"])), site) }

    /**
     * P298 (M1 of the Opus review): the signed fences waiting for an answer, one per request ID, never written over:
     * `{<request_id>: {site, name, reason, args, corners, refused?}}`, from one read (the Opus review of 6e5997a0, 2).
     * [DrawnStore.Locked]: a sealed copy is there and the app is locked, so nothing may change it. [DrawnStore.Damaged]: it
     * is there, the app is open, and it still cannot be read (the page says [DrawnFence.SAVED_NOT_KNOWN], then clears it).
     */
    fun drawnKept(): DrawnStore = synchronized(drawnLock) {
        val openBefore = sessionOpen()
        val text = loadDrawn()
        val got = when {
            text != null -> try {
                DrawnStore.Kept(JSONObject(text).let { all -> all.keys().asSequence().associateWith { all.getJSONObject(it) } })
            } catch (e: JSONException) {
                DrawnStore.Damaged
            }
            !drawnStored() -> DrawnStore.Kept(emptyMap())
            !openBefore || !sessionOpen() -> DrawnStore.Locked
            else -> DrawnStore.Damaged
        }
        if (got is DrawnStore.Kept) counted(got.all)
        got
    }

    private fun counted(all: Map<String, JSONObject>) {
        DrawnWaiting.count = all.values.count { !it.has("refused") }
    }

    /** Adds or changes one entry; false when the phone could not keep it (locked, or the kept copy is damaged). */
    fun keepDrawn(id: String, entry: JSONObject): Boolean = synchronized(drawnLock) {
        val all = (drawnKept() as? DrawnStore.Kept)?.all?.plus(id to entry) ?: return false
        saveDrawn(JSONObject(all).toString()).also { if (it) counted(all) }
    }

    /**
     * A refusal's words kept with its fence, for the draw page. Only while that fence is still kept: an answer that comes
     * after a sign-out never puts it back, also not into the next person's safe (Opus review of 00ba1dffb, 1).
     */
    private fun refused(id: String, sentence: String) {
        synchronized(drawnLock) { stillKept(id)?.let { keepDrawn(id, it.put("refused", sentence)) } }
    }

    private fun stillKept(id: String): JSONObject? = (drawnKept() as? DrawnStore.Kept)?.all?.get(id)

    /** Takes one entry off ([id] null: all, only for a damaged copy); a locked copy is never written or removed. */
    fun dropDrawn(id: String?) {
        synchronized(drawnLock) {
            when (val got = drawnKept()) {
                is DrawnStore.Kept -> {
                    val left = if (id == null) emptyMap() else got.all - id
                    if (saveDrawn(left.takeIf { it.isNotEmpty() }?.let { JSONObject(it).toString() })) counted(left)
                }
                DrawnStore.Damaged -> if (id == null && saveDrawn(null)) DrawnWaiting.count = 0
                DrawnStore.Locked -> Unit
            }
        }
    }

    private val drawnSending = java.util.concurrent.atomic.AtomicBoolean(false)

    /**
     * M1: every waiting fence goes again by itself (the app's recovery pass, MainActivity), with its own request ID, so
     * the server keeps it once. A refusal is kept with its words for the draw page; no answer stops this pass, and so
     * does the end of the sign-in it began under. Blocks: call it off the main thread. True while a fence still waits.
     */
    fun sendDrawn(): Boolean {
        if (!drawnSending.compareAndSet(false, true)) return DrawnWaiting.count > 0
        try {
            // Before the fences are read: read after a change of person, this sender would be the next one's.
            val by = drawnWriter() ?: return DrawnWaiting.count > 0
            for ((id, entry) in (drawnKept() as? DrawnStore.Kept)?.all.orEmpty()) {
                if (entry.has("refused")) continue
                if (stillKept(id) == null) break // signed out meanwhile, or the app is locked
                val args = try {
                    entry.getJSONObject("args").let { a -> a.keys().asSequence().associateWith { a.getString(it) } }
                } catch (e: JSONException) {
                    // A kept entry that cannot be read is never sent and never crashes the app: the draw page says so.
                    refused(id, DrawnFence.SAVED_NOT_KNOWN)
                    continue
                }
                val reply = proposed(args, by)
                if (signedOutAnswer(reply)) break
                when (val sent = DrawnFence.afterPropose(reply)) {
                    DrawnFence.Sent.Again -> break
                    is DrawnFence.Sent.Done -> dropDrawn(id)
                    is DrawnFence.Sent.Refused -> refused(id, sent.sentence)
                }
            }
        } finally {
            drawnSending.set(false)
        }
        return DrawnWaiting.count > 0
    }

    /**
     * The one way a drawn fence is sent (the Opus review of fd78b039, 1 and 2): its tracking ID is its `request_id`, so
     * the server's `X-Request-ID` check takes it; null while the recovery pass or the page is already sending one. Bound to
     * the sign-in as [sendDrawn]'s: after the erase (P370) nothing goes, also with the pair still held (`no_access`).
     * It is still the page's own save, so it ends before the pages follow a changed access (P396, [OPEN_WORK]); a bound sender
     * does not count by itself ([Account]).
     */
    fun proposeDrawn(args: Map<String, String?>): Reply? {
        if (!drawnSending.compareAndSet(false, true)) return null
        OPEN_WORK.begin()
        try {
            return proposed(args, drawnWriter() ?: return Reply.Answer(401))
        } finally {
            OPEN_WORK.end()
            drawnSending.set(false)
        }
    }

    private val TRACKING = Regex("[A-Za-z0-9_-]{16,80}")

    private fun proposed(args: Map<String, String?>, by: Transport): Reply =
        // A kept ID that is not one (never made by this app) gets a fresh tracking ID: the server refuses it in words.
        post("Propose a drawn zone", DrawnFence.PROPOSE, args, args["request_id"]?.takeIf { TRACKING.matches(it) } ?: UUID.randomUUID().toString(), by)

    fun kept(): String? = load()

    fun keep(text: String?): Boolean = save(text)

    companion object {
        /** The name of the kept walk in the safe (wiped with it: sign-out, another person, a key erase). */
        const val KEPT = "walk"

        /** b144, P298: the signed drawn fences waiting for their answers, in the safe (wiped with it). */
        const val DRAWN = "drawn-fence"

        /**
         * P298, P370: the kept drawn fences ([text], as [Safe.read]) as the sign-out question says them: each that was not
         * sent yet by its name, what cannot be read said once, and apart from them how many the server refused.
         */
        internal fun drawnWords(text: String?): Pair<List<String>, Int> {
            val all = try {
                text?.let(::JSONObject)?.let { kept -> kept.keys().asSequence().map { kept.optJSONObject(it) }.toList() }.orEmpty()
            } catch (e: JSONException) {
                return listOf(DRAWN_UNREADABLE) to 0
            }
            // [DrawnFence.SAVED_NOT_KNOWN] is no refusal of the server: [sendDrawn] keeps it with an entry it could not read.
            val (refused, waiting) = all.partition { it != null && it.optString("refused", DrawnFence.SAVED_NOT_KNOWN) != DrawnFence.SAVED_NOT_KNOWN }
            val named = waiting.map { entry ->
                try {
                    val args = entry?.getJSONObject("args") ?: return@map null
                    args.keys().forEach { args.getString(it) }
                    "Fence drawn on the map: ${entry.getString("name")}"
                } catch (e: JSONException) {
                    null
                }
            }
            return named.filterNotNull() + listOfNotNull(DRAWN_UNREADABLE.takeIf { null in named }) to refused.size
        }

        /** P370: how many drawn fences the erase counts as unsent ([drawnWords]: never a refused one); one that cannot be read: no number is claimed. */
        internal fun drawnUnsent(text: String?): Int = drawnWords(text).first.let { if (DRAWN_UNREADABLE in it) com.example.erp.core.Outbox.UNCOUNTED else it.size }

        private const val DRAWN_UNREADABLE = "Fences drawn on the map that cannot be read"

        /** P370: the kept walk ([text], as [Safe.read]) as the sign-out question names it; null: none, or nothing recorded yet. */
        internal fun keptWords(text: String?): String? = try {
            text?.let(::JSONObject)?.let { walk ->
                val signed = !walk.isNull("signed")
                "Site walk of ${walk.getString("label")}, ${if (signed) "signed" else "not finished"}".takeIf { signed || walk.getJSONArray("points").length() > 0 }
            }
        } catch (e: JSONException) {
            "A site walk that cannot be read"
        }
    }
}

/** #225: these two refusals of the key-phone rule come as 401 (Frappe's AuthenticationError), yet the person is signed in. */
private val NOT_SIGNED_OUT = setOf("key_suspended", "away_today")

/** A drawn fence's answer that means signed out: the fence is kept for the next sign-in. */
internal fun signedOutAnswer(reply: Reply): Boolean =
    reply is Reply.Answer && ((reply.status == 401 && reply.fields["code"] !in NOT_SIGNED_OUT) || reply.status in 300..399)

/** #225: the title of the one fingerprint question for a new zone and its approval. */
internal const val SIGN_APPROVE = "Sign and approve the zone"

/** The fingerprint question of the walk's close (N16). */
internal const val SIGN_WALK = "Sign the walk"

internal const val WALK_NO_KEY = "This phone holds no sign-in key for you, so the walk cannot be signed. Ask your admin for a new key."
internal const val WALK_NOT_SIGNED = "Not signed. The walk is kept; sign again to save it."
internal const val WALK_NOT_KEPT = "This phone could not keep the walk. Keep this page open until the walk is saved."
internal const val WALK_NO_USER = "The app does not know who is signed in, so the walk cannot be signed. Sign in again."
internal const val WALK_UNREADABLE = "A walk saved on this phone cannot be read, so it cannot go on or be sent. To start a new walk, first remove the old one from this phone."
internal const val WALK_REMOVED = "The walk was removed from this phone."
internal const val WALK_ALREADY_ENDED = "This walk had already ended on the company system, so there was nothing to cancel. Open the walk again to see whether a walk can be started."
internal const val WALK_OPEN_HERE = "A walk is still open at this site. If it is yours, cancel it and walk again."
/** Alone for a walk kept from before: calls of it may have been sent, so "nothing was sent" is not said of it. */
internal const val WALK_NO_ZONES_YET = "This company system cannot record a zone by walking yet."
internal const val WALK_NO_ZONES = "$WALK_NO_ZONES_YET Nothing was sent."
internal const val WALK_NEW = "The walk kept on this phone had been ended by the company system, so a new walk is started."

/** Between two readings of the place while recording (each reading takes a fresh fix, up to 20 s). */
private const val READ_GAP_MS = 2_000L

/**
 * One walk at a site, at most one kept on the phone. Every answer goes through the rules of core `BoundaryWalk`; a lost
 * or busy answer waits for the app's recovery pass ([retry]) and is sent again by itself (MD, 9 Dec: no human retry).
 * Compose state, changed on the main thread only.
 */
internal class WalkRun(private val server: ServerWalk, private val scope: CoroutineScope, val site: String, val label: String, val zoneWalk: Boolean) {
    var zone by mutableStateOf<String?>(null)

    /** W26 (b92): a zone walk's optional reason, kept with the walk so a close sent again carries the same one. */
    var reason by mutableStateOf("")
    var points by mutableStateOf<List<BoundaryWalk.Point>>(emptyList())
        private set
    var kept by mutableIntStateOf(0)
        private set
    var next by mutableStateOf<Next?>(null)
        private set
    var started by mutableStateOf(false)
        private set
    var busy by mutableStateOf(false)
        private set
    var failing by mutableStateOf(false)
        private set
    var finishing by mutableStateOf(false)
    var note by mutableStateOf<Pair<StatusKind, String>?>(null)
        private set
    var told by mutableStateOf<String?>(null)

    /** b97: the close's key question is open (this page's): a page left closes it (FingerprintQuestion). */
    var keyAsking by mutableStateOf(false)
        private set
    var limits = BoundaryWalk.DEFAULT_LIMITS
        private set

    /** The kept walk of another site, by its label, when one is kept; this site then cannot be walked. */
    var otherSite by mutableStateOf<String?>(null)
        private set
    var signedClose by mutableStateOf(false)
        private set

    /** P302: the corners are tapped (a point only on "This is a corner"), not walked; chosen before the start, kept. */
    var corners by mutableStateOf(false)

    /**
     * P302 (W32): the corners refused by the server, by walking number and what to say, to record again in their places
     * (taken off the phone); nothing is sent while one is left, so the server keeps the corners in walking order.
     */
    var redo by mutableStateOf<List<Pair<Int, String>>>(emptyList())

    /** W34: the server's own fewest corners stood on, once a close was refused for it (the admin may have raised it meanwhile). */
    var leastStood by mutableStateOf(0)
        private set

    /** P302: a corner tap waits for the phone's place. */
    var reading by mutableStateOf(false)
        private set

    /** Follow-up 2: the kept walk cannot go on here (no zone walks on this server, or P370: it cannot be read): it may be removed from the phone. */
    var removable by mutableStateOf(false)
        private set

    private var session: String? = null

    /** The walk the held points were sent under (null: none sent yet, a fresh walk). */
    private var heldSession: String? = null
    private var seq: Boolean? = null

    /** A walk was kept when the page opened: calls of it may have been sent. */
    private var resumed = false
    private var closing: Pair<String, String>? = null

    /**
     * Z14 (#225): the name and the reason a kept signature approves, read from what was signed (null: a plain walk), so
     * every send carries exactly these, also after the app was stopped and whatever the fields hold by then.
     */
    private val approved: Pair<String, String>?
        get() = closing?.let { (signed, _) ->
            try {
                JSONObject(String(java.util.Base64.getUrlDecoder().decode(signed), Charsets.UTF_8)).let { if (it.has("signed_at")) it.getString("label") to it.getString("reason") else null }
            } catch (e: JSONException) {
                null
            } catch (e: IllegalArgumentException) {
                null
            }
        }

    /** Z14: a new name (W20) needs a new fingerprint: the last one approved the zone under its old name, or none is held. */
    val signsNewName: Boolean get() = closing == null || approved != null
    private var how = BoundaryWalk.CloseSend.FIRST
    private var again: (() -> Unit)? = null

    init {
        restore()
    }

    /** Recording while the walk is on and not finished, until the server's point limit. */
    val recording: Boolean
        get() = started && !finishing && points.size < limits.maxPoints && when (next) {
            is Next.Stop, is Next.Done, is Next.AskCancel, is Next.NewName -> false
            else -> true
        }

    /** Points every few metres by themselves: a walk, not the corners. */
    val walking: Boolean get() = recording && !corners

    /** Every held point is kept by the server. */
    val allSent: Boolean get() = session != null && kept >= points.size

    fun begin() {
        if (busy || otherSite != null) return
        if (zoneWalk && zone.isNullOrBlank()) return
        started = true
        told = null
        next = null
        keep()
        val open = heldSession
        // b91 review 4 (W18, W21): a walk already signed may have been saved while the app was stopped: settled first,
        // never by a new `start` (which would open a stray walk or call a saved one "ended").
        if (closing != null && open != null) {
            session = open
            kept = points.size
            if (zoneWalk) settleZoneClose(open) else go(Next.CheckClose(open))
            return
        }
        start()
    }

    /** b91 recheck B: a kept zone close goes again only where the walk takes `zone`; otherwise nothing is sent. */
    private fun settleZoneClose(open: String) {
        call({ server.read(ServerAttendance.BOOTSTRAP, emptyMap()) }) { reply ->
            when {
                lost(reply) -> answered(reply, Next.Again) { settleZoneClose(open) }
                // Follow-up 1: signed out is said as such, never as "no zones here".
                signedOut(reply) != null -> go(signedOut(reply)!!)
                (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields?.get("contract")?.let(Zones::zonesServer) == true ->
                    go(Next.CloseAgain(open, BoundaryWalk.CloseSend.UNCHECKED))
                else -> {
                    removable = true
                    go(Next.Stop(WALK_NO_ZONES_YET))
                }
            }
        }
    }

    /** The open walk on the server, for a cancel offered beside a refusal. */
    val openWalk: String? get() = session ?: heldSession

    /** The app's recovery pass: what waits for an answer goes again. */
    fun retry() {
        if (!failing || busy) return
        failing = false
        again?.invoke()
    }

    /** One reading of the phone's place (W22). */
    fun heard(read: PlaceRead) {
        if (!recording) return
        val fix = read as? PlaceRead.Fix ?: return run { note = StatusKind.WARN to (read as PlaceRead.Missing).why.line }
        when (val heard = BoundaryWalk.take(fix.latitude, fix.longitude, fix.accuracyM, fix.mock, Attendance.serverTime(fix.at, 0), points.lastOrNull(), limits)) {
            is BoundaryWalk.Heard.Left -> note = StatusKind.WARN to heard.sentence
            BoundaryWalk.Heard.Near -> note = StatusKind.OK to "Place found, within ${fix.accuracyM.toInt()} m. Keep moving along the edge."
            is BoundaryWalk.Heard.Kept -> {
                add(heard.point)
                note = StatusKind.OK to "Point ${points.size} recorded, within ${heard.point.accuracyM.toInt()} m."
            }
        }
    }

    /** P302: a "This is a corner" tap is reading the phone's place; [corner] gets it. */
    fun tapping(): Boolean {
        if (!recording || !corners || reading) return false
        reading = true
        return true
    }

    /**
     * P302 (W28, W29): the place read for a corner tap; with [offsetM] a corner typed from this spot, its direction from
     * [bearingAt] at the place read (the compass needs the place's declination). True when the corner was kept.
     */
    fun corner(read: PlaceRead, offsetM: Double? = null, by: String? = null, bearingAt: ((Double, Double) -> Double)? = null): Boolean {
        reading = false
        if (!recording || !corners) return false
        val fix = read as? PlaceRead.Fix ?: return false.also { note = StatusKind.WARN to (read as PlaceRead.Missing).why.line }
        val bearing = if (offsetM != null) bearingAt?.invoke(fix.latitude, fix.longitude) ?: return false else null
        // W32: a corner recorded again goes in its place; the one before it is the last for the 5 m rule.
        val at = redo.firstOrNull()?.first?.minus(1)?.coerceAtMost(points.size) ?: points.size
        return when (val heard = BoundaryWalk.tapCorner(fix.latitude, fix.longitude, fix.accuracyM, fix.mock, Attendance.serverTime(fix.at, 0), points.getOrNull(at - 1), limits, offsetM, bearing, by)) {
            is BoundaryWalk.Heard.Kept -> {
                add(heard.point)
                note = StatusKind.OK to BoundaryWalk.cornerKept(at + 1, heard.point)
                true
            }
            is BoundaryWalk.Heard.Left -> false.also { note = StatusKind.WARN to heard.sentence }
            BoundaryWalk.Heard.Near -> false
        }
    }

    private fun add(point: BoundaryWalk.Point) {
        val place = redo.firstOrNull()?.first
        if (place != null) {
            val at = (place - 1).coerceAtMost(points.size)
            points = points.take(at) + point + points.drop(at)
            redo = redo.drop(1)
        } else {
            points = points + point
        }
        keep()
        if (redo.isEmpty() && !busy && !failing && session != null && (next is Next.Close || next is Next.WaitForPoints || next is Next.Redo)) send(kept + 1)
    }

    /** Finish: once every point is sent, the walk waits for the fingerprint ([signAndClose]). */
    fun finish() {
        if (points.size >= 3 && redo.isEmpty()) finishing = true
    }

    /**
     * One fingerprint for the walk; [approves] (Z14): with a reason, a new zone's approval too. The name, the reason and
     * the time are taken once, before the question: a field changed while it is open changes nothing.
     */
    fun signAndClose(activity: FragmentActivity?, approves: Boolean = false) {
        val s = session ?: return
        if (busy || !allSent || closing != null) return
        // W26: a reason typed too short is said before the fingerprint, and nothing is signed or sent.
        val why = reason.trim()
        if (zoneWalk) Zones.optionalReasonProblem(why)?.let { told = it; return }
        val user = server.user() ?: return run { told = WALK_NO_USER }
        told = null
        val name = zone
        val approval = if (approves && zoneWalk && name != null && why.isNotEmpty()) ZoneApproval(name, why, System.currentTimeMillis(), java.time.ZoneId.systemDefault(), server.clockOffsetS()) else null
        val signed = BoundaryWalk.signed(user, site, s, points, Attendance.serverTime(LocalDateTime.now(), 0), approval)
        keyAsking = true
        val answered: (KeyOutcome<ByteArray>) -> Unit = { outcome ->
            keyAsking = false
            when (outcome) {
                is KeyOutcome.Done -> {
                    closing = signed to java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(outcome.value)
                    signedClose = true
                    how = BoundaryWalk.CloseSend.FIRST
                    zone = name
                    reason = why
                    keep()
                    close()
                }
                KeyOutcome.Cancelled -> told = WALK_NOT_SIGNED
                KeyOutcome.Gone -> told = WALK_NO_KEY
                // The walk's points were sent before: the question that did not open must not say "nothing was sent".
                is KeyOutcome.Trouble -> told = if (outcome.sentence == FINGERPRINT_NOT_OPENED) WALK_NOT_SIGNED else outcome.sentence
                else -> told = WALK_NOT_SIGNED
            }
        }
        if (approval == null) server.sign(activity, signed, answered)
        else server.signApproval(activity, false, approval.question(label, FenceShape.areaM2(FenceShape.kept(points.map { FenceShape.Corner(it.latitude, it.longitude) }))), signed, answered)
    }

    /**
     * W20: a new name for a zone walk kept open; the same signed close goes again with it, or ([signsNewName], Z14) the
     * old signature is dropped and the walk is signed once more with the new name and the same reason.
     */
    fun rename(name: String, activity: FragmentActivity?, approves: Boolean) {
        if (busy || keyAsking || next !is Next.NewName) return
        zone = Zones.label(name).takeIf { it.isNotEmpty() } ?: return
        if (signsNewName) {
            closing = null
            signedClose = false
            keep()
            return signAndClose(activity, approves)
        }
        keep()
        how = BoundaryWalk.CloseSend.FIRST
        close()
    }

    /** Cancel [which] (the own walk, or another's open walk the person may end, W10). Nothing open yet: only forgotten. */
    fun cancel(which: String? = session) {
        if (busy) return
        if (which == null) return done(BoundaryWalk.CANCELLED)
        call({ server.post("Cancel a walk", BoundaryWalk.CANCEL, BoundaryWalk.cancelArgs(which)) }) { reply ->
            // Follow-up 3: an answer that the walk was already closed promises nothing about walking again (on S8 someone
            // else's walk may be open); the next start or the site's lists tell.
            val ended = reply is Reply.Answer && reply.fields["code"] == "session_closed"
            answered(reply, if (ended) Next.Done(WALK_ALREADY_ENDED) else signedOut(reply) ?: BoundaryWalk.afterCancel(reply)) { cancel(which) }
        }
    }

    /** The kept walk of another site goes from this phone (its open walk on the server ends by itself, or is cancelled). */
    fun dropOther() {
        server.keep(null)
        otherSite = null
    }

    /** Follow-up 2: the kept walk of this page goes from the phone (its open walk ends by itself on the server). */
    fun dropKept() = done(WALK_REMOVED)

    // ---- The calls.

    /** One call off the main thread; [then] gets its reply on the main thread. */
    private fun call(work: () -> Reply, then: (Reply) -> Unit) {
        busy = true
        scope.launch {
            val reply = try {
                withContext(Dispatchers.IO) { work() }
            } finally {
                busy = false
            }
            then(reply)
        }
    }

    /** Signed out (401, or the sign-in service's redirect): said, the walk kept for the next sign-in. */
    private fun signedOut(reply: Reply): Next? =
        if (reply is Reply.Answer && (reply.status == 401 || reply.status in 300..399)) Next.Stop(Why.SIGNED_OUT.sentence) else null

    private fun start() {
        // A new walk (nothing held) starts without the reason of an earlier one.
        if (points.isEmpty() && heldSession == null) reason = ""
        // The server's contract first (`bootstrap`): only an S5 server takes `seq` and names an open walk.
        if (seq == null) return call({ server.read(ServerAttendance.BOOTSTRAP, emptyMap()) }) { reply ->
            if (lost(reply)) {
                answered(reply, Next.Again, ::start)
            } else {
                val contract = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields?.get("contract")
                // b91 review 1: a zone walk only where `start` takes `zone`; otherwise nothing is sent.
                signedOut(reply)?.let { return@call go(it) }
                if (zoneWalk && (contract == null || !Zones.zonesServer(contract))) {
                    removable = points.isNotEmpty() || heldSession != null
                    return@call go(Next.Stop(if (resumed) WALK_NO_ZONES_YET else WALK_NO_ZONES))
                }
                seq = contract?.let(BoundaryWalk::takesSeq) ?: false
                start()
            }
        }
        val takes = seq == true
        val held = points.size
        val sentUnder = heldSession
        call({ server.post("Start a walk", BoundaryWalk.START, BoundaryWalk.startArgs(site, zone = if (zoneWalk) zone else null, corners = corners)) }) { reply ->
            val answer = reply as? Reply.Answer
            val n = if (answer != null && answer.status in 200..299) {
                BoundaryWalk.limits(ServerAttendance.nested(answer.fields["settings"]))?.let { limits = it }
                if (sentUnder != null) {
                    // The walk these points went to is no longer open (saved, cancelled or ended): never mixed into a new one.
                    points = emptyList()
                    closing = null
                    signedClose = false
                    finishing = false
                    leastStood = 0
                    reason = ""
                    told = WALK_NEW
                } else {
                    // Points recorded before the answer came were judged by the server's defaults: now by the walk's own limit.
                    points = points.filter { it.accuracyM <= limits.accuracyM }
                }
                BoundaryWalk.afterStart(reply, takes, points.size, null)
            } else BoundaryWalk.afterStart(reply, takes, held, sentUnder).let { told ->
                // b91 review 2, recheck A: a server without `seq` names no open walk (S8 sends only the code), but the
                // phone knows the one its points went to: it may be cancelled, whoever's it is (the server decides).
                if (!takes && told is Next.Stop && told.cancel == null && sentUnder != null && answer?.fields?.get("code") == "session_open") Next.Stop(WALK_OPEN_HERE, sentUnder) else told
            }
            // W33 (Opus review): an own open walk goes on in the way it was started, whatever this phone held.
            if (n is Next.Send || n is Next.Close || n is Next.WaitForPoints) BoundaryWalk.resumedWay(reply)?.let { corners = it }
            answered(reply, signedOut(reply) ?: n, ::start)
        }
    }

    private fun send(from: Int) {
        val s = session ?: return
        val batch = points.drop(from - 1).take(BoundaryWalk.BATCH)
        if (busy || batch.isEmpty()) return
        val takes = seq == true
        call({ server.post("Send walked points", BoundaryWalk.ADD_POINTS, BoundaryWalk.addArgs(s, batch, from, takes)) }) { reply ->
            answered(reply, signedOut(reply) ?: BoundaryWalk.afterAdd(reply, takes, s, from, batch.size, points.size)) { send(from) }
        }
    }

    private fun close() {
        val s = session ?: return
        val (signed, signature) = closing ?: return
        if (busy) return
        val sentAs = how
        val (name, why) = approved ?: (zone to reason)
        call({ server.post("Save a walk", BoundaryWalk.CLOSE, BoundaryWalk.closeArgs(s, signed, signature, zone = if (zoneWalk) name else null, reason = why)) }) { reply ->
            val n = BoundaryWalk.afterClose(reply, s, sentAs, zoneWalk, corners)
            // b91 review 3: a refused close (a signature refusal leaves the walk open) offers to cancel it and walk again.
            // Recheck C (W19): a close sent again refused `session_closed` may have been accepted the first time: no cancel.
            // b92 follow-up: a guard refusal may come as 401 (Frappe's AuthenticationError): said by its code, not as signed
            // out; and the signed walk is never offered to be thrown away for it (the walk stays open on the server).
            val guarded = zoneWalk && reply is Reply.Answer && reply.fields["code"] in Zones.GUARD
            val mayCancel = !guarded && reply is Reply.Answer && reply.status in 400..499 && !(reply.fields["code"] == "session_closed" && sentAs != BoundaryWalk.CloseSend.FIRST)
            answered(reply, (if (guarded) null else signedOut(reply)) ?: if (n is Next.Stop && n.cancel == null && mayCancel) n.copy(cancel = s) else n, ::close)
        }
    }

    private fun check() {
        val s = session ?: return
        call({ server.read(BoundaryWalk.BOUNDARY, BoundaryWalk.boundaryArgs(site)) }) { reply ->
            val history = (reply as? Reply.Answer)?.let { ServerAttendance.nested(it.fields["history"]) }
            answered(reply, signedOut(reply) ?: BoundaryWalk.afterCheck(reply, history, s), ::check)
        }
    }

    /** W7, W8: a lost answer (no connection, a server failure) or `busy`. */
    private fun lost(reply: Reply): Boolean =
        reply is Reply.NoConnection || (reply is Reply.Answer && (reply.status in 500..599 || reply.fields["code"] == "busy"))

    /**
     * A lost answer the rules go on from (W8, W18: never a [Next.Stop], as on an older server) and `busy` wait for the
     * recovery pass, then [retryWith] (or what [go] puts in its place) goes again by itself.
     */
    private fun answered(reply: Reply, n: Next, retryWith: () -> Unit) {
        if (n == Next.Again || (lost(reply) && n !is Next.Stop)) {
            failing = true
            again = retryWith
        }
        go(n)
    }

    private fun go(n: Next) {
        next = n
        when (n) {
            is Next.Send -> {
                opened(n.session, n.from - 1)
                if (failing) again = { send(n.from) } else send(n.from)
            }
            is Next.Close -> {
                opened(n.session, points.size)
                if (closing != null) {
                    if (failing) again = ::close else close()
                }
            }
            is Next.WaitForPoints -> opened(n.session, 0)
            is Next.Redo -> {
                // W32: the refused corners off the phone (none of them is kept by the server), the rest kept.
                val numbers = n.redo.map { it.first }.toSet()
                points = points.filterIndexed { i, _ -> (i + 1) !in numbers }
                redo = n.redo
                note = null
                opened(n.session, n.count)
            }
            is Next.MoreCorners -> {
                // W34: the signature covered too few corners stood on; tap more, then sign again.
                closing = null
                signedClose = false
                finishing = false
                leastStood = maxOf(leastStood, n.least)
                note = StatusKind.WARN to n.sentence
                go(Next.Close(n.session))
            }
            is Next.CheckClose -> if (failing) again = ::check else check()
            is Next.CloseAgain -> {
                how = n.how
                if (failing) again = ::close else close()
            }
            is Next.Done -> done(n.sentence)
            is Next.NewName -> {
                finishing = true
                keep()
            }
            Next.Again, is Next.Stop, is Next.AskCancel -> Unit
        }
    }

    private fun opened(s: String, count: Int) {
        session = s
        heldSession = s
        kept = count
        keep()
    }

    private fun done(sentence: String) {
        next = Next.Done(sentence)
        reason = ""
        server.keep(null)
        points = emptyList()
        session = null
        heldSession = null
        closing = null
        signedClose = false
        started = false
        finishing = false
        failing = false
        corners = false
        redo = emptyList()
        leastStood = 0
        kept = 0
    }

    // ---- The walk kept on the phone (sealed in the safe; read strictly, a damaged copy is asked about).

    private fun keep() {
        val json = JSONObject().put("site", site).put("label", label).put("zone_walk", zoneWalk).put("zone", zone ?: JSONObject.NULL).put("reason", reason)
            .put("session", heldSession ?: JSONObject.NULL).put("accuracy_m", limits.accuracyM).put("max_points", limits.maxPoints).put("corners", corners)
            .put("points", JSONArray(points.map { p -> JSONArray().put(p.latitude).put(p.longitude).put(p.accuracyM).put(p.capturedAt).also { if (p.typed) it.put(p.offsetM).put(p.bearing).put(p.by) } }))
            .put("redo", JSONArray(redo.map { (n, words) -> JSONArray().put(n).put(words) }))
            .put("signed", closing?.first ?: JSONObject.NULL).put("signature", closing?.second ?: JSONObject.NULL)
        if (!server.keep(json.toString())) told = WALK_NOT_KEPT
    }

    private fun restore() {
        val text = server.kept() ?: return
        resumed = true
        try {
            val json = JSONObject(text)
            if (json.getString("site") != site) {
                otherSite = json.getString("label")
                return
            }
            // A walk of the other kind at this site is the one kept: it goes on as that kind.
            if (json.getBoolean("zone_walk") != zoneWalk) {
                otherSite = json.getString("label") + if (json.getBoolean("zone_walk")) " (a new zone)" else " (the edge)"
                return
            }
            val rows = json.getJSONArray("points")
            points = (0 until rows.length()).map { i ->
                val row = rows.getJSONArray(i)
                // P302: a typed corner's row carries its distance and direction too.
                if (row.length() > 6) BoundaryWalk.Point(row.getDouble(0), row.getDouble(1), row.getDouble(2), row.getString(3), row.getDouble(4), row.getDouble(5), row.getString(6))
                else BoundaryWalk.Point(row.getDouble(0), row.getDouble(1), row.getDouble(2), row.getString(3))
            }
            corners = json.optBoolean("corners", false)
            redo = json.optJSONArray("redo")?.let { rows -> (0 until rows.length()).map { rows.getJSONArray(it).let { r -> r.getInt(0) to r.getString(1) } } } ?: emptyList()
            zone = json.optString("zone").takeIf { !json.isNull("zone") && it.isNotEmpty() }
            reason = json.optString("reason")
            heldSession = json.optString("session").takeIf { !json.isNull("session") && it.isNotEmpty() }
            limits = BoundaryWalk.Limits(json.getDouble("accuracy_m"), json.getInt("max_points"))
            val signed = json.optString("signed").takeIf { !json.isNull("signed") }
            val signature = json.optString("signature").takeIf { !json.isNull("signature") }
            if (signed != null && signature != null) {
                closing = signed to signature
                signedClose = true
                finishing = true
            }
        } catch (e: JSONException) {
            // Damaged: nothing kept can be sent. P370: never replaced by the next walk; the person removes it first ([dropKept]).
            points = emptyList()
            heldSession = null
            removable = true
            next = Next.Stop(WALK_UNREADABLE)
        }
    }
}

/** The invitations of `bootstrap` `granted`: each site the person was invited to walk, with its walk pages. */
@Composable
fun WalkInvitesScreen(server: ServerWalk, place: PlaceReader, onLeave: () -> Unit) {
    val grants = remember { server.grants() }
    val zones = rememberZoneWalks(server)
    var open by remember { mutableStateOf<Pair<Grant.SiteBoundary, Boolean>?>(null) }
    var drawing by remember { mutableStateOf<Grant.SiteBoundary?>(null) }
    open?.let { (grant, zoneWalk) ->
        WalkPage(server, grant.site, grant.siteLabel ?: grant.site, zoneWalk, place, onBack = { open = null })
        return
    }
    drawing?.let { grant ->
        DrawFencePage(server, grant.site, grant.siteLabel ?: grant.site, place, onWalk = { drawing = null; open = grant to zones }, onBack = { drawing = null })
        return
    }
    AdminPage(onLeave, "Walk a site") {
        Text(WALK_WHAT, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        if (grants.isEmpty()) Notice(StatusKind.INFO, "No open invitation to walk a site.")
        val now = LocalDateTime.now()
        for (grant in grants) {
            val label = grant.siteLabel ?: grant.site
            RowCard(R.drawable.ic_fact_check, label, "Invited to walk it once. Open until ${Format.dateTime(grant.expiresAt, now)}")
            OutlineButton("Walk the edge of $label", { open = grant to false })
            if (zones) OutlineButton("Walk a new zone of $label", { open = grant to true })
            if (buildFenceMap() != null) OutlineButton("Draw a new zone of $label on the map", { drawing = grant })
        }
    }
}

/** b91 review 1: whether to offer a zone walk: only once `bootstrap` names a zone server. */
@Composable
internal fun rememberZoneWalks(server: ServerWalk): Boolean {
    var zones by remember { mutableStateOf(false) }
    LaunchedEffect(server) { zones = withContext(Dispatchers.IO) { server.zoneWalks() } == true }
    return zones
}

internal const val WALK_WHAT = "Walk or ride along the edge with the walk page open. The phone adds a point every few metres when its place is exact enough, and sends the points by itself."

/**
 * One walk at [site] (b91): start (the edge, or with [zoneWalk] a new zone by its name), points recorded from the
 * phone's place while this page is open, sent in order by themselves, the walk kept on the phone so it goes on after
 * the app was stopped, finish with one fingerprint, cancel. No map (cleanup 3.56 e). [mayDecide]: the person may approve
 * the site's zones (`zones`' `may_decide`), so a zone walk asks for its optional reason (W26); others see it waits.
 * [approveSigned]: the server's `approve_signed`: with a reason, the one fingerprint approves the zone too (Z14).
 */
@Composable
internal fun WalkPage(server: ServerWalk, site: String, label: String, zoneWalk: Boolean, place: PlaceReader, mayDecide: Boolean = false, approveSigned: Boolean = false, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val activity = LocalActivity.current as? FragmentActivity
    val run = remember(site, zoneWalk) { WalkRun(server, scope, site, label, zoneWalk) }
    var name by remember { mutableStateOf(run.zone.orEmpty()) }
    var asking by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf(false) }
    val cornerMax = rememberCornerWay(server)
    // P302: a corner nobody can reach: its typed distance, and the direction picked by hand (null: the compass).
    var typing by remember { mutableStateOf(false) }
    var distance by remember { mutableStateOf("") }
    var chosen by remember { mutableStateOf<Double?>(null) }
    var choosing by remember { mutableStateOf(false) }
    val compass = rememberCompass(typing)
    // Opus review: the direction shown is the one sent: true north, with the declination of the last corner's place,
    // or (no corner yet) of one reading when the typed corner's part opens.
    var placeDeclination by remember { mutableStateOf<Double?>(null) }
    LaunchedEffect(typing, run.points.size) {
        if (!typing) return@LaunchedEffect
        val last = run.points.lastOrNull()
        placeDeclination = if (last != null) declination(last.latitude, last.longitude) else {
            val read = suspendCancellableCoroutine { going -> place.read { if (going.isActive) going.resume(it) } }
            (read as? PlaceRead.Fix)?.let { declination(it.latitude, it.longitude) }
        }
    }
    // b97: as every page that asks: a page left (also by the app itself) closes its open question.
    DisposableEffect(Unit) { onDispose { FingerprintQuestion.left(run.keyAsking) } }
    AutoRecover(run.failing && !run.busy) { run.retry() }
    if (run.recording) {
        // Recording only while this page is open (no location in the background: cleanup 3.56): the screen stays on.
        val view = LocalView.current
        DisposableEffect(view) {
            view.keepScreenOn = true
            onDispose { view.keepScreenOn = false }
        }
    }
    LaunchedEffect(run.walking) {
        while (run.walking) {
            val read = suspendCancellableCoroutine { going -> place.read { if (going.isActive) going.resume(it) } }
            run.heard(read)
            delay(READ_GAP_MS)
        }
    }
    AdminPage({ if (!run.busy) onBack() }, if (zoneWalk) "Walk a new zone: $label" else "Walk the edge: $label") {
        run.otherSite?.let { other ->
            Notice(StatusKind.WARN, "A walk at $other is kept on this phone. Go on with it there first, or remove it from this phone.")
            // b91 review 5: asked first, like Cancel.
            if (removing) {
                Notice(StatusKind.WARN, "Remove that walk from this phone? Its points are thrown away.")
                OutlineButton("Yes, remove it", { removing = false; run.dropOther() }, danger = true)
                OutlineButton("No, keep it", { removing = false })
            } else OutlineButton("Remove that walk from this phone", { removing = true }, danger = true)
            return@AdminPage
        }
        run.told?.let { Notice(StatusKind.WARN, it) }
        when (val next = run.next) {
            is Next.Done -> {
                Notice(StatusKind.OK, next.sentence)
                MainButton("Back", onBack)
                return@AdminPage
            }
            is Next.Stop -> {
                Notice(StatusKind.BAD, next.sentence)
                next.cancel?.let { open -> OutlineButton("Cancel this walk", { run.cancel(open) }, danger = true) }
                if (run.removable) {
                    if (removing) {
                        Notice(StatusKind.WARN, "Remove the walk from this phone? Its points are thrown away.")
                        OutlineButton("Yes, remove it", { removing = false; run.dropKept() }, danger = true)
                        OutlineButton("No, keep it", { removing = false })
                    } else OutlineButton("Remove the walk from this phone", { removing = true }, danger = true)
                }
                OutlineButton("Back", onBack)
                return@AdminPage
            }
            is Next.AskCancel -> {
                Notice(StatusKind.WARN, BoundaryWalk.CANCEL_QUESTION)
                OutlineButton("Cancel that walk", { run.cancel(next.session) }, danger = true)
                OutlineButton("Back", onBack)
                return@AdminPage
            }
            is Next.NewName -> {
                Notice(StatusKind.WARN, next.sentence)
                Field("New name of the zone", name, { name = it.take(Zones.LABEL_MAX + 10) })
                if (run.busy) Status(StatusKind.WAIT, "Saving. Wait for the answer.")
                else {
                    MainButton(if (run.signsNewName) "Save with your fingerprint" else "Save with this name", { run.rename(name, activity, mayDecide && approveSigned) }, enabled = Zones.label(name).isNotEmpty())
                    // b91 review 3: or give the walk up.
                    run.openWalk?.let { open -> OutlineButton("Cancel this walk", { run.cancel(open) }, danger = true) }
                }
                return@AdminPage
            }
            else -> Unit
        }
        if (!run.started) {
            Text(WALK_WHAT, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            if (zoneWalk) Field("Name of the zone", name, { name = it.take(Zones.LABEL_MAX + 10); run.zone = Zones.label(name).takeIf { n -> n.isNotEmpty() } })
            if (run.points.isNotEmpty() && run.corners) {
                Status(StatusKind.INFO, "Corners kept on this phone: ${run.points.size}.")
                MainButton("Go on with the corners", run::begin)
            } else if (run.points.isNotEmpty()) {
                Status(StatusKind.INFO, "A walk is kept on this phone: ${run.points.size} points, ${BoundaryWalk.distance(run.points)}.")
                MainButton("Go on with the walk", run::begin)
            } else {
                val named = !zoneWalk || !run.zone.isNullOrBlank()
                MainButton("Start the walk", { run.corners = false; run.begin() }, enabled = named)
                // P302 (W27): only where the server takes the corners and the admin's switch is on.
                if (cornerMax != null) {
                    Text(BoundaryWalk.CORNERS_WHAT, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                    OutlineButton("Tap the corners", { if (named) { run.corners = true; run.begin() } })
                }
            }
            return@AdminPage
        }
        if (run.corners) {
            CornerPart(run, place, cornerMax ?: BoundaryWalk.DEFAULT_CORNER_LIMITS, compass, placeDeclination, typing, { typing = it; if (!it) { distance = ""; chosen = null; choosing = false } }, distance, { distance = it }, chosen, { chosen = it }, choosing, { choosing = it }, activity)
            if (asking) {
                Notice(StatusKind.WARN, "Cancel the walk? Every point recorded is thrown away.")
                OutlineButton("Yes, cancel the walk", { asking = false; run.cancel() }, danger = true)
                OutlineButton("No, go on", { asking = false })
            } else if (!run.signedClose) {
                OutlineButton("Cancel the walk", { asking = true }, danger = true)
            }
            return@AdminPage
        }
        when {
            run.recording -> Status(StatusKind.WAIT, "Recording. Walk or ride along the edge.")
            run.points.size >= run.limits.maxPoints -> Status(StatusKind.WARN, BoundaryWalk.FULL)
            else -> Status(StatusKind.NONE, "Not recording.")
        }
        run.note?.takeIf { run.recording }?.let { (kind, words) -> Status(kind, words) }
        Text("Points: ${run.points.size}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Text("Distance so far: ${BoundaryWalk.distance(run.points)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        when {
            run.failing -> Status(StatusKind.NONE, "No answer yet. The points are kept on this phone and are sent by themselves.")
            run.busy -> Status(StatusKind.WAIT, "Sending.")
            run.points.isEmpty() -> Status(StatusKind.WAIT, "Waiting for the first point.")
            run.allSent -> Status(StatusKind.OK, "All points are sent.")
            else -> Status(StatusKind.WAIT, "Sent: ${run.kept.coerceAtMost(run.points.size)} of ${run.points.size}.")
        }
        if (!run.finishing) {
            if (run.points.size < 3) Text("A walk needs at least 3 points before it can be finished.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            MainButton("Finish the walk", run::finish, enabled = run.points.size >= 3)
        } else if (run.signedClose) {
            Status(StatusKind.WAIT, "Signed. Saving the walk.")
        } else if (run.allSent && !run.busy && !run.failing) {
            // W26 (b92): with a reason, a walker who may approve zones has the zone in use at once; otherwise it waits.
            if (zoneWalk && mayDecide) ReasonField(run.reason, { run.reason = Presence.limit(it) }, Zones.REASON_OPTIONAL)
            else if (zoneWalk) Text(Zones.WAITS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            MainButton("Save with your fingerprint", { run.signAndClose(activity, mayDecide && approveSigned) })
            OutlineButton("Record more points", { run.finishing = false })
        } else {
            Status(StatusKind.WAIT, "The last points are being sent. Then sign to save the walk.")
            OutlineButton("Record more points", { run.finishing = false })
        }
        if (asking) {
            Notice(StatusKind.WARN, "Cancel the walk? Every point recorded is thrown away.")
            OutlineButton("Yes, cancel the walk", { asking = false; run.cancel() }, danger = true)
            OutlineButton("No, go on", { asking = false })
        } else if (!run.signedClose) {
            OutlineButton("Cancel the walk", { asking = true }, danger = true)
        }
    }
}

/** P302: the phone's compass while a corner is typed: a heading from magnetic north, and whether it can be trusted. */
internal class Compass {
    var present by mutableStateOf(false)
    var heading by mutableStateOf<Double?>(null)
    var steady by mutableStateOf(false)
}

/**
 * P302 (W30): the rotation sensor's heading while [on] (the typed corner's part is open), only then. Steady only while
 * the sensor says its accuracy is medium or high and the phone is held flat (tilted under 35 degrees): otherwise the
 * person picks the direction.
 */
@Composable
internal fun rememberCompass(on: Boolean): Compass {
    val context = LocalContext.current
    val compass = remember { Compass() }
    DisposableEffect(on) {
        val manager = context.getSystemService(SensorManager::class.java)
        val sensor = manager?.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)
        compass.present = sensor != null
        if (!on || manager == null || sensor == null) return@DisposableEffect onDispose {}
        val matrix = FloatArray(9)
        val angles = FloatArray(3)
        val listener = object : SensorEventListener {
            override fun onSensorChanged(event: SensorEvent) {
                SensorManager.getRotationMatrixFromVector(matrix, event.values)
                SensorManager.getOrientation(matrix, angles)
                val flat = kotlin.math.abs(Math.toDegrees(angles[1].toDouble())) < 35 && kotlin.math.abs(Math.toDegrees(angles[2].toDouble())) < 35
                compass.heading = Math.toDegrees(angles[0].toDouble())
                compass.steady = flat && event.accuracy >= SensorManager.SENSOR_STATUS_ACCURACY_MEDIUM
            }

            override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) = Unit
        }
        manager.registerListener(listener, sensor, SensorManager.SENSOR_DELAY_UI)
        onDispose {
            manager.unregisterListener(listener)
            compass.steady = false
        }
    }
    return compass
}

/** P302 (W27): the longest typed distance to a corner when the corner way is offered; null: only the walk. */
@Composable
internal fun rememberCornerWay(server: ServerWalk): BoundaryWalk.CornerLimits? {
    var max by remember { mutableStateOf<BoundaryWalk.CornerLimits?>(null) }
    LaunchedEffect(server) { max = withContext(Dispatchers.IO) { server.cornerWay() } }
    return max
}

/** The magnetic declination at a place now (east positive), from the phone's own world model: no network. */
private fun declination(latitude: Double, longitude: Double): Double =
    GeomagneticField(latitude.toFloat(), longitude.toFloat(), 0f, System.currentTimeMillis()).declination.toDouble()

/**
 * P302: the corners tapped (W28) and a corner typed from the nearest spot one can stand on (W29, W30), then finished
 * and signed as a walk. [maxM] is the admin's longest typed distance.
 */
@Composable
private fun CornerPart(
    run: WalkRun, place: PlaceReader, limits: BoundaryWalk.CornerLimits, compass: Compass, declination: Double?,
    typing: Boolean, onTyping: (Boolean) -> Unit, distance: String, onDistance: (String) -> Unit,
    chosen: Double?, onChosen: (Double?) -> Unit, choosing: Boolean, onChoosing: (Boolean) -> Unit, activity: FragmentActivity?,
) {
    val scope = rememberCoroutineScope()
    fun tap(offsetM: Double?, by: String?, bearingAt: ((Double, Double) -> Double)?) {
        if (!run.tapping()) return
        scope.launch {
            val read = suspendCancellableCoroutine { going -> place.read { if (going.isActive) going.resume(it) } }
            if (run.corner(read, offsetM, by, bearingAt) && offsetM != null) onTyping(false)
        }
    }
    when {
        run.recording -> Status(StatusKind.INFO, BoundaryWalk.CORNER_STAND)
        run.points.size >= run.limits.maxPoints -> Status(StatusKind.WARN, BoundaryWalk.FULL)
        else -> Status(StatusKind.NONE, "Not recording.")
    }
    // W32: the corner to record again next, in the server's words.
    run.redo.firstOrNull()?.let { (_, words) -> Status(StatusKind.WARN, words) }
    if (run.reading) Status(StatusKind.WAIT, BoundaryWalk.CORNER_FINDING)
    run.note?.takeIf { run.recording }?.let { (kind, words) -> Status(kind, words) }
    Text("Corners: ${run.points.size}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    when {
        run.failing -> Status(StatusKind.NONE, "No answer yet. The points are kept on this phone and are sent by themselves.")
        run.busy -> Status(StatusKind.WAIT, "Sending.")
        run.points.isEmpty() -> Status(StatusKind.WAIT, "No corner yet.")
        run.allSent -> Status(StatusKind.OK, "All points are sent.")
        else -> Status(StatusKind.WAIT, "Sent: ${run.kept.coerceAtMost(run.points.size)} of ${run.points.size}.")
    }
    if (run.finishing) {
        if (run.signedClose) {
            Status(StatusKind.WAIT, "Signed. Saving the walk.")
        } else if (run.allSent && !run.busy && !run.failing) {
            MainButton("Save with your fingerprint", { run.signAndClose(activity) })
            OutlineButton("Add more corners", { run.finishing = false })
        } else {
            Status(StatusKind.WAIT, "The last points are being sent. Then sign to save the walk.")
            OutlineButton("Add more corners", { run.finishing = false })
        }
        return
    }
    if (!typing) {
        MainButton("This is a corner", { tap(null, null, null) }, enabled = run.recording && !run.reading)
        OutlineButton("This corner cannot be reached", { if (run.recording && !run.reading) onTyping(true) })
        // W34: typed corners do not count towards the admin's fewest corners stood on.
        val least = maxOf(limits.minStood, run.leastStood)
        val stood = BoundaryWalk.enoughStood(run.points, least)
        if (!stood) Text(BoundaryWalk.stoodTooFew(least), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        MainButton("All corners are done", run::finish, enabled = stood && run.points.size >= 3 && !run.reading && run.redo.isEmpty())
        return
    }
    Text(BoundaryWalk.CORNER_TYPED_WHAT, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    Field("Distance to the corner, in metres", distance, { onDistance(it.take(8)) }, KeyboardType.Decimal)
    // W30: the compass unless the person picks; a phone without one, or a compass not steady, offers the eight directions.
    // The compass's direction from true north (null: not steady, picked by hand, or the place not known yet).
    val heading = compass.heading?.takeIf { compass.present && compass.steady && !choosing }
    val bearing = heading?.let { h -> declination?.let { BoundaryWalk.trueBearing(h, it) } }
    // W29: without a steady compass the direction is picked by hand, and only its own shorter distance is taken.
    val byHand = heading == null
    BoundaryWalk.distanceProblem(distance, limits, byHand)?.let { Status(StatusKind.WARN, it) }
    when {
        choosing || !compass.present -> {
            if (!compass.present) Status(StatusKind.INFO, BoundaryWalk.NO_COMPASS)
            chosen?.let { Status(StatusKind.OK, BoundaryWalk.chosenLine(it)) }
            for ((word, degrees) in BoundaryWalk.DIRECTIONS) OutlineButton(word, { onChosen(degrees) })
            if (compass.present) OutlineButton("Use the compass", { onChoosing(false); onChosen(null) })
        }
        bearing != null -> {
            Status(StatusKind.OK, BoundaryWalk.compassLine(bearing))
            OutlineButton("Choose the direction myself", { onChoosing(true) })
        }
        heading != null -> {
            Status(StatusKind.WAIT, BoundaryWalk.CORNER_FINDING)
            OutlineButton("Choose the direction myself", { onChoosing(true) })
        }
        else -> {
            Status(StatusKind.WARN, BoundaryWalk.COMPASS_UNSTEADY)
            OutlineButton("Choose the direction myself", { onChoosing(true) })
        }
    }
    val metres = BoundaryWalk.typedDistance(distance, limits, byHand)
    val picked = chosen?.takeIf { choosing || !compass.present }
    MainButton("Record this corner", {
        // The direction shown at the tap (the phone points at the corner now) is the one sent.
        val sent = picked ?: bearing
        tap(metres, if (picked != null) BoundaryWalk.HAND else BoundaryWalk.COMPASS, sent?.let { b -> { _, _ -> b } })
    }, enabled = metres != null && (picked != null || bearing != null) && run.recording && !run.reading)
    OutlineButton("Back to the corners", { onTyping(false) })
}

/** One read of the kept drawn fences (ServerWalk.drawnKept). */
sealed interface DrawnStore {
    data object Locked : DrawnStore

    data object Damaged : DrawnStore

    data class Kept(val all: Map<String, JSONObject>) : DrawnStore
}

/** P298 (M1): how many signed fences wait to be sent, for the open app's waiting line (the sign-out question reads the safe: [ServerWalk.drawnWords]). */
internal object DrawnWaiting {
    var count by mutableIntStateOf(0)
}
