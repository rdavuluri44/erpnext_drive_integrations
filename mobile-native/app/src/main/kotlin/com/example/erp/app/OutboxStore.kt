package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.unit.dp
import com.example.erp.core.ApprovedDays
import com.example.erp.core.BackgroundSend
import com.example.erp.core.ClockMark
import com.example.erp.core.Outbox
import com.example.erp.core.Pending
import com.example.erp.core.Recovery
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.NextStep
import com.example.erp.core.Saver
import com.example.erp.core.Settled
import com.example.erp.core.SheetReview
import com.example.erp.core.SignedDecision
import com.example.erp.core.SlowDown
import com.example.erp.core.Spread
import com.example.erp.core.Tasks
import com.example.erp.core.Told
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * The outbox on this phone (core `Outbox`, rules I1-I8): every save that is safe to send later, kept sealed in the
 * [Safe] with exactly what it sends, until the server answered it; and what the person is still to be told about the
 * ones that were answered while they were away. One sealed value, so it goes with the safe: at sign-out (after the
 * sign-out question listed it), at a key erase, a new key and another person's sign-in, and at `no_access` (Account).
 * Nothing is readable while the app is locked, and nothing opened stays in memory after the lock ([dropMemory]).
 * Sending blocks: [flush] runs off the main thread, one run at a time.
 *
 * ponytail: one sealed JSON value for everything, the waiting selfie included (sealed in the safe only while it waits;
 * at most one own check-in a day, about 0.5 MB at 1280 px). A task step's proof photo is never in it: each is its own
 * sealed file ([ProofPhotos]), named here with its SHA-256. Split it by item if team captures make it large.
 */
class OutboxStore private constructor(private val app: Context) {
    private val safe = Safe(app)

    /** Whose items are sent and shown: the person signed in (Account sets it); null: nobody's. */
    @Volatile
    var user: () -> String? = { null }

    /** The phone's clocks now (OB9); a test sets its own. */
    @Volatile
    var phoneClock: () -> ClockMark = {
        ClockMark(System.currentTimeMillis(), SystemClock.elapsedRealtime(), Settings.Global.getInt(app.contentResolver, Settings.Global.BOOT_COUNT, -1))
    }

    /**
     * A save whose answer is not one outcome for the item but one per capture (the team's `face_sync`, b38): it sends
     * itself and says what its answer means. It judges its own age (on its own true times), and a first answer
     * `request_status` reports is read by sending again under the same ID (the server gives the first answer, TM-S3).
     * Never throws: a write that fails is a [Settled.Keep].
     */
    interface Sender {
        fun send(item: Pending, writer: Transport): Settled

        /** Before each run: its own store and the outbox agree (an item for every kept capture, B4). */
        fun mend() {}

        /** The outbox went (`no_access`): its own store goes too. */
        fun forget() {}

        /**
         * BG-1 (MD, 11 Dec 2026): [item]'s send copy, exactly what it sends (the team's mark: its sync with the photos,
         * aged from its proven time), read while the app is open; null when it cannot be read now (no copy: the open app
         * sends it).
         */
        fun sendCopy(item: Pending): Pending? = null
    }

    /**
     * b90 (Opus): called once when the server has taken an item (sent, or `request_status` said done), on the sending
     * thread, after it left the store; what it answers is added to what the person is told. My team counts a hand mark
     * here (K15), never when it is only kept.
     */
    @Volatile
    var saved: (Pending) -> String? = { null }

    /** By method: the saves that send themselves ([Sender]); every other save goes through `Saver`. */
    @Volatile
    var senders: Map<String, Sender> = emptyMap()

    /** Goes up with every change, so the screens that read [waiting] and [told] are drawn again. */
    var changes by mutableIntStateOf(0)
        private set

    private data class Kept(val items: List<Pending> = emptyList(), val told: List<Told> = emptyList(), val clock: Long? = null, val clockAt: ClockMark? = null)

    /** The last opened value (P370: null: it cannot be read), by the stored text it came from (the same text is never opened twice); dropped at the lock. */
    @Volatile
    private var memo: Pair<String, Kept?>? = null

    private val running = AtomicBoolean(false)

    /** b58 (lane 4, L7): a run is sending what waits now; big transfers wait for it. */
    val sending: Boolean get() = running.get()

    /** OB10: the IDs (no content) of items refused without a lasting code, in memory until the next start answer. */
    private val parked: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()

    /** b56: what the server asked to wait for (`HttpTransport` notes it); a test holds its own. */
    internal var slowDown = APP_HOLDS

    /**
     * S1 (b56 review): asks for one send by itself after this many ms: the end of a hold, or an own online check-in's last
     * call (OB12). MainActivity posts it; nothing by default (a test reads it).
     */
    @Volatile
    var sendIn: (Long) -> Unit = {}

    /** The soonest send a run asked for ([sendIn]); [Long.MAX_VALUE]: none. */
    private var nextSend = Long.MAX_VALUE
    /** Items gone through by any run: a run waiting for another ([flush] `wait`) sees it get on. */
    private val passed = AtomicLong(0)

    /**
     * What the safe holds: empty when nothing is stored; null when something is stored that cannot be opened now
     * (locked, or not sealed with this key), and nothing is written over it. Locked is never remembered as damaged.
     * [damaged] is called only when the open app cannot read it (P370), never for a locked one.
     */
    @Synchronized
    private fun opened(damaged: () -> Unit = {}): Kept? {
        val text = safe.sealed(NAME) ?: return Kept()
        if (!Session.isOpen) return null
        memo?.let { (from, value) -> if (from === text) return value ?: null.also { damaged() } }
        val value = parse(safe.read(NAME) ?: return null)
        memo = text to value
        // Locked while it was opened: nothing opened stays in memory.
        if (!Session.isOpen) memo = null
        return value ?: null.also { damaged() }
    }

    /** For showing: what [opened] gives, nothing when it cannot be opened. */
    private fun kept(): Kept = opened() ?: Kept()

    /** Writes [change] of what is stored; nothing when what is stored cannot be opened now (never written over). */
    @Synchronized
    private fun change(change: (Kept) -> Kept?): Boolean {
        val now = opened() ?: return false
        val next = change(now) ?: return true
        val done = safe.put(NAME, text(next))
        if (done) changes++
        return done
    }

    /** I6, OB1: the signed-in person's items not answered yet, oldest first. Empty while locked. */
    val waiting: List<Pending> get() = changes.let { Outbox.order(kept().items, user()) }

    /** What the person is still to be told (OB2, OB3, I8). */
    val told: List<Told> get() = changes.let { kept().told }

    /** The server's clock minus the phone's, in seconds, at the last start answer; null before one (API.md "A time"). */
    val clockOffsetS: Long? get() = kept().clock

