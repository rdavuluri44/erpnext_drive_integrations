package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Cockpit
import com.example.erp.core.Copy
import com.example.erp.core.Lanes
import com.example.erp.core.OfflineCopies
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.asContextElement
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONException
import org.json.JSONObject

/**
 * Offline copies for reading (b34; rules and path table in core `OfflineCopies`): the screens' reads of what the person
 * already sees are kept after a good, complete answer, sealed in the safe's own file ([Safe.COPIES]) with the data key,
 * each named by the signed-in user and the call with its arguments, and handed back without a connection. Only inside an
 * [OfflineReads.read]: any other call through [around] goes to the server as before, kept and served never.
 *
 * @param user whose data the phone holds ([Account.user]); null: nobody's, nothing kept or shown.
 * @param signIn which sign-in this is ([Account.signInNumber]): an answer of an earlier one is never written.
 * @param allowed the account may use the app now ([Account.signedIn]): otherwise nothing is written.
 *   Lock order is the account's lock, then [LOCK]: [allowed], [signIn] and [user] run under [LOCK] and must stay
 *   lock-free (no @Synchronized), or a wipe from the account's lock deadlocks against a write.
 * @param hidden past the offline hours (B46, [Account.copiesHidden]): no copy is shown.
 * @param serverNow the server's time now ([Account.serverNow]): the time a kept answer is of.
 */
