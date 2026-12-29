package com.example.erp.app.fence

import android.Manifest
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.core.location.LocationCompat
import com.example.erp.app.Account
import com.example.erp.app.SendBox
import com.example.erp.app.SendJob
import com.example.erp.app.SendSafe
import com.example.erp.app.SettingsInUse
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.FenceTimes
import com.example.erp.core.Transport
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.android.gms.location.Geofence
import com.google.android.gms.location.GeofencingEvent
import com.google.android.gms.location.GeofencingRequest
import com.google.android.gms.location.LocationServices
import java.time.LocalTime
import java.time.ZoneId
import java.util.UUID
import kotlin.concurrent.thread
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * P288 (core `FenceTimes`, its path table F1-F11): the phone's own geofencing for the circles of the person's own
 * check-in sites, on the key phone only (the send-only token is issued only there). The phone reports "entered" or
 * "left"; this keeps only the site, which of the two, the time and the accuracy, and only inside the shift window.
 * Never a position, a route or anything outside the circles: the reported location is read for its time and accuracy
 * and dropped.
 *
 * The plan and the waiting events are sealed in the second safe ([SendSafe.FENCE_PLAN], [SendSafe.FENCE_EVENTS]),
 * so they go with every wipe and with the token ([SendBox.forgetToken]); the job ([SendJob]) sends them with the
 * send-only token, each under its own client ID. A phone event that finds no plan takes the fences away.
 */
object FenceWatch {
    private const val TAG = "FenceWatch"
    internal const val ACTION = "com.example.erp.app.fence.CROSSED"

    /** The phone's geofencing (Play services); a test plays it. */
    internal interface Fences {
        fun available(context: Context): Boolean
        fun watch(context: Context, sites: List<FenceTimes.Site>)
        fun stop(context: Context)
    }

    @Volatile
    internal var fences: Fences = PlayFences

    /** Location while the app is in use (asked before "all the time"). */
    fun placeAllowed(context: Context): Boolean = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED

    /** F8: location "all the time" (Android 10 and newer ask it apart; Android 9 has it with the location). */
    fun allowed(context: Context): Boolean {
        fun has(p: String) = ContextCompat.checkSelfPermission(context, p) == PackageManager.PERMISSION_GRANTED
        return has(Manifest.permission.ACCESS_FINE_LOCATION) && (Build.VERSION.SDK_INT < 29 || has(Manifest.permission.ACCESS_BACKGROUND_LOCATION))
    }

    /**
     * F1: at each start answer of the open app ([start]: the start answer, `check_in_sites` read as a list), after the
     * send-only token. Without a plan or a token for [user] nothing is watched. While the key store does not answer the
     * plan kept and its circles stay, unless that plan opens and is another person's. Blocks briefly (the safe).
     */
    fun update(context: Context, user: String, contract: String?, start: Map<String, Any?>?, settings: AppSettings, offsetS: Long?) {
        // `fence_times` in the start answer: the server's word that it applies to this person (agreement version 6).
        val plan = start?.let { FenceTimes.plan(user, contract, settings, Attendance.checkInSites(it), offsetS, it["fence_times"] == true) }
        val silences = SendSafe.silences
        if (plan != null && SendBox.token(context)?.user == user && SendSafe.put(context, SendSafe.FENCE_PLAN, planText(plan))) return rewatch(context)
        if (plan != null && SendSafe.silences != silences && FenceWatch.plan(context).let { it == null || it.user == user }) return rewatch(context)
        // Only a phone that watched before is asked to stop (a missed one stops at its next crossing).
        if (SendSafe.has(context, SendSafe.FENCE_PLAN)) {
            SendSafe.remove(context, SendSafe.FENCE_PLAN)
            fences.stop(context)
        }
    }

    /** The plan kept on the phone; null when there is none or it does not open. */
    internal fun plan(context: Context): FenceTimes.Plan? = SendSafe.get(context, SendSafe.FENCE_PLAN)?.let(::parsePlan)

    /** Registers the plan's circles again (a restart, an update of the app, permission given); else takes them away. A plan that does not open now changes nothing. */
    fun rewatch(context: Context) {
        if (Account.wipeDue(context)) return fences.stop(context) // P323: the sign-out is not finished: nobody is watched
        val silences = SendSafe.silences
        val plan = plan(context)
        when {
            !allowed(context) || !fences.available(context) -> fences.stop(context)
            plan != null -> fences.watch(context, plan.sites)
            SendSafe.silences == silences -> fences.stop(context)
        }
    }