    /**
     * OB9 with the offset from the same reading of what is kept, so a start answer that came meanwhile never pairs its new
     * mark with an older offset. [Checked.offsetS] when the clock can be trusted, else [Checked.trouble] in words: the
     * caller's own words for a changed clock and a restart ([changed], [restarted]), picked by which check failed.
     */
    fun checked(noServerTime: String, changed: String = Outbox.CLOCK_CHANGED, restarted: String = Outbox.CLOCK_RESTARTED, clock: ClockMark = phoneClock()): Checked {
        val now = opened() ?: return Checked(null, if (unreadable) Outbox.UNREADABLE else Outbox.NOT_KEPT, noTime = !unreadable)
        val offset = now.clock ?: return Checked(null, noServerTime, noTime = true)
        return Outbox.clockTrouble(now.clockAt, clock, changed, restarted)?.let { Checked(null, it) } ?: Checked(offset, null)
    }

    /**
     * X32: the server's time now by the last start answer's offset, only while [checked] trusts the phone's clock (not
     * changed, not restarted since); null otherwise. It survives a withdrawal of the faces and any time without contact.
     */
    fun trustedNowMs(): Long? {
        // Cleanup 3.54 a: one reading of the phone's clocks, both for the check and for the time it gives.
        val clock = phoneClock()
        return checked("", clock = clock).offsetS?.let { clock.wallMs + it * 1000 }
    }

    /** One clock check: the offset to send, or why nothing can be kept now. */
    /** [noTime]: no server time could be read (none yet, or the safe is not open), as opposed to a clock not trusted. */
    data class Checked(val offsetS: Long?, val trouble: String?, val noTime: Boolean = false)

    /**
     * I1, I2: keeps [item] (once: an ID kept already stays as it is). False: the safe could not take it, or it is not a
     * save this outbox keeps (a decision, a sign-up, a registration, money, a step on another person's task: core
     * `Outbox.ROUTES`), checked here as well.
     */
    fun keep(item: Pending): Boolean {
        if (!keepHere(item)) return false
        // BG-1 (MD, 11 Dec 2026): its send copy, exactly what it sends (a step's proof photo itself, not its file's name),
        // never its words, only while a send-only token is held for the person and only one the job may send (B1, B3);
        // the job is planned. Otherwise nothing is copied and the open app sends it as before.
        val stored = kept().items.firstOrNull { it.id == item.id } ?: return true
        if (copy(if (ProofPhotos.FILE in stored.args) stored.copy(args = item.args) else stored)) SendJob.plan(app)
        return true
    }

    /**
     * BG-1: the send copy of [item] (as sent: a sender's own, or as given, with the phone's clocks now to age it). Made
     * outside this store's lock (a sender reads its own store under its own lock), written under it only while the item
     * is still kept, so a settle never leaves a copy behind. False: none.
     */
    private fun copy(item: Pending): Boolean {
        if (SendBox.token(app)?.user != item.user) return false
        // A phone that does not tell its boot count: no background sending there (the job could never age a copy);
        // the open app sends as before (cleanup row 2.83, known limit).
        if (phoneClock().boot < 0) return false
        val own = senders[item.method]
        val copy = if (own == null) item.copy(mark = phoneClock()) else own.sendCopy(item) ?: return false
        if (!BackgroundSend.may(copy, item.user)) return false
        return synchronized(this) { kept().items.any { it.id == item.id } && SendBox.keep(app, copy) }
    }

    private fun keepHere(item: Pending): Boolean {
        if (!Outbox.keeps(item.method, item.args["action"], item.own)) return false
        // OB8: an online item's minutes run from the phone's clocks now (the time since boot, not the wall clock).
        val stamped = if (item.online && item.mark == null) item.copy(mark = phoneClock()) else item
        // Only a task step's proof photo goes to its own file; an own check-in's selfie stays in the value as before.
        val photo = item.args[PHOTO]?.takeIf { item.method == Tasks.ACT } ?: return change { now -> if (now.items.any { it.id == item.id }) null else now.copy(items = now.items + stamped) }
        // PP1: the photo in its own sealed file; here only its name and SHA-256. Under this store's lock, so a run's
        // clean-up never sees the file before its item.
        synchronized(this) {
            val now = opened() ?: return false
            if (now.items.any { it.id == item.id }) return true
            val name = ProofPhotos.put(app, photo) ?: return false
            val args = item.args - PHOTO + mapOf(ProofPhotos.FILE to name, ProofPhotos.SHA to Tasks.fingerprint(photo))
            val done = change { kept -> kept.copy(items = kept.items + stamped.copy(args = args)) }
            if (!done) ProofPhotos.delete(app, name)
            return done
        }
    }

    /**
     * S10 (core `SignedDecision` SD6): a signed decision sent once whose answer was lost, or that met no signal or a
     * busy server, kept with its [header] (the same request ID and signature are sent again, never signed again) for
     * its kind's hours (P311, SD14; `bootstrap`'s `decision_windows`). Marked as sent, so `request_status` is asked first (I4). False: not kept (not one the
     * outbox sends again, nobody signed in, or the safe could not take it). Kept already: true, unchanged.
     */
    fun keepDecision(
        method: String, args: Map<String, String?>, id: String, header: String,
        /**
         * SD12, SD22: the phone's clocks at the signature (the server counts from it, and the answer may have been waited for
         * long), its time since boot too, so a wall clock moved never closes it early.
         */
        mark: ClockMark? = DECISIONS.ageMs(id).let { age -> phoneClock().let { it.copy(wallMs = it.wallMs - age, sinceBootMs = it.sinceBootMs - age) } },
        madeAt: Long = mark?.wallMs ?: System.currentTimeMillis(),
        /** SD22: surely no send of it left the phone whole. */
        unsent: Boolean = DECISIONS.neverLeft(id),
    ): Boolean {
        if (!SignedDecision.resends(method, args)) return false
        // P311 (SD15): a kind with 0 hours (payments by default), or no table read: never kept.
        val limitMs = SignedDecision.resendMs(SettingsInUse.windows, method, args)
        if (limitMs <= 0) return false
        val me = user() ?: return false
        val item = Pending(
            id, method, args, if (method == ApprovedDays.CANCEL) ApprovedDays.WHAT_KEPT else SignedDecision.WHAT, doc = "decision|$id", key = "decision|$id", user = me, madeAt = madeAt,
            limitMs = limitMs, tried = true, offsetS = clockOffsetS, decision = header, mark = mark,
            about = if (method in SignedDecision.NO_LATE) DECISIONS.what(id)?.let { SignedDecision.about(method, it) } else null, unsent = unsent,
        )
        var added = false
        val kept = change { now -> if (now.items.any { it.id == id }) null else { added = true; now.copy(items = now.items + item) } }
        // SD22: a run of its own right after its time is over, so the person is told then, also without a connection.
        if (kept && SignedDecision.late(item) && mark != null) sendIn(maxOf(0L, limitMs - (phoneClock().sinceBootMs - mark.sinceBootMs)) + LATE_AFTER_MS)
        // P319 (Opus): kept after the person left the app: the reminder is made now (leaving met an empty outbox).
        // SD20: never for a change the server takes only within its first minutes: no reminder counts it.
        if (kept && added) DecisionReminder.changed(app, this, kept = !SignedDecision.late(item))
        return kept
    }