internal class KeptCopies(
    context: Context,
    private val user: () -> String?,
    private val signIn: () -> Int,
    private val allowed: () -> Boolean,
    val hidden: () -> Boolean,
    private val serverNow: () -> Long,
) {
    private val app = context.applicationContext

    /** P323: asked anew for every use (under [LOCK]): [wipe] deletes the file, and an older view of it would write the copies back. */
    private val safe get() = Safe(app, Safe.COPIES)

    /**
     * [reader] with the copies: OC1 keeps a good answer (once the screen's read is whole), OC3 to OC5 hand one back.
     * b58 (core `Lanes`): every screen's read passes here, so the lanes are here too. A read inside
     * [OfflineReads.background] is lane 3 (at most two on their way, held during the busy hold, a repeat within seconds
     * not sent); any other read is the person's (lane 2): at once, one try. Attendance and the outbox (lane 1) never come
     * through here.
     */
    fun around(reader: Transport): Transport = around(reader, APP_LANES)

    /** [around] on [lanes] (a test's own). */
    fun around(reader: Transport, lanes: Lanes): Transport = Transport { method, args, id ->
        dropOldFigures()
        val batch = OfflineReads.current()
        // b55: a screen's read past its time ([OfflineReads.LIMIT_MS]): the rest of it answers at once as no connection.
        val call = { if (batch?.late == true) OfflineReads.LATE else reader.call(method, args, id) }
        val who = user()
        val made = signIn()
        // OC13: a figure that is no count is never kept; the lanes still know its call (L5, memory only).
        val asked = who?.takeIf { method in OfflineCopies.KEPT }?.let { OfflineCopies.name(it, method, args) }
        val name = asked?.takeIf { OfflineCopies.keeps(method, args, function(args)) }
        var held = false
        val live = if (OfflineReads.inBackground) {
            lanes.read(asked?.let { "$made $it" }, { held = true; Lanes.HELD }) { call() }
        } else {
            lanes.tap(call)
        }
        if (batch == null || name == null) return@Transport live
        // The server refuses it now (403) or it is no longer there (404): what was kept of it goes (second review of ff253f9a).
        if (live is Reply.Answer && live.status in GONE) drop(name)
        OfflineCopies.keepable(live)?.let { fields ->
            val at = serverNow()
            batch.stage { keep(name, fields, at, made) }
        }
        // b58 L4: a background read held by the busy hold is shown from its copy as without a connection; without one, the
        // held answer (a 429; the page says "Didn't work. Trying...").
        val offline = live is Reply.NoConnection || held
        val (shown, at) = OfflineCopies.answer(if (held) Reply.NoConnection("busy") else live, if (offline && signIn() == made) copy(name) else null, offline && hidden())
        at?.let(batch::served)
        if (held && shown is Reply.NoConnection) live else shown
    }

    /**
     * OC13 (P141): the figures kept before amounts were left out go, once: a file with copies but no [INDEX] is from before.
     * An old copy does not say whether it was a count, so every figure goes (a count is kept again at its next reading),
     * and so does a copy that cannot be read; the other copies stay, under the new list. One write, all or none: locked, or
     * not written by the phone, the file is as it was and the next call or the next start tries again.
     */
    private fun dropOldFigures(): Unit = synchronized(LOCK) {
        val names = safe.names()
        if (names.isEmpty() || INDEX in names || !Session.isOpen) return@synchronized
        val gone = names.filter { name -> name == OLD_INDEX || safe.get(name)?.let(::read)?.takeIf { Cockpit.figure(it.fields) == null } == null }
        safe.put(mapOf(INDEX to indexText(index(OLD_INDEX).orEmpty() - gone.toSet())), gone)
    }

    /**
     * OC1, OC9: one copy written with its list in one write, the oldest dropped past the total; a copy too large is not
     * kept, nor its older one. Under [LOCK], which every wipe of the copies takes too: a wipe never falls between the
     * check of the sign-in and the write.
     */
    private fun keep(name: String, fields: Map<String, String?>, at: Long, made: Int): Unit = synchronized(LOCK) {
        // The sign-in changed while the read was on its way: nothing of the earlier one is written (OC7, OC8).
        // Nor once the account may not use the app (refused, ended): a read that began before is answered, never kept.
        if (!allowed() || signIn() != made || !Session.isOpen) return@synchronized
        dropOldFigures() // the app was locked when this read began: before the list is missed below
        val text = JSONObject().put("at", at).put("fields", JSONObject().apply { for ((key, value) in fields) put(key, value ?: JSONObject.NULL) }).toString()
        // Without its list (none yet, or damaged) the copies cannot be counted for the cap: any there go, and the list
        // starts again (fails closed; on the first copy the file is empty anyway).
        val index = index() ?: emptyMap<String, Pair<Long, Int>>().also { wipe(app) }
        // Once a start: anything in the file outside the list (left by an older write) goes with this write.
        val strays = if (tidied) emptySet() else safe.names() - index.keys - INDEX - name
        if (!OfflineCopies.fits(text.length)) {
            if (safe.put(mapOf(INDEX to indexText(index - name)), strays + name)) tidied = true
            return@synchronized
        }
        val all = index + (name to (at to text.length))
        val gone = OfflineCopies.drop(all, name)
        // Locked, or the phone could not write it: nothing is believed kept.
        if (!safe.put(mapOf(name to text, INDEX to indexText(all - gone.toSet())), strays + gone)) return@synchronized
        tidied = true
        // The sign-in ended while it was written (the generation moves before the wipe waits for this lock): it goes.
        if (signIn() != made) wipe(app)
    }

    /** A copy the server no longer gives this person goes, with its line in the list. */
    private fun drop(name: String) {
        synchronized(LOCK) {
            val index = index()
            safe.put(if (index != null && name in index) mapOf(INDEX to indexText(index - name)) else emptyMap(), listOf(name))
        }
    }

    /** The kept copy named [name]; null when there is none, the app is locked, or it is damaged (then it goes). */
    fun copy(name: String): Copy? = synchronized(LOCK) {
        val text = safe.get(name) ?: return@synchronized null
        read(text) ?: null.also { safe.remove(name) }
    }

    private fun index(list: String = INDEX): Map<String, Pair<Long, Int>>? {
        val text = safe.get(list) ?: return null
        return try {
            val json = JSONObject(text)
            json.keys().asSequence().associateWith { key -> json.getJSONObject(key).let { it.getLong("at") to it.getInt("size") } }
        } catch (e: JSONException) {
            null
        }
    }

    private fun indexText(index: Map<String, Pair<Long, Int>>): String =
        JSONObject().apply { for ((key, value) in index) put(key, JSONObject().put("at", value.first).put("size", value.second)) }.toString()

    /** Whether the strays outside the list were looked for since the app started. */
    private var tidied = false

    companion object {
        private const val INDEX = "copies-list"

        /** The list's name until P141's fix ([dropOldFigures]). */
        private const val OLD_INDEX = "copies-index"

        /** OC13: the function a Cockpit figure is asked with; null when there is none or it cannot be read. */
        private fun function(args: Map<String, String?>): String? = try {
            args["doc"]?.let { JSONObject(it).opt("function") as? String }
        } catch (e: JSONException) {
            null
        }

        /** Not this person's any more, or no longer there: a kept copy of it goes. */
        private val GONE = setOf(403, 404)

        /** Every write and every wipe of the copies, one at a time ([Safe.wipe] takes it too). */
        internal val LOCK = Any()

        /** A kept copy's text read strictly: its time and every field as text or null; anything else is no copy. */
        internal fun read(text: String): Copy? {
            return try {
                val json = JSONObject(text)
                val fields = json.getJSONObject("fields")
                val values = HashMap<String, String?>()
                for (key in fields.keys()) values[key] = if (fields.isNull(key)) null else fields.get(key) as? String ?: return null
                Copy(json.getLong("at"), values)
            } catch (e: JSONException) {
                null
            }
        }

        /**
         * OC7: every copy goes (also while locked: removing needs no key). [Safe.wipe] does it too. With it the lanes'
         * busy hold and the background answers just read (b58 L9): every sign-out, ending and key erase comes here.
         */
        fun wipe(context: Context): Boolean {
            // P323 (Opus review of cfa697fe8, 5): the file itself is deleted: emptying it is a write, which a full phone refuses,
            // and frees nothing. Emptied only where it could not be deleted; false when neither was done.
            val emptied = synchronized(LOCK) { context.applicationContext.deleteSharedPreferences(Safe.COPIES) || Safe.clear(context, Safe.COPIES) }
            APP_LANES.clear()
            return emptied
        }

        @SuppressLint("StaticFieldLeak") // holds only the application's context
        @Volatile
        private var one: KeptCopies? = null

        /** The app's one store, bound to [account]: whose data, which sign-in, the offline hours, the server's time. */
        fun of(context: Context, account: Account): KeptCopies = one ?: synchronized(this) {
            one ?: KeptCopies(context.applicationContext, { account.user }, { account.signInNumber }, { account.signedIn }, account::copiesHidden, account::serverNow)
                .also { one = it; OfflineReads.hiddenRule = it.hidden }
        }
    }
}