    /** What This phone shows, or null when the feature does not apply to this person (no plan). */
    fun shown(context: Context): Pair<FenceTimes.State, FenceTimes.Plan>? {
        val plan = plan(context) ?: return null
        val canKeep = SendBox.token(context)?.user == plan.user
        return FenceTimes.state(allowed(context), canKeep, fences.available(context)) to plan
    }

    /** True while events wait to be sent, also when they cannot be opened now; one that cannot be read never goes (P370). */
    fun waiting(context: Context): Boolean = waits(kept(context))

    private fun waits(kept: Kept?): Boolean = kept?.events?.isEmpty() != true

    /**
     * P370: an entry or exit time is kept that cannot be read: it is never sent. It stays until the sign-out, or until the
     * server ends the send-only token, which takes the whole list ([SendBox.forgetToken], P288).
     */
    fun unreadable(context: Context): Boolean = kept(context)?.bad?.isNotEmpty() == true

    /** P370: what waits here as the sign-out question names it. */
    internal fun unsentWords(context: Context): List<String> = kept(context).let { kept -> // opened once
        listOfNotNull(
            "Site entry and exit times".takeIf { waits(kept) }, "Site entry and exit times that cannot be read".takeIf { kept?.bad?.isNotEmpty() == true },
        )
    }

    /** P370: how many times are kept, also ones that cannot be read; null: not known (locked, or a list damaged as a whole). Takes no lock ([SendSafe.peek]). */
    internal fun unsentCount(context: Context): Int? = if (!SendSafe.has(context, SendSafe.FENCE_EVENTS)) 0 else
        SendSafe.peek(context, SendSafe.FENCE_EVENTS)?.let(::parseEvents)?.takeIf { kept -> kept.bad.none { it is String } }?.run { events.size + bad.size }

    /** F3: one crossing the phone reported; kept when it is one of the plan's sites inside its window. */
    internal fun heard(context: Context, site: String, entered: Boolean, atMs: Long, accuracyM: Float?, nowMs: Long = System.currentTimeMillis(), mock: Boolean = false): Boolean {
        if (Account.wipeDue(context)) { fences.stop(context); return false } // P323, as in [rewatch]
        val wipes = SendSafe.wipes // before the plan is read
        // A plan that does not open now takes no circle away: the next crossing asks again.
        val silences = SendSafe.silences
        val plan = plan(context) ?: run { if (SendSafe.silences == silences) fences.stop(context); return false }
        val still = { SendSafe.wipes == wipes && SendBox.token(context)?.user == plan.user }
        if (!still()) return false
        val event = FenceTimes.event(plan, site, entered, atMs, ZoneId.systemDefault(), accuracyM, UUID.randomUUID().toString(), nowMs, mock) ?: return false
        if (!keep(context, event, still)) return false
        SendJob.plan(context)
        return true
    }

    /** The list is read and written in one step with [still] ([ifStill]). False: not kept. */
    internal fun keep(context: Context, event: FenceTimes.Event, still: () -> Boolean? = { true }): Boolean {
        var written = false
        ifStill(still) { kept(context)?.let { written = write(context, FenceTimes.add(it.events, event), it.bad) } }
        return written
    }

    /** The list as stored: the [events] that can be sent, and the rows that cannot be read ([bad], as they are; P370). */
    private class Kept(val events: List<FenceTimes.Event>, val bad: List<Any>)

    /** Empty when nothing is kept; null when the list cannot be opened now. */
    @Synchronized
    private fun kept(context: Context): Kept? {
        if (!SendSafe.has(context, SendSafe.FENCE_EVENTS)) return Kept(emptyList(), emptyList())
        // A sealed list damaged as a whole reads as "": one bad row, so new times are kept and sent beside it (P370).
        return SendSafe.read(context, SendSafe.FENCE_EVENTS)?.let(::parseEvents)
    }

    /** The waiting events that can be sent; empty when none; null when they cannot be opened now. */
    internal fun events(context: Context): List<FenceTimes.Event>? = kept(context)?.events

    @Synchronized
    private fun drop(context: Context, ids: Set<String>): Boolean {
        if (ids.isEmpty()) return true
        val kept = kept(context) ?: return false
        return write(context, kept.events.filterNot { it.id in ids }, kept.bad)
    }

    private fun write(context: Context, events: List<FenceTimes.Event>, bad: List<Any>): Boolean =
        if (events.isEmpty() && bad.isEmpty()) { SendSafe.remove(context, SendSafe.FENCE_EVENTS); true } else SendSafe.put(context, SendSafe.FENCE_EVENTS, eventsText(events, bad))