    /**
     * SD22: called before every send of a change of `SignedDecision.NO_LATE`, by the outbox or by a screen: a kept one with
     * [id] may have left the phone from here on, also when the process stops in the middle; an earlier line about [id] is
     * out of date. False: it could not be written, so it must not be sent. Nothing kept, or a damaged outbox (it can
     * tell nothing either): true.
     */
    fun leaving(id: String): Boolean = change { now ->
        if (now.items.none { it.id == id && it.unsent } && now.told.none { it.id == id }) null
        else now.copy(items = now.items.map { if (it.id == id) it.copy(unsent = false) else it }, told = now.told.filterNot { it.id == id })
    } || unreadable // asked last: a lock meanwhile is "could not be written"

    /** SD22: the time of the kept change [id] is over. Read and closed under this store's lock, so a send noted meanwhile ([leaving]) counts. */
    @Synchronized
    private fun closeLate(id: String, sure: (Pending) -> Boolean) {
        val item = keptDecision(id) ?: return
        settle(item, if (sure(item)) SignedDecision.lateNotMade(item) else SignedDecision.lateUnknown(item), "past_limit")
    }

    /** SD5: the kept decision's header for request ID [id], or null. */
    fun decisionHeader(id: String): String? = kept().items.firstOrNull { it.id == id && it.user == user() }?.decision

    /** SD12: the kept decision of request ID [id], or null when none is kept. */
    fun keptDecision(id: String): Pending? = kept().items.firstOrNull { it.id == id && it.user == user() && it.decision != null }

    /**
     * SD12: the kept decision [id]'s `signature_used` with `not_received` has waited long enough on both clocks to close;
     * after a restart only with an offset of this boot (the offset and its mark from one reading, as [checked]).
     */
    fun usedLost(id: String): Boolean = kept().let { SignedDecision.usedLost(keptDecision(id), phoneClock(), it.clock, it.clockAt) }

    /** PP4: no room for this photo on the phone (a safety limit for its storage only). */
    fun photosFull(photo: String): Boolean = ProofPhotos.full(app, photo)

    /** Something is stored that cannot be opened although the app is open (damaged): nothing is written over it. */
    val unreadable: Boolean get() {
        var bad = false
        opened { bad = true }
        return bad
    }

    /** The ID of the waiting item made for [key] on this screen, so the same action made again is the same request (I3). */
    fun idOf(key: String): String? = waiting.firstOrNull { it.key == key }?.id

    /** The screen itself got the final answer (or the person discarded it): the item goes, untold, its selfie with it. */
    fun remove(id: String) {
        val gone = kept().items.firstOrNull { it.id == id }
        change { now -> if (now.items.none { it.id == id }) null else now.copy(items = now.items.filterNot { it.id == id }) }
        ProofPhotos.delete(app, gone?.args?.get(ProofPhotos.FILE))
        SendBox.remove(app, id)
        if (gone?.decision != null) DecisionReminder.changed(app, this, kept = false) // b137: the reminder's count follows
    }

    /** P370: how much an erase took ([Account]), one line until its OK, also when told again. False: not kept (locked, or a full phone). */
    fun tellErased(sentence: String): Boolean = change { now -> now.copy(told = now.told.filterNot { it.id == ERASED } + Told(ERASED, sentence, ok = false)) }

    /** The person read what they were told. */
    fun dismiss(id: String) {
        change { now -> now.copy(told = now.told.filterNot { it.id == id }) }
    }

    /** At every start answer: the offset an offline check-in sends (API.md `clock_offset_s`), and the phone's clocks then (OB9). */
    fun keepClock(seconds: Long) {
        SendBox.keepOffset(app, seconds) // BG-1: the job needs it for "too old" (I8, the same rule as the open app)
        val at = phoneClock()
        change { now -> now.copy(clock = seconds, clockAt = at) }
    }

    /** OB7: the newest waiting own check-in's `<signed>.<signature>`, for the header; null when none waits. */
    fun pendingCheckIn(): String? = waiting.lastOrNull { it.header != null }?.header

    /** P319: how often the outbox was erased in this run (a wipe, a refused account): a decision on its way then is not kept again. */
    @Volatile
    var erasures = 0
        private set

    /** Which key the lock has now ([PhoneLock.keyId]); null: none. */
    internal val lockKey: String? get() = PhoneLock.keyId(app)

    /** The memory goes with the safe (sign-out, another person): nothing of it is kept after the wipe. */
    @Synchronized
    fun forgetMemory() {
        erasures++
        memo = null
        DECISIONS.forget()
        changes++
    }

    /**
     * Signed out by the server's word that the account may not use the app (`no_access`, `account_disabled`): the outbox
     * goes. How many went; null while locked: nothing is erased uncounted, the caller asks again once it opens (S-b).
     * [Outbox.UNCOUNTED]: the open app cannot read it, now or later, so it goes all the same (P370; the owner, 23 Dec 2026).
     * Each sender's own store goes before the outbox, outside this store's lock (a sender's store takes its own lock):
     * an item a sender keeps meanwhile is either here when the outbox goes, or its sender sees its store gone and takes
     * it back (b38).
     */
    fun forget(): Int? {
        // Opus S-1: something kept is counted first; a lock in between (nothing opens) erases nothing.
        var bad = false
        val count = opened { bad = true }?.items?.size ?: if (bad) Outbox.UNCOUNTED else return null
        for (own in senders.values) own.forget()
        return synchronized(this) {
            safe.remove(NAME)
            parked.clear()
            ProofPhotos.wipe(app)
            SendSafe.wipe(app) // BG-1: the send copies, the token and the job go too
            forgetMemory()
            count
        }
    }

    /**
     * OB10: refused without a lasting code: not sent again until the next start answer ([unpark]); the person is told
     * once why it still waits (the item stays).
     */
    private fun park(item: Pending, sentence: String?) {
        parked += item.id
        // SD22: "It is kept and tried again" would not be true for long; it is told when its time is over.
        if (SignedDecision.late(item)) return
        // b90 (Opus): the server's words are kept with the item, for what is said if its minutes run out.
        if (sentence != null) change { now -> now.copy(items = now.items.map { if (it.id == item.id) it.copy(refused = sentence) else it }) }
        change { now -> if (now.items.none { it.id == item.id } || now.told.any { it.id == item.id }) null else now.copy(told = now.told + Outbox.notTakenYet(item)) }
    }

    /** OB10: a new start answer: what was parked is sent again at the next pass (a new process starts unparked). */
    fun unpark() = parked.clear()

