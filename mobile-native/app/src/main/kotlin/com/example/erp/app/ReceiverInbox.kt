package com.example.erp.app

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.erp.core.Grant
import com.example.erp.core.Heard
import com.example.erp.core.NumberReceiver
import java.util.UUID
import java.util.concurrent.Executors
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** What waits to be handed over, oldest first (NR11); [done] removes one after its answer. */
internal interface HeardQueue {
    fun all(): List<Heard>

    fun done(item: Heard)

    /** P310: a check-in answered; a message may wait [keepMs] (`keep_s`). */
    fun answered(keepMs: Long) = Unit

    companion object {
        val NONE = object : HeardQueue {
            override fun all() = emptyList<Heard>()
            override fun done(item: Heard) = Unit
        }
    }
}

/**
 * The number-check receiver's SMS side (S6 option A, b88, with RV-S2's narrower match). This version of the app hears no
 * SMS: Google Play Protect blocks an app from a web page that declares the SMS permission, so the listener is gone and
 * nothing calls [heard]; a way without that permission is being looked at. What an earlier version kept is still handed over; it
 * goes with every start answer without `number_receiver` ([follow], from `Account.granted`) and at every wipe and
 * sign-out ([forget]). An SMS is looked at once, in memory: only ours (core `NumberReceiver.heard`) is kept, every other
 * one is dropped on the spot, never written, logged or counted. What is kept is sealed in its own file of the safe whenever
 * the app is open (in memory only while it is locked: the safe cannot be written then), until the server answered;
 * then it goes. The screen shows only how many wait ([count]). Sending: [ServerReceiver.handOver], one call at a time
 * with the check-ins, only while the app is open (the session's token).
 */
@android.annotation.SuppressLint("StaticFieldLeak") // holds the application's context only, as Account does
object ReceiverInbox : HeardQueue {
    /** Compose state: the last fresh start answer lists `number_receiver` (More shows "Receive number checks"). */
    var on by mutableStateOf(false)
        private set

    /** Compose state: how many messages wait, never which. */
    var count by mutableIntStateOf(0)
        private set

    /** Compose state (P370): the sealed copy, or a message in it, cannot be read although the app is open; it stays until the person removes it, or [forget] or the grant's end clears all. */
    var unreadable by mutableStateOf(false)
        private set

    private const val FILE = "safe-receiver"
    private const val NAME = "waiting"

    /** P370: the messages heard while the list under [NAME] cannot be read, sealed beside it; it goes with the next write once [NAME] can take them. */
    private const val LATER = "waiting-later"

    @Volatile
    private var app: Context? = null
    private var items = emptyList<Heard>()

    /** Whether the sealed copy was read into [items] (only possible while the app is open). */
    private var loaded = false

    /** P370: which of [NAME] and [LATER] cannot be read: never written over. [unreadable] only shows it. */
    private var damaged = emptyList<String>()

    /** P370: the rows that cannot be read of a list that can, as they are: written back with every write until the person removes them. */
    private var badRows = emptyList<Any>()

    /** One thread sends; the receiver's own lock keeps it apart from the page's check-ins. */
    private val worker = Executors.newSingleThreadExecutor()

    /** Whether the app may send now: open (the session's token is readable). Replaced in tests. */
    internal var canSend: (Context) -> Boolean = { Session.isOpen }

    /** The server's time now, in ms. Replaced in tests. */
    internal var now: (Context) -> Long = { Account.of(it).serverNow() }

    /** The word an SMS of ours begins with (the last check-in's). Replaced in tests. */
    internal var word: (Context) -> String = { ServerReceiver.of(it).word }

    /**
     * P310: how long a message may wait: the last check-in's `keep_s` in this process; until one answers (after a
     * restart), the one sealed with the waiting messages (at most 72 hours, the server's limit), else 24 hours, so a
     * restart keeps what the server still matches and no longer. Sealed in the same safe file (readable only while the app is open, as the messages are).
     */
    @Volatile
    internal var answeredKeep: Long? = null // null: no check-in answered in this process (tests set it back)
    private const val KEEP = "keep_ms"
    internal var keepMs: (Context) -> Long = { c ->
        answeredKeep ?: Safe(c, FILE).get(KEEP)?.toLongOrNull()?.coerceIn(1L, 72 * 3_600_000L) ?: NumberReceiver.KEEP_MS
    }

    override fun answered(keepMs: Long) {
        answeredKeep = keepMs
        app?.let { Safe(it, FILE).put(KEEP, keepMs.toString()) } // a check-in answers only while the app is open
    }

    /** Sends what waits, off the caller's thread. Replaced in tests. */
    internal var send: (Context) -> Unit = { context -> worker.execute { ServerReceiver.of(context).handOver() } }

    /** Every assignment of `Account.granted`: a fresh start answer, a wipe, the end of a sign-in. */
    fun follow(context: Context, granted: List<Grant>) {
        val a = context.applicationContext
        app = a
        val now = granted.any { it is Grant.NumberReceiver }
        on = now
        if (!now) {
            clear(a)
            return
        }
        // Something waits (also from before the lock, or sealed from an earlier run): it goes now.
        if (canSend(a) && synchronized(this) { load(a); items.isNotEmpty() }) send(a)
    }