    /**
     * [SendBox.ifStill] for an [act] that reads or writes the events: this store's lock first, then those two, the order of
     * [keep] and [drop]. Never called with the send store's or the safe's lock held.
     */
    @Synchronized
    internal fun ifStill(still: () -> Boolean?, act: () -> Unit): Boolean? = SendBox.ifStill(still, act)

    /**
     * F5, F6: the job's pass for [user]'s waiting events through the token's [transport]. Another person's events and
     * those past `late_save_max_days` go unsent; one that cannot be read is skipped and stays ([unreadable], P370). KEEP:
     * something waits for the next pass. [still]: the pass's token is the one kept (no other lock is taken in it); the list
     * is read and cleaned in one step with it, each sent event goes in one step with it, and nothing is done when it is not. Null
     * from it (the key store does not answer): nothing is done either, and it is KEEP.
     */
    internal fun send(context: Context, user: String, transport: Transport, nowMs: Long = System.currentTimeMillis(), still: () -> Boolean? = { true }): FenceTimes.Step {
        val lateDays = SettingsInUse.now.lateSaveMaxDays
        var read: List<FenceTimes.Event>? = null
        val same = ifStill(still) {
            read = events(context)?.also { all -> drop(context, all.filter { it.user != user || FenceTimes.tooOld(it, nowMs, lateDays) }.map { it.id }.toSet()) }
        }
        if (same == false) return FenceTimes.Step.DONE
        val kept = read ?: return FenceTimes.Step.KEEP
        for (event in kept.filter { it.user == user && !FenceTimes.tooOld(it, nowMs, lateDays) }) {
            when (val step = FenceTimes.step(transport.call(FenceTimes.EVENT, FenceTimes.args(event), event.id))) {
                FenceTimes.Step.DONE -> {
                    var dropped = false
                    if (ifStill(still) { dropped = drop(context, setOf(event.id)) } == false) return FenceTimes.Step.DONE
                    if (!dropped) return FenceTimes.Step.KEEP
                }
                else -> return step
            }
        }
        return FenceTimes.Step.DONE
    }

    private fun planText(plan: FenceTimes.Plan): String = JSONObject()
        .put("user", plan.user).put("margin", plan.marginMinutes).put("offset_s", plan.offsetS).put("keep_days", plan.keepDays)
        .put("sites", JSONArray().apply {
            for (s in plan.sites) put(
                JSONObject().put("name", s.name).put("label", s.label).put("lat", s.latitude).put("lon", s.longitude).put("r", s.radiusM)
                    .put("shifts", JSONArray().apply { for ((a, b) in s.shifts) put(JSONArray().put(a.toString()).put(b.toString())) }),
            )
        })
        .toString()

    private fun parsePlan(text: String): FenceTimes.Plan? = try {
        val o = JSONObject(text)
        val sites = o.getJSONArray("sites").let { a ->
            (0 until a.length()).map { i ->
                val s = a.getJSONObject(i)
                val shifts = s.getJSONArray("shifts").let { l -> (0 until l.length()).map { j -> l.getJSONArray(j).let { LocalTime.parse(it.getString(0)) to LocalTime.parse(it.getString(1)) } } }
                FenceTimes.Site(s.getString("name"), s.getString("label"), s.getDouble("lat"), s.getDouble("lon"), s.getDouble("r"), shifts)
            }
        }
        FenceTimes.Plan(o.getString("user"), sites, o.getInt("margin"), o.getLong("offset_s"), o.getInt("keep_days"))
    } catch (e: JSONException) {
        null
    } catch (e: java.time.format.DateTimeParseException) {
        null
    }

    private fun eventsText(events: List<FenceTimes.Event>, bad: List<Any>): String = JSONArray().apply {
        for (row in bad) put(row)
        for (e in events) put(
            JSONObject().put("id", e.id).put("user", e.user).put("site", e.site).put("entered", e.entered).put("at", e.at).put("offset_s", e.offsetS)
                .put("accuracy_m", e.accuracyM ?: JSONObject.NULL).put("made_ms", e.madeMs),
        )
    }.toString()

    /** Row by row (P370): one that cannot be read never holds the others back; a text that is no list is one such row. */
    private fun parseEvents(text: String): Kept {
        val a = try { JSONArray(text) } catch (e: JSONException) { return Kept(emptyList(), listOf(text)) }
        val (events, bad) = (0 until a.length()).map { i -> event(a, i) ?: a.get(i) }.partition { it is FenceTimes.Event }
        return Kept(events.filterIsInstance<FenceTimes.Event>(), bad)
    }