    /**
     * Answered: the item goes and the person is told, only while it is still kept (never twice, never into another outbox).
     * [end]: how its wait ended, for the speed records (P336, [Speed.waited]); null: the job recorded it.
     */
    private fun settle(item: Pending, told: Told, end: String? = if (told.ok) "done" else "refused") {
        var offset: Long? = null
        var gone = false
        // Opus: only a write that took the item out counts (a failed write leaves it, so it is settled again later).
        val written = change { now -> if (now.items.none { it.id == item.id }) null else { gone = true; offset = now.clock; now.copy(items = now.items.filterNot { it.id == item.id }, told = now.told.filterNot { it.id == told.id } + told) } }
        gone = gone && written
        // Done again with the same reason it has the same request ID: a new signature then, never this old one.
        if (item.decision != null) DECISIONS.done(item.id)
        // N5: a value set again later (20, 15, then 20) is a new request; the old ID would only give the first answer again.
        if (SignedDecision.late(item)) for (forget in listOf(AdminListIds::forgetId, NumberCheckIds::forgetId, InboxIds::forgetId)) forget(item.id)
        if (gone && end != null) Speed.waited(item, end, phoneClock, offset)
        ProofPhotos.delete(app, item.args[ProofPhotos.FILE])
        SendBox.remove(app, item.id)
        // b90: only the pass that took it out tells it, so a hand mark counts once.
        if (gone && told.ok) saved(item)?.let { more -> change { now -> now.copy(told = now.told.map { if (it.id == told.id) it.copy(sentence = "${it.sentence} $more") else it }) } }
        if (gone && item.decision != null) DecisionReminder.changed(app, this, kept = false) // b137: the reminder's count follows
    }

    /** P319 (core SheetReview S16): a kept whole sheet the server took, told by its results per entry ([answer]), with the button of [told] (SD22); any other item: [told]. */
    private fun toldBy(item: Pending, answer: Any?, told: Told): Told =
        if (item.method == SheetReview.METHOD) SheetReview.told(item.id, ServerAttendance.nested(item.args["names"]), answer).copy(method = told.method, about = told.about) else told

    /** [Settled.Replaced]: the item goes untold, and [next] (a new request ID) is kept in its place, only while it is still kept. */
    private fun replace(item: Pending, next: Pending?) {
        change { now -> if (now.items.none { it.id == item.id }) null else now.copy(items = now.items.filterNot { it.id == item.id } + listOfNotNull(next)) }
        SendBox.remove(app, item.id)
        next?.let { copy(it) }
        item.args[ProofPhotos.FILE]?.takeIf { it != next?.args?.get(ProofPhotos.FILE) }?.let { ProofPhotos.delete(app, it) }
    }

    /** Photo files no item names any more go (a stop between a file and its item). Only while what is kept can be read. */
    private fun tidyPhotos() = synchronized(this) {
        val items = opened()?.items ?: return
        ProofPhotos.keepOnly(app, items.mapNotNull { it.args[ProofPhotos.FILE] }.toSet())
    }

    /** I4: noted before the item leaves, so a stop in the middle asks `request_status` first. False: not noted. */
    private fun markTried(item: Pending): Boolean {
        if (item.tried) return true
        var still = false
        val done = change { now ->
            still = now.items.any { it.id == item.id }
            if (!still) null else now.copy(items = now.items.map { if (it.id == item.id) it.copy(tried = true) else it })
        }
        if (done && still) SendBox.markTried(app, item.id) // BG-1: the job asks request_status first too
        return done && still
    }

    /**
     * BG-1 (U1): what the job learnt while the app was locked or closed becomes what the person is told, once; an item
     * the job sent without an answer is asked about (`request_status`) before it is sent again (I4). The IDs the job
     * sent at least once; null: the run ends, as with a locked outbox: the outbox cannot be read, or an item's tried mark
     * could not be written. A send list that cannot be read (MD: never a stuck phone): every kept item is marked tried
     * ("cannot know" is never "not tried"), so each asks `request_status` first, and the run goes on. Only a list that is
     * damaged or whose key is lost wipes the second safe (its key and the job; the next unlocked start asks for a new
     * token); while the key store does not answer ([SendSafe.silences]) that safe stays as it is.
     */
    private fun adoptAnswers(): Set<String>? {
        // Only while what is kept here can be read: a locked or damaged outbox decides nothing about the copies.
        val here = opened()?.items ?: return null
        val silences = SendSafe.silences
        val tried = SendBox.tried(app) ?: run {
            val silent = SendSafe.silences != silences
            Log.e(TAG, "the send list could not be read; every waiting item is asked about first")
            // Every mark saved first: a mark not saved leaves the unreadable list, so the next run takes this path again.
            for (item in here) if (!markTried(item)) return null
            if (!silent) SendSafe.wipe(app, outboxStays = true)
            return here.map { it.id }.toSet()
        }
        for ((id, _) in SendBox.ids(app).orEmpty()) {
            // A copy whose item went by a way that took no copy with it (or whose removal could not be written): it goes.
            if (here.none { it.id == id }) SendBox.remove(app, id)
        }
        // I4 first: what the job sent once is asked about (`request_status`) before anything is decided, its copy kept,
        // dropped or gone with the token.
        for (id in tried) here.firstOrNull { it.id == id }?.let { if (!markTried(it)) return null }
        SendBox.tidy(app, here.map { it.id }.toSet())
        // Kept before the token came (or a copy that could not be written then): copied now. Not a step whose photo is
        // only its file's name here (it is copied when kept, with its photo).
        val have = SendBox.ids(app).orEmpty().map { it.first }.toSet()
        var copied = false
        for (item in here) if (item.id !in have && ProofPhotos.FILE !in item.args && copy(item)) copied = true
        if (copied) SendJob.plan(app)
        // Answers that cannot be read: their items are still tried (kept above), so each asks `request_status` first.
        val answers = SendBox.answers(app) ?: return tried
        if (answers.isEmpty()) return tried
        for (answer in answers) kept().items.firstOrNull { it.id == answer.id }?.let { item ->
            // A team mark the job sent: its sender reads the first answer by sending again under the same ID (TM-S3).
            if (answer.kind == com.example.erp.core.JobAnswer.Kind.SENT) { if (!markTried(item)) return null } else settle(item, BackgroundSend.told(answer, item), end = null)
        }
        SendBox.forgetAnswers(app)
        return tried
    }