    /** Sign-out, a different person, the lock's erase: nothing kept. P323: false when the file could not be emptied. */
    fun forget(context: Context): Boolean {
        on = false
        return clear(context.applicationContext)
    }

    /** One SMS as it arrived: kept only when it is ours, then handed over when the app may send. */
    fun heard(context: Context, sender: String?, parts: List<String?>) {
        val a = context.applicationContext
        if (Account.wipeDue(a)) return // P323: the sign-out is not finished: kept for nobody, and the wipe may hold the account
        app = a
        val at = now(a)
        val one = NumberReceiver.heard(sender, parts, word(a), at, UUID.randomUUID().toString()) ?: return
        synchronized(this) {
            load(a)
            items = NumberReceiver.keep(items, one, at, keepMs(a))
            keep(a)
        }
        if (canSend(a)) send(a)
    }

    override fun all(): List<Heard> = synchronized(this) {
        app?.let(::load)
        items = NumberReceiver.keep(items, null, app?.let(now) ?: System.currentTimeMillis(), app?.let(keepMs) ?: NumberReceiver.KEEP_MS)
        count = items.size
        items
    }

    override fun done(item: Heard) {
        synchronized(this) {
            items = items.filterNot { it.requestId == item.requestId }
            app?.let(::keep)
        }
    }

    /** The sealed copy merged in once the app is open (messages heard while locked stay too). */
    private fun load(context: Context) {
        if (loaded || !Session.isOpen) return
        val safe = Safe(context, FILE)
        val texts = listOf(NAME, LATER).filter { safe.sealed(it) != null }.associateWith {
            safe.read(it) ?: return // locked in this moment (P370): not read, so not "empty"; read again at the next opening
        }
        val lists = texts.mapValues { decode(it.value) }
        damaged = lists.filterValues { it == null }.keys.toList()
        badRows = lists.values.filterNotNull().flatMap { it.second }.distinctBy { it.toString() }
        unreadable = damaged.isNotEmpty() || badRows.isNotEmpty()
        val kept = lists.values.filterNotNull().flatMap { it.first }.distinctBy { it.requestId }
        if (kept.isNotEmpty()) items = NumberReceiver.keep(kept.filter { k -> items.none { it.requestId == k.requestId } } + items, null, now(context), keepMs(context))
        loaded = true
    }

    /**
     * Written sealed when the app is open; while it is locked the memory holds them until the next opening. Never over a
     * sealed copy not read yet or one that cannot be read (P370): then beside it, under [LATER].
     */
    private fun keep(context: Context) {
        count = items.size
        if (!loaded || !Session.isOpen) return
        // ponytail: both unreadable: the new ones wait in memory only; a third name if that is ever seen.
        val free = listOf(NAME, LATER) - damaged
        val to = free.firstOrNull()?.takeIf { items.isNotEmpty() || badRows.isNotEmpty() }
        Safe(context, FILE).put(if (to == null) emptyMap() else mapOf(to to encode(items)), free - listOfNotNull(to)) // one write
    }

    /** P370: the person removed what cannot be read; what the memory holds is sealed in its place. */
    @Synchronized
    fun dropUnreadable(context: Context) {
        damaged.forEach { Safe(context, FILE).remove(it) }
        damaged = emptyList()
        badRows = emptyList()
        unreadable = false
        keep(context)
    }

    /** P370: what waits here as the sign-out question names it: how many, never which. */
    internal fun unsentWords(context: Context): List<String> = synchronized(this) {
        load(context)
        listOfNotNull("Number-check messages: ${items.size}".takeIf { items.isNotEmpty() }, "Number-check messages that cannot be read".takeIf { unreadable })
    }

    private fun clear(context: Context): Boolean = synchronized(this) {
        items = emptyList()
        loaded = false
        damaged = emptyList()
        badRows = emptyList()
        unreadable = false
        count = 0
        answeredKeep = null
        Safe.clear(context, FILE)
    }

    /** The rows that cannot be read first ([badRows]), then the messages. */
    private fun encode(list: List<Heard>): String = JSONArray(badRows + list.map {
        JSONObject().put("sender", it.sender).put("text", it.text).put("received_at", it.receivedAt).put("request_id", it.requestId).put("heard_ms", it.heardMs)
    }).toString()

    /** Read strictly, row by row (P370): the messages, and the rows that cannot be read; null when the copy is no list, or none of its rows can be read. */
    private fun decode(text: String): Pair<List<Heard>, List<Any>>? = try {
        val rows = JSONArray(text)
        val bad = mutableListOf<Any>()
        val good = (0 until rows.length()).mapNotNull { i ->
            try {
                val row = rows.getJSONObject(i)
                Heard(row.getString("sender"), row.getString("text"), row.getString("received_at"), row.getString("request_id"), row.getLong("heard_ms"))
            } catch (e: JSONException) {
                bad += rows.get(i) // no log: this file writes none
                null
            }
        }
        (good to bad).takeIf { good.isNotEmpty() || rows.length() == 0 }
    } catch (e: JSONException) {
        null
    }
}