    private fun event(rows: JSONArray, i: Int): FenceTimes.Event? = try {
        val e = rows.getJSONObject(i)
        FenceTimes.Event(
            e.getString("id"), e.getString("user"), e.getString("site"), e.getBoolean("entered"), e.getString("at"), e.getLong("offset_s"),
            if (e.isNull("accuracy_m")) null else e.getDouble("accuracy_m"), e.getLong("made_ms"),
        )
    } catch (e: JSONException) {
        null
    }

    /**
     * RC8's one exception (P288): the phone's geofencing fills the crossing into the intent, so it must be mutable (Play
     * services refuses an immutable one). Explicit, to this app's own receiver that is not open to other apps, so nobody
     * else can receive it or redirect it.
     */
    private const val FLAGS = PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

    /** The intent the phone's geofencing calls: explicit, to this app's own receiver (not open to other apps). */
    private fun intent(context: Context): PendingIntent = PendingIntent.getBroadcast(context, 0, Intent(context, FenceReceiver::class.java).setAction(ACTION), FLAGS)

    private object PlayFences : Fences {
        /** The phone's limits: at most 100 circles per app, a request ID of at most 100 letters. */
        private const val MOST = 100

        override fun available(context: Context): Boolean =
            GoogleApiAvailability.getInstance().isGooglePlayServicesAvailable(context) == ConnectionResult.SUCCESS

        override fun watch(context: Context, sites: List<FenceTimes.Site>) {
            val circles = sites.filter { it.name.length <= MOST }.take(MOST).map {
                Geofence.Builder().setRequestId(it.name).setCircularRegion(it.latitude, it.longitude, it.radiusM.toFloat())
                    .setExpirationDuration(Geofence.NEVER_EXPIRE)
                    .setTransitionTypes(Geofence.GEOFENCE_TRANSITION_ENTER or Geofence.GEOFENCE_TRANSITION_EXIT).build()
            }
            if (circles.isEmpty() || ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) return stop(context)
            // No first "entered" for a phone already inside: only real crossings are noted.
            val request = GeofencingRequest.Builder().setInitialTrigger(0).addGeofences(circles).build()
            val client = LocationServices.getGeofencingClient(context)
            client.removeGeofences(intent(context)).addOnCompleteListener {
                try {
                    client.addGeofences(request, intent(context)).addOnFailureListener { e -> Log.w(TAG, "the site circles were not registered", e) }
                } catch (e: SecurityException) {
                    Log.w(TAG, "location was taken away", e)
                }
            }
        }

        override fun stop(context: Context) {
            if (!available(context)) return
            LocationServices.getGeofencingClient(context).removeGeofences(intent(context))
        }
    }
}

/**
 * The phone's geofencing reporting a crossing, and the phone restarted or the app updated (the circles are registered
 * again: the phone forgets them at a restart). Not open to other apps: only this app's own intent reaches it.
 */
class FenceReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        val pending = goAsync()
        thread(name = "fence") {
            try {
                when (intent.action) {
                    Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED -> FenceWatch.rewatch(app)
                    FenceWatch.ACTION -> crossed(app, intent)
                }
            } catch (e: Exception) { // the phone's key store and Play services throw more kinds than they document
                Log.e("FenceReceiver", "a crossing was not kept", e)
            } finally {
                pending.finish()
            }
        }
    }

    private fun crossed(app: Context, intent: Intent) {
        val event = GeofencingEvent.fromIntent(intent) ?: return
        if (event.hasError()) return // location switched off: the phone took the circles away; the next start registers them
        val entered = when (event.geofenceTransition) {
            Geofence.GEOFENCE_TRANSITION_ENTER -> true
            Geofence.GEOFENCE_TRANSITION_EXIT -> false
            else -> return
        }
        // Only its time and accuracy are read; the position is never kept or sent.
        val location = event.triggeringLocation
        val atMs = location?.time?.takeIf { it > 0 } ?: System.currentTimeMillis()
        val accuracy = location?.takeIf { it.hasAccuracy() }?.accuracy
        // A made-up location (a mock location app) is dropped (FenceTimes F3).
        val mock = location != null && LocationCompat.isMock(location)
        for (fence in event.triggeringGeofences.orEmpty()) FenceWatch.heard(app, fence.requestId, entered, atMs, accuracy, mock = mock)
    }
}