    /**
     * Sends what waits (I4, I7, I8, OB1-OB5), through [writer] and [reader] of the sign-in that is open now, so nothing
     * goes under another person's sign-in. Asked again a few times while the server says `in_progress`. Blocks. The pass
     * uses only this store and the credential in [writer] and [reader] (BG-1's job runs its own pass on the send copies, `SendJob`).
     * [progress]: called after each item. [wait]: a run on its way is waited for, then this one runs (the last sync
     * before a wipe, G4); otherwise this call does nothing then. Never throws: a failure is logged and ends the run.
     */
    fun flush(
        writer: Transport, reader: Transport, tracer: Tracer, now: () -> Long = System::currentTimeMillis, pause: (Long) -> Unit = Thread::sleep,
        progress: () -> Unit = {}, wait: Boolean = false, spread: Spread = Spread.SHARED,
    ) {
        var mine = false
        var job = false
        try {
            while (!running.compareAndSet(false, true)) {
                if (!wait) return
                val seen = passed.get()
                pause(WAIT_MS)
                if (passed.get() != seen) progress()
            }
            mine = true
            // BG-1: one run of sending at a time, the background job's included (its pass takes seconds).
            while (!SendBox.sending.compareAndSet(false, true)) pause(WAIT_MS)
            job = true
            val boxTried = adoptAnswers() ?: return
            nextSend = Long.MAX_VALUE
            for (owner in senders.values) owner.mend()
            tidyPhotos()
            // OB5: the documents answered "not signed in" in this run, all its passes together. None is asked again in it. From
            // the second on it is taken for the sign-in itself, also when another item was taken in between.
            val signedOut = mutableSetOf<String>()
            for (round in 1..ROUNDS) {
                if (!once(writer, reader, tracer, now, progress, boxTried, spread, signedOut) || round == ROUNDS) return
                // S6, S10: another round asks `request_status` first, so a wait the server named for it ends the run (also
                // where OB12 releases the hold each round); the next run comes when it is over.
                slowDown.leftMs(Requests.STATUS).takeIf { it > 0 }?.let { nextSend = minOf(nextSend, it); return }
                // b56 S1: spread, so the phones of one site do not ask again in the same second.
                pause(spread.wait(AGAIN_MS))
            }
        } catch (e: InterruptedException) {
            Thread.currentThread().interrupt()
            Log.e(TAG, "an outbox run was stopped; what waits stays", e)
        } catch (e: Exception) {
            // Kept as it was: the next run starts from what is stored (MainActivity runs this on a bare thread).
            Log.e(TAG, "an outbox run failed (${e.javaClass.simpleName}); what waits stays")
        } finally {
            if (job) SendBox.sending.set(false)
            if (mine) {
                running.set(false)
                // OB12: however the run ended, an own online check-in or check-out that waits still gets its run at its last call.
                // One already in its last minute is left out (else a run every second); this run was its last call, unless an
                // older item stopped the run before it was reached.
                val lastCall = waiting.mapNotNull { Outbox.lastCallInMs(it, phoneClock()) }.filter { it > 0 }.minOrNull() ?: Long.MAX_VALUE
                minOf(nextSend, lastCall).takeIf { it != Long.MAX_VALUE }?.let { sendIn(maxOf(it, Spread.MIN_MS)) }
            }
        }
    }