/** b58 (core `Lanes`): the app's lanes, on the app's one slow-down record; every save that was saved is a tap (L2). */
internal val APP_LANES = Lanes(APP_HOLDS).also { lanes -> Lanes.onSaved = lanes::tap }

/** A screen's read and the server's time of the oldest kept copy in it; null: all of it came from the server now. */
class KeptRead<T>(val value: T, val asOf: Long?, val late: Boolean = false)

/**
 * One screen's read (b34): the copies kept and handed back during it. Its good answers are written only when the screen's
 * read is whole ([read]'s `good`), so an unreadable or partial answer is never kept (OC2).
 */
internal object OfflineReads {
    class Batch {
        private val staged = mutableListOf<() -> Unit>()

        /** b55: the screen stopped waiting for this read; its calls not yet made answer [LATE] without going out. */
        @Volatile
        var late = false

        /** b55 (Opus): one claim per read, by its commit or by the timeout: whichever comes first decides. */
        private val claimed = java.util.concurrent.atomic.AtomicBoolean(false)

        fun claim(): Boolean = claimed.compareAndSet(false, true)

        /** The server's time of the oldest copy handed back in this read; null: none. */
        @Volatile
        var asOf: Long? = null
            private set

        @Synchronized
        fun stage(write: () -> Unit) {
            staged += write
        }

        @Synchronized
        fun served(at: Long) {
            asOf = minOf(asOf ?: at, at)
        }

        @Synchronized
        fun commit() {
            staged.forEach { it() }
            staged.clear()
        }
    }

    private val now = ThreadLocal<Batch?>()

    /** b58: set inside [background]. */
    private val lane3Now = ThreadLocal<Boolean?>()

    /** b58 (core `Lanes` L3): this read is a background one (lane 3), not the person's tap. */
    val inBackground: Boolean get() = lane3Now.get() == true

    /**
     * b58: [block] off the main thread as background reads (lane 3; core `Lanes`): Cockpit's readings and the bar's
     * numbers. Its reads through [KeptCopies.around] (also in a [read] inside it, and its child coroutines) take that lane.
     * [lane3] false: the person asked for this reading (lane 2).
     */
    suspend fun <T> background(lane3: Boolean = true, block: suspend () -> T): T = withContext(Dispatchers.IO + lane3Now.asContextElement(lane3)) { block() }

    fun current(): Batch? = now.get()

    /** Inside a read: some of its answers so far came from a copy (a copy is never a sync with the server). */
    val fromCopy: Boolean get() = now.get()?.asOf != null

    /** OC5: past the offline hours ([KeptCopies.hidden]); nothing kept is shown. False where no store is set up (tests). */
    @Volatile
    var hiddenRule: () -> Boolean = { false }

    fun hidden(): Boolean = hiddenRule()

    /**
     * [block] off the main thread, its calls (also those of its child coroutines) in one batch: the good answers are kept
     * when [good] says the read is whole; the copies handed back give the time it is of.
     */
    suspend fun <T> read(good: (T) -> Boolean, block: suspend () -> T): KeptRead<T> {
        val batch = Batch()
        // b58: the lane goes with the work (the loose scope does not carry the caller's context).
        val work = loose.async(now.asContextElement(batch) + lane3Now.asContextElement(lane3Now.get())) { block().also { if (good(it) && batch.claim()) batch.commit() } }
        // Ended in time, or its commit claimed the read first (it ended just as the time ran out): its own answer. Only
        // once the timeout holds the claim is the first read cancelled (Opus: a cancelled commit's await would throw).
        if (ended(work) || !batch.claim()) return KeptRead(work.await(), batch.asOf)
        work.cancel()
        // b55 (Samsung, 8 Dec: "Reading ..." for over a minute on a slow server): past [LIMIT_MS] the screen is answered
        // as without a connection: the read once more, each call [LATE] at once (a kept copy where there is one), so it
        // shows its own no-connection words and reads again by itself (b42). The first read's answer is dropped, never kept.
        batch.late = true
        val rest = Batch().apply { late = true }
        return withContext(Dispatchers.IO + now.asContextElement(rest)) { KeptRead(block(), rest.asOf, late = true) }
    }