    /** One pass over what waits; true when something waits for `in_progress` (or a server failure) and is asked again soon. */
    private fun once(writer: Transport, reader: Transport, tracer: Tracer, now: () -> Long, progress: () -> Unit, boxTried: Set<String>, spread: Spread, signedOut: MutableSet<String>): Boolean {
        val me = user() ?: return false
        val held = signedOut.toMutableSet()
        var keepDays = Requests.KEEP_DAYS
        var again = false
        lateOnes(me, spread)
        for (item in Outbox.order(kept().items, me)) {
            // I7: a document's later items wait for the one before them.
            if (item.doc in held) continue
            passed.incrementAndGet()
            progress()
            val own = senders[item.method]
            // b56 S10: the server asked to slow down this call: its document waits (other calls still go, I7); never dropped.
            // OB10: an item refused without a lasting code waits for the next start answer ([unpark]). OB12: an own online
            // check-in or check-out goes at the latest a minute before its minutes end, whatever the hold or park says.
            val lastCall = Outbox.lastCallInMs(item, phoneClock())
            // Opus review of b56: a hold that came in an item's last minute never keeps it past its minutes; it is settled
            // at once with its usual words (OB8, I8), so neither it nor the day's next item waits for the hold.
            // SD22: so is a change the server refuses late, once its time is over.
            val late = SignedDecision.late(item)
            // BG-1: tried here or by the job (read once at the run's start).
            val tried = item.tried || item.id in boxTried
            // OB5: after a second "not signed in" only what is kept a day (one's own check-ins and check-outs) or minutes (online
            // items) is still tried. Any other gets no call: past its limit (I8) it is told, but not one that was tried: it may
            // be saved, so a later run asks first.
            if (signedOut.size > 1 && item.method !in Outbox.OWN_DAY && !item.online) {
                if (own == null && !late && !tried && Outbox.tooOld(item, now(), keepDays, clockOffsetS)) settle(item, Told(item.id, Outbox.tooOldWords(item), ok = false), "past_limit")
                else held += item.doc
                continue
            }
            val past = own == null && (item.online || late) && Outbox.onlinePast(item, phoneClock())
            val holdMs = slowDown.leftMs(item.method)
            if ((holdMs > 0 || item.id in parked) && lastCall != 0L && !past) {
                held += item.doc
                // S1: one send by itself when the hold ends, or at the last call, whichever is first.
                listOfNotNull(holdMs.takeIf { it > 0 }, lastCall).minOrNull()?.let { nextSend = minOf(nextSend, it) }
                continue
            }
            if (lastCall == 0L || past) {
                // Its `request_status` too, so the question before the resend is not held either. A past item is never
                // sent again, so only its question is released: a later item of the same call still waits (Opus, b58).
                if (!past) slowDown.release(item.method)
                // SD22: the question about a change whose time is over waits as long as the server asked; [lateOnes] set the next run.
                if (!late) slowDown.release(Requests.STATUS) else if (slowDown.held(Requests.STATUS)) { held += item.doc; continue }
                parked -= item.id
            }
            if (tried) {
                val reply = reader.call(Requests.STATUS, Requests.statusArgs(item.id), UUID.randomUUID().toString())
                // OB5: no signal or refused as not safe: nothing more this run. Not signed in: its document waits for the next run.
                if (reply is Reply.NoConnection || reply is Reply.Unsafe) return again
                if (reply is Reply.Answer && (reply.status == 401 || reply.status in 300..399)) {
                    signedOut += item.doc
                    held += item.doc
                    continue
                }
                // Q14: nothing is decided from an answer that cannot be read.
                val status = Requests.status(reply)
                // Unreadable (a server failure, busy): kept and asked again, so a late "done" still says sent. In this run
                // only after a server failure (OB4), a 429 ends its asking (OB11); after both a later run comes by itself
                // while the app is open ([lateOnes] asks for its own). With the app closed the job asks (J8).
                if (status == null) {
                    held += item.doc
                    if (reply is Reply.Answer && (reply.status == 429 || reply.status >= 500)) {
                        if (reply.status >= 500) again = true
                        // On the time since boot, as in [lateOnes]; not known (a restart, no clocks): the longest wait.
                        val at = phoneClock()
                        val waitedMs = item.mark?.takeIf { it.boot == at.boot }?.let { at.sinceBootMs - it.sinceBootMs }?.takeIf { it >= 0 } ?: Long.MAX_VALUE
                        if (!late) nextSend = minOf(nextSend, askAgainMs(waitedMs, spread))
                    }
                    continue
                }
                keepDays = status.keepDays
                when (status.next) {
                    // A sender reads the first answer by sending again under the same ID (TM-S3).
                    NextStep.TAKE_THE_FIRST_ANSWER -> if (own == null) {
                        val first = ServerAttendance.nested((reply as? Reply.Answer)?.fields?.get("found"))
                        val told = if (late) SignedDecision.lateMade(item, SignedDecision.partly(firstAnswer(first))) else Told(item.id, Outbox.doneWords(item), ok = true)
                        settle(item, toldBy(item, SheetReview.firstAnswer(first), told)); continue
                    }
                    NextStep.ASK_AGAIN_LATER -> {
                        // OB8: a lost own check-in still being saved past its minutes (surely, within one boot) is closed;
                        // it may be saved, so the person looks at My days first.
                        if (own == null && item.online && Outbox.busyPast(item, phoneClock())) { settle(item, Told(item.id, Outbox.maybeSavedWords(item), ok = false), "past_limit"); continue }
                        // OB11 (b77): an offline own check-in or check-out still being saved past its one day (OF-1) is
                        // closed the same way, so it never holds the day's next item until the server's keep days run out;
                        // b78: so is a late save past its `late_save_max_days`.
                        if (own == null && !item.online && (item.method in Outbox.OWN_DAY || item.method in Outbox.LATE_SAVES) && Outbox.tooOld(item, now(), keepDays, clockOffsetS)) {
                            settle(item, Told(item.id, Outbox.maybeSavedWords(item), ok = false), "past_limit"); continue
                        }
                        held += item.doc; again = true; continue
                    }
                    NextStep.SEND_AGAIN_UNCHANGED -> Unit
                }
            }
            // SD22: as it is now: a screen may have sent it since this pass began.
            val live = if (late) keptDecision(item.id) ?: continue else item
            if (late) {
                // SD22: its time is over: never sent again (the server refuses it), and "not made" only when that is certain.
                // Asked again here: the question above may have taken the last seconds.
                if (SignedDecision.lateOver(live, phoneClock())) {
                    // Asked again by itself ([lateOnes]) until a second new site is not possible any more.
                    if (kept().let { SignedDecision.mayMakeTwo(live, phoneClock(), it.clock, it.clockAt) }) held += item.doc
                    else closeLate(live.id) { at -> kept().let { SignedDecision.surelyNotMade(at, phoneClock(), it.clock, it.clockAt, keepDays) } }
                    continue
                }
                if (!leaving(live.id)) return again
            }
            // I8: never sent past its limit (the server would do it again, or refuse it); the person is told what to do.
            // A sender judges its own age.
            val old = own == null && !late && (Outbox.tooOld(item, now(), keepDays, clockOffsetS) || (item.online && Outbox.onlinePast(item, phoneClock())))
            if (old) {
                settle(item, Told(item.id, Outbox.tooOldWords(item), ok = false), "past_limit")
                continue
            }
            if (!markTried(item)) return again
            // PP2, PP3: a kept proof photo goes in place of its file's name, the same bytes as taken (its SHA-256 checked).
            val args = when (val photo = item.args[ProofPhotos.FILE]?.let { ProofPhotos.read(app, it, item.args[ProofPhotos.SHA]) }) {
                null -> item.args
                is ProofPhotos.Read.Photo -> item.args - ProofPhotos.FILE - ProofPhotos.SHA + (PHOTO to photo.photo)
                ProofPhotos.Read.Later -> return again
                ProofPhotos.Read.Lost -> {
                    settle(item, Told(item.id, photoLost(item), ok = false), "dropped")
                    continue
                }
            }
            // b90: the server's sentence of a refusal, for an item kept after it (OB10).
            var answered: String? = null
            val settled = own?.send(item, writer) ?: run {
                // A task's refusal by its rules is an answer with `ok: false` (Tasks R78): read as the refusal it is.
                val codes = RefusalCodes(if (item.method == Tasks.ADD || item.method == Tasks.ACT) Tasks.okFirst(writer) else writer)
                val result = Saver(tracer, codes).save(item.id, item.what, item.method, args)
                // Refused as not safe before anything left the phone: not "tried", so the next pass sends without asking first.
                if (result.unsafe && !tried) change { now -> now.copy(items = now.items.map { if (it.id == item.id) it.copy(tried = false) else it }) }
                if (result.outcome == com.example.erp.core.Outcome.REFUSED || result.outcome == com.example.erp.core.Outcome.NOT_ALLOWED) answered = result.sentence
                val results = ServerAttendance.nested(result.fields["results"])
                val done = Outbox.settle(live, result, codes.take(item.id), if (late) SignedDecision.partly(result.fields) else null)
                // SD22: a sheet partly done is told by its results too.
                if (done is Settled.Done && (done.told.ok || (late && result.outcome == com.example.erp.core.Outcome.SAVED))) Settled.Done(toldBy(item, results, done.told)) else done
            }
            when (settled) {
                is Settled.Done -> settle(item, settled.told)
                is Settled.Replaced -> replace(item, settled.next)
                is Settled.Keep -> {
                    if (settled.stop) return again
                    held += item.doc
                    // OB5: not parked: the next run tries it again, `request_status` first.
                    if (settled.signedOut) signedOut += item.doc else if (settled.soon) again = true else park(item, answered)
                }
            }
        }
        return again
    }

    /**
     * SD22, before each pass: a change the server refuses late whose time is over and that surely never left the phone is
     * told at once, also without a connection; for one still in its time a run is asked for right after it. One that may
     * have left waits for its question in [once], asked again by itself as long after as it waited already, within the
     * recovery's shortest and longest wait (a busy server), or when the wait the server named is over; [ResendLost] is asked again, so its passes end. N6: with no readable answer
     * until the server has forgotten its ID, it is closed as "could not be checked".
     */
    private fun lateOnes(me: String, spread: Spread) {
        for (item in kept().items.filter { it.user == me && SignedDecision.late(it) }) when {
            !SignedDecision.lateOver(item, phoneClock()) -> nextSend = minOf(nextSend, item.limitMs!! - (phoneClock().sinceBootMs - item.mark!!.sinceBootMs) + LATE_AFTER_MS)
            item.unsent || Outbox.tooOld(item.copy(limitMs = null), phoneClock().wallMs, Requests.KEEP_DAYS) -> closeLate(item.id) { it.unsent }
            else -> {
                changes++
                val now = phoneClock()
                val pastMs = item.mark?.takeIf { it.boot == now.boot }?.let { now.sinceBootMs - it.sinceBootMs - (item.limitMs ?: 0L) } ?: Long.MAX_VALUE
                nextSend = minOf(nextSend, askAgainMs(pastMs, spread))
            }
        }
    }

    /** The question a busy server did not answer comes again when the wait it named is over, else after as long as it waited already ([waitedMs]), 5 s to 5 min. */
    private fun askAgainMs(waitedMs: Long, spread: Spread): Long =
        slowDown.leftMs(Requests.STATUS).takeIf { it > 0 } ?: spread.wait(waitedMs.coerceIn(Recovery.WAITS_MS.first(), Recovery.WAITS_MS.last()))

    companion object {
        /** SD22: this long after a change's time is over its run comes. */
        private const val LATE_AFTER_MS = 1_000L

        /** N2: the first answer of the call itself in `request_status`'s `found`; null when it names none. */
        private fun firstAnswer(found: Any?): Any? = (found as? List<*>)
            ?.firstNotNullOfOrNull { (it as? Map<*, *>)?.takeIf { row -> row["what"] == "call" } }?.get("answer")

        /** The safe's name of the outbox. The safe binds each value to its name. */
        const val NAME = "outbox"

        /** The ID of the line [tellErased] keeps. */
        private const val ERASED = "erased"

        /** `act`'s proof photo (a data URL), kept here only as its file's name ([ProofPhotos]). */
        private const val PHOTO = "photo"

        /** PP4. */
        const val PHOTOS_FULL = "This phone already keeps many photos waiting to send, so this step and its photo were not kept. Try again when you have signal."

        /** PP3: the only step the person takes again, as the server needs the photo itself. */
        fun photoLost(item: Pending) = "Not sent: ${item.what}. Its photo was lost on this phone. Open the task and finish it again with a new photo."

        /** `in_progress`: asked again this often in one run, this far apart. */
        private const val ROUNDS = 3
        private const val AGAIN_MS = 5_000L

        /** A run waiting for another ([flush] `wait`) looks this often. */
        private const val WAIT_MS = 500L
        private const val TAG = "OutboxStore"

        @SuppressLint("StaticFieldLeak") // the application's context only
        @Volatile
        private var one: OutboxStore? = null

        fun of(context: Context): OutboxStore = one ?: synchronized(this) { one ?: OutboxStore(context.applicationContext).also { one = it } }

        /**
         * At the lock (`Session.lock`): nothing opened stays in memory. Takes no lock of the store, so the session's lock
         * and the store's never wait on each other.
         */
        fun dropMemory() {
            one?.memo = null
            DECISIONS.forget()
        }

        private fun text(kept: Kept): String = JSONObject()
            .put("items", JSONArray().apply {
                for (item in kept.items) put(
                    JSONObject().put("id", item.id).put("method", item.method).put("what", item.what).put("doc", item.doc).put("key", item.key)
                        .put("user", item.user).put("made_at", item.madeAt).put("limit_ms", item.limitMs ?: JSONObject.NULL).put("tried", item.tried)
                        .put("header", item.header ?: JSONObject.NULL).put("own", item.own).put("offset_s", item.offsetS ?: JSONObject.NULL).put("online", item.online)
                        .put("refused", item.refused ?: JSONObject.NULL).put("decision", item.decision ?: JSONObject.NULL)
                        .put("about", item.about ?: JSONObject.NULL).put("unsent", item.unsent)
                        .put("mark", item.mark?.let { JSONObject().put("wall_ms", it.wallMs).put("since_boot_ms", it.sinceBootMs).put("boot", it.boot) } ?: JSONObject.NULL)
                        .put("args", JSONObject().apply { for ((name, value) in item.args) put(name, value ?: JSONObject.NULL) }),
                )
            })
            .put("told", JSONArray().apply { for (each in kept.told) put(JSONObject().put("id", each.id).put("sentence", each.sentence).put("ok", each.ok).put("method", each.method ?: JSONObject.NULL).put("about", each.about ?: JSONObject.NULL)) })
            .put("clock", kept.clock ?: JSONObject.NULL)
            .put("clock_at", kept.clockAt?.let { JSONObject().put("wall_ms", it.wallMs).put("since_boot_ms", it.sinceBootMs).put("boot", it.boot) } ?: JSONObject.NULL)
            .toString()

        /** Null when what the safe holds cannot be read as an outbox: nothing is sent from it. */
        private fun parse(text: String): Kept? = try {
            val json = JSONObject(text)
            val items = json.getJSONArray("items").let { list ->
                (0 until list.length()).map { i ->
                    val o = list.getJSONObject(i)
                    val args = o.getJSONObject("args").let { a -> a.keys().asSequence().associateWith { k -> if (a.isNull(k)) null else a.getString(k) } }
                    Pending(
                        o.getString("id"), o.getString("method"), args, o.getString("what"), o.getString("doc"), o.getString("key"), o.getString("user"),
                        o.getLong("made_at"), if (o.isNull("limit_ms")) null else o.getLong("limit_ms"), o.getBoolean("tried"), if (o.isNull("header")) null else o.getString("header"),
                        o.optBoolean("own", true), if (o.isNull("offset_s")) null else o.getLong("offset_s"), o.optBoolean("online", false),
                        if (o.isNull("mark") || !o.has("mark")) null else o.getJSONObject("mark").let { m -> ClockMark(m.getLong("wall_ms"), m.getLong("since_boot_ms"), m.getInt("boot")) },
                        if (!o.has("refused") || o.isNull("refused")) null else o.getString("refused"),
                        if (!o.has("decision") || o.isNull("decision")) null else o.getString("decision"),
                        if (o.isNull("about")) null else o.getString("about"), o.optBoolean("unsent", false),
                    )
                }
            }
            val told = json.getJSONArray("told").let { list -> (0 until list.length()).map { i -> list.getJSONObject(i).let { Told(it.getString("id"), it.getString("sentence"), it.getBoolean("ok"), if (it.isNull("method")) null else it.getString("method"), if (it.isNull("about")) null else it.getString("about")) } } }
            val at = if (json.isNull("clock_at")) null else json.getJSONObject("clock_at").let { ClockMark(it.getLong("wall_ms"), it.getLong("since_boot_ms"), it.getInt("boot")) }
            Kept(items, told, if (json.isNull("clock")) null else json.getLong("clock"), at)
        } catch (e: JSONException) {
            null
        }
    }
}

/**
 * OUT-2 (MD, 8 Dec): an own check-in or check-out whose answer was lost waits in the outbox (OB8, `online`) and is sent
 * again by itself at every recovery pass (5 s, 15 s, 60 s, then every 5 min) until its minutes run out. [send] runs the
 * outbox, which asks `request_status` first and sends the same request, unchanged, only when it never arrived (I4).
 * Locked, nothing waits that can be read, so nothing is sent. Past its minutes it no longer counts (the next outbox run,
 * at unlock, a return or a network, closes it).
 */
@Composable
internal fun ResendLost(outbox: OutboxStore, send: () -> Unit) =
    // Only while within its minutes: one whose answer never settles cannot keep every screen's passes slow.
    // SD22: so is a change the server refuses late; after its minutes the outbox's own later runs ask about it.
    AutoRecover(outbox.waiting.any { (it.online || SignedDecision.late(it)) && !Outbox.onlinePast(it, outbox.phoneClock()) }, send)

/**
 * I6: over the bottom of the open app: "Saved on this phone, N waiting to send." while anything waits, and each answer
 * the person has not read yet, with OK. Shown only inside the open app (rule 7: past the offline hours nothing is).
 */