    /**
     * b55: [block] off the main thread, or [late] once [LIMIT_MS] passed without its answer (a reading outside [read],
     * e.g. the frame's Inbox and Tasks numbers that Cockpit waits for).
     * ponytail: the call on its way runs on in the background (a blocking socket cannot be stopped), bounded by
     * [HttpTransport]'s own connect and read times; its answer is dropped.
     */
    suspend fun <T> within(late: () -> T, block: () -> T): T {
        val work = loose.async(lane3Now.asContextElement(lane3Now.get())) { block() }
        if (ended(work)) return work.await()
        work.cancel()
        return late()
    }

    /**
     * Whether [work] ended within [LIMIT_MS]; the caller cancels it when not. If the screen went, it is cancelled here
     * (it stops at its next pause).
     * Timed on [Dispatchers.Default], by the real clock, never by the screen's own (a test's frame clock runs ahead).
     */
    private suspend fun ended(work: Deferred<*>): Boolean = try {
        withContext(Dispatchers.Default) { withTimeoutOrNull(limitMs) { work.join(); true } } ?: false
    } catch (e: CancellationException) {
        work.cancel()
        throw e
    }

    /** Off the screen's own scope, so a read past its time can be left without waiting for its blocked socket. */
    private val loose = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    /** b55: the longest a screen waits for one read, all its calls together; as long as one call's own limits (10 s + 30 s). */
    const val LIMIT_MS = 40_000L

    /** [LIMIT_MS]; shorter in tests only. */
    @Volatile
    internal var limitMs = LIMIT_MS

    /** What a call of a read past its time answers. */
    val LATE = Reply.NoConnection("no answer in time")
}

/**
 * A screen shown from a kept copy ([asOf] set; OC3, OC5): one line at the top, icon and words, "No connection. Shown as of
 * today, 10:42.", with Try again; past the offline hours nothing kept is shown, only why. [asOf] null: [content] alone.
 * [fill]: [content] takes the whole screen (a screen with its own scrolling); else it follows inside the caller's column.
 */
@Composable
internal fun KeptCopy(asOf: Long?, onAgain: () -> Unit, fill: Boolean = false, why: OfflineCopies.Why = OfflineCopies.Why.NO_CONNECTION, late: Boolean = false, content: @Composable () -> Unit) {
    // The same layout with or without a copy, so [content] keeps its state (and its readings) when a copy comes or goes.
    val hidden by produceState(asOf != null && OfflineReads.hidden(), asOf) {
        while (asOf != null) {
            value = OfflineReads.hidden()
            delay(30_000)
        }
        value = false
    }
    val line = @Composable { modifier: Modifier ->
        when {
            // b55 (OC12): a read past its time ([KeptRead.late]) says so, also without a copy: the phone may have signal.
            asOf == null && !late -> Unit
            asOf != null && hidden -> ActionMessage(StatusKind.NONE, OfflineCopies.HIDDEN, "Try again", onAgain, modifier)
            else -> Row(modifier, horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                val words = if (asOf == null) OfflineCopies.LATE else OfflineCopies.line(asOfTime(asOf), LocalDateTime.now(), if (late) OfflineCopies.Why.LATE else why)
                Status(StatusKind.NONE, words, Modifier.weight(1f))
                SmallAction("Try again", onAgain)
            }
        }
    }
    if (fill) Column(Modifier.fillMaxSize()) {
        line(Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        if (!hidden) Box(Modifier.weight(1f)) { content() }
    } else {
        line(Modifier)
        if (!hidden) content()
    }
}

/** b34: where a screen is shown from a kept copy, its change buttons say these instead; nothing is sent. */
internal const val NEEDS_CONNECTION_DECIDE = "Needs a connection. Nothing can be decided now."
internal const val NEEDS_CONNECTION_END = "Needs a connection. Nothing can be ended now."
internal const val NEEDS_CONNECTION_SEND = "Needs a connection. Nothing can be sent now."

/** A kept copy's time on the phone's clock face. */
internal fun asOfTime(at: Long): LocalDateTime = Instant.ofEpochMilli(at).atZone(ZoneId.systemDefault()).toLocalDateTime()