@Composable
fun OutboxLines(
    outbox: OutboxStore, modifier: Modifier = Modifier, online: (Context) -> Boolean = com.example.erp.face.PhoneEnv::online,
    unreadable: Boolean = keptUnreadable(outbox),
    /** SD22: opens the person or setting a told change is about; null: it only has OK. */
    opens: (Told) -> (() -> Unit)? = { null },
) {
    val context = LocalContext.current
    val waiting = outbox.waiting
    val told = outbox.told
    if (waiting.isEmpty() && told.isEmpty() && DrawnWaiting.count == 0 && !unreadable) return
    // The lines lie over the page: with the largest text they take at most half the window, and the rest scrolls.
    val half = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.height.toDp() } / 2
    Column(modifier.heightIn(max = half).verticalScroll(rememberScrollState())) {
        // P370: said for as long as it is so; the store itself is left as it is.
        if (unreadable) Notice(StatusKind.WARN, Outbox.CANNOT_READ, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        // P298 (M1): a fence drawn on the map, signed, waiting to be sent (it goes by itself).
        if (DrawnWaiting.count > 0) Notice(StatusKind.WAIT, com.example.erp.core.DrawnFence.WAITING, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        told.firstOrNull()?.let { each ->
            if (!each.ok) RefusalBuzz(each.sentence)
            val open = opens(each)
            LineBar(each.sentence, if (open == null) "OK" else "Open", { outbox.dismiss(each.id); open?.invoke() }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        }
        // SD21, SD22: "waiting to send" would promise what the server may refuse.
        val (late, others) = waiting.partition(SignedDecision::late)
        for (item in late) Notice(StatusKind.WAIT, SignedDecision.lateLine(item), Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        if (others.isNotEmpty()) Notice(StatusKind.WAIT, Outbox.line(others.size), Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        // Team marks (b38): offline they wait for signal; online an answer held them and they go again later.
        if (waiting.any { it.method == com.example.erp.core.TeamOffline.SYNC }) {
            val words = if (rememberOnline(context, online).value) com.example.erp.core.TeamOffline.MARKS_AGAIN else com.example.erp.core.TeamOffline.MARKS_WAITING
            Notice(StatusKind.WAIT, words, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        }
    }
}

/**
 * P370: kept work cannot be read: the outbox, or a site entry or exit time (its store needs no fingerprint; read off the
 * main thread). The frame reads it once, for [OutboxLines] and for the space it leaves for them, so both change together.
 */
@Composable
internal fun keptUnreadable(outbox: OutboxStore): Boolean {
    val context = LocalContext.current
    val times by androidx.compose.runtime.produceState(false, outbox.changes) {
        value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { com.example.erp.app.fence.FenceWatch.unreadable(context) }
    }
    return outbox.unreadable || times
}

/** Whether the phone has a network now, drawn again when the phone's default network comes or goes. */
@Composable
private fun rememberOnline(context: Context, online: (Context) -> Boolean): androidx.compose.runtime.State<Boolean> {
    val state = androidx.compose.runtime.remember(context) { androidx.compose.runtime.mutableStateOf(online(context)) }
    androidx.compose.runtime.DisposableEffect(context) {
        val net = context.getSystemService(android.net.ConnectivityManager::class.java)
        val callback = object : android.net.ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: android.net.Network) { state.value = true }
            override fun onLost(network: android.net.Network) { state.value = false }
        }
        net?.registerDefaultNetworkCallback(callback)
        onDispose { net?.unregisterNetworkCallback(callback) }
    }
    return state
}

/**
 * The sign-out question's part about what waits (I2): the count, and with [list] what each is. Null: nothing waits.
 * [others] (P370): what is kept outside the outbox ([otherUnsent]), one of which may hold several, so then "at least".
 * [unreadable]: the outbox cannot be read, so what it holds cannot be named. [refused]: team marks refused for good
 * (X32), never sent again, so never counted as "not sent yet"; [refusedFences] (P298): drawn fences the same, without
 * [list] only how many things, never what. [chatUnknown]: the chat messages that wait could not be counted ([ChatStore.unsentCount]).
 */
internal fun unsentWords(waiting: List<Pending>, list: Boolean, others: List<String> = emptyList(), unreadable: Boolean = false, refused: Int = 0, refusedFences: Int = 0, chatUnknown: Boolean = false): String? {
    val named = waiting.map { it.about ?: it.what } + others
    return listOfNotNull(
        when {
            named.isEmpty() -> null
            !list -> (if (others.isEmpty()) "" else "At least ") + "${named.size} saved on this phone not sent yet. Signing out erases them."
            else -> "Not sent yet, and erased by signing out: " + named.joinToString("; ") + "."
        },
        (if (list) "Chat messages not sent yet could not be counted. Signing out erases them." else "This phone may hold more that is not sent yet. Signing out erases it.").takeIf { chatUnknown },
        Outbox.CANNOT_READ_ERASED.takeIf { unreadable },
        "Also erased: $refused team ${if (refused == 1) "mark" else "marks"} the company system refused.".takeIf { refused > 0 },
        refusedFences.takeIf { it > 0 }?.let { n ->
            val s = if (n == 1) "" else "s"
            "Also erased: $n ${if (list) "fence$s drawn on the map" else "thing$s saved on this phone"} that the company system refused."
        },
    ).joinToString(" ").ifEmpty { null }
}

/**
 * P370: the unsent work sign-out erases outside the outbox, each by what it is, also when it cannot be read: the kept
 * site walk, the signed fences drawn on the map (P298), a leave request still sealed as a draft (not one the outbox holds already), the site entry and exit times,
 * the receiver's messages, the chat messages ([ChatStore.unsentCount], a count only). Only read here: nothing is changed or removed.
 */
internal fun otherUnsent(context: Context, waiting: List<Pending>, chat: Int? = ChatStore.unsentCount(context)): List<String> = listOfNotNull(
    ServerWalk.keptWords(Safe(context).read(ServerWalk.KEPT)),
    *ServerWalk.drawnWords(Safe(context).read(ServerWalk.DRAWN)).first.toTypedArray(),
    ServerHr.draftWords(Safe(context).read(ServerHr.DRAFT)) { id -> waiting.any { it.id == id } },
) + com.example.erp.app.fence.FenceWatch.unsentWords(context) + ReceiverInbox.unsentWords(context) +
    listOfNotNull(chat?.takeIf { it > 0 }?.let { "Chat messages: $it" })

/**
 * P384: how much is not sent yet, asked before the app updates itself: the outbox's items and each kind of [otherUnsent].
 * Locked, most of it cannot be read: then what was last [seen], or the send copies with what is known without the key, if
 * that is more.
 */
internal fun unsentForUpdate(context: Context, outbox: OutboxStore, seen: Int): Int {
    if (Session.isOpen) {
        val waiting = outbox.waiting
        val count = waiting.size + otherUnsent(context, waiting).size
        if (Session.isOpen) return count // else locked while it was read
    }
    return maxOf(seen, (SendBox.ids(context)?.size ?: 1) + otherUnsent(context, emptyList()).size)
}
