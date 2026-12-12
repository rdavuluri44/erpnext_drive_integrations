package com.example.erp.app

import android.Manifest
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.Telephony
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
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

    companion object {
        val NONE = object : HeardQueue {
            override fun all() = emptyList<Heard>()
            override fun done(item: Heard) = Unit
        }
    }
}

/**
 * The number-check receiver's SMS side (S6 option A, b88; plan native-app-number-receiver-plan-2026-12-06 sections 2-3,
 * with RV-S2's narrower match). The listener [SmsIn] is a manifest component that is off on every phone; it is switched
 * on only by a fresh start answer that lists `number_receiver` ([follow], from `Account.granted`), and off by every
 * answer that does not, by every wipe and sign-out ([forget]). A process start changes nothing: the setting is the
 * phone's. Each SMS is looked at once, in memory: only ours (core `NumberReceiver.heard`) is kept, every other one is
 * dropped on the spot, never written, logged or counted. What is kept is sealed in its own file of the safe whenever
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

    private const val FILE = "safe-receiver"
    private const val NAME = "waiting"

    @Volatile
    private var app: Context? = null
    private var items = emptyList<Heard>()

    /** Whether the sealed copy was read into [items] (only possible while the app is open). */
    private var loaded = false

    /** One thread sends; the receiver's own lock keeps it apart from the page's check-ins. */
    private val worker = Executors.newSingleThreadExecutor()

    /** Whether the app may send now: open (the session's token is readable). Replaced in tests. */
    internal var canSend: (Context) -> Boolean = { Session.isOpen }

    /** The server's time now, in ms. Replaced in tests. */
    internal var now: (Context) -> Long = { Account.of(it).serverNow() }

    /** The word an SMS of ours begins with (the last check-in's). Replaced in tests. */
    internal var word: (Context) -> String = { ServerReceiver.of(it).word }

    /** Sends what waits, off the caller's thread. Replaced in tests. */
    internal var send: (Context) -> Unit = { context -> worker.execute { ServerReceiver.of(context).handOver() } }

    /** Every assignment of `Account.granted`: a fresh start answer, a wipe, the end of a sign-in. */
    fun follow(context: Context, granted: List<Grant>) {
        val a = context.applicationContext
        app = a
        val now = granted.any { it is Grant.NumberReceiver }
        on = now
        listen(a, now)
        if (!now) return clear(a)
        // Something waits (also from before the lock, or sealed from an earlier run): it goes now.
        if (canSend(a) && synchronized(this) { load(a); items.isNotEmpty() }) send(a)
    }

    /** Sign-out, a different person, the lock's erase: the listener off and nothing kept. */
    fun forget(context: Context) {
        on = false
        listen(context.applicationContext, false)
        clear(context.applicationContext)
    }

    /** One SMS from [SmsIn]: kept only when it is ours, then handed over when the app may send. */
    fun heard(context: Context, sender: String?, parts: List<String?>) {
        val a = context.applicationContext
        app = a
        val at = now(a)
        val one = NumberReceiver.heard(sender, parts, word(a), at, UUID.randomUUID().toString()) ?: return
        synchronized(this) {
            load(a)
            items = NumberReceiver.keep(items, one, at)
            keep(a)
        }
        if (canSend(a)) send(a)
    }

    override fun all(): List<Heard> = synchronized(this) {
        app?.let(::load)
        items = NumberReceiver.keep(items, null, app?.let(now) ?: System.currentTimeMillis())
        count = items.size
        items
    }

    override fun done(item: Heard) {
        synchronized(this) {
            items = items.filterNot { it.requestId == item.requestId }
            app?.let(::keep)
        }
    }

    private fun listen(context: Context, on: Boolean) {
        val name = ComponentName(context, SmsIn::class.java)
        val want = if (on) PackageManager.COMPONENT_ENABLED_STATE_ENABLED else PackageManager.COMPONENT_ENABLED_STATE_DISABLED
        val pm = context.packageManager
        if (pm.getComponentEnabledSetting(name) != want) pm.setComponentEnabledSetting(name, want, PackageManager.DONT_KILL_APP)
    }

    /** The sealed copy merged in once the app is open (messages heard while locked stay too). */
    private fun load(context: Context) {
        if (loaded || !Session.isOpen) return
        val sealed = Safe(context, FILE).get(NAME)
        val kept = sealed?.let(::decode).orEmpty()
        if (kept.isNotEmpty()) items = NumberReceiver.keep(kept.filter { k -> items.none { it.requestId == k.requestId } } + items, null, now(context))
        loaded = true
    }

    /** Written sealed when the app is open; while it is locked the memory holds them until the next opening. */
    private fun keep(context: Context) {
        count = items.size
        if (!Session.isOpen) return
        if (items.isEmpty()) Safe(context, FILE).remove(NAME) else Safe(context, FILE).put(NAME, encode(items))
    }

    private fun clear(context: Context) {
        synchronized(this) {
            items = emptyList()
            loaded = false
            count = 0
            Safe.clear(context, FILE)
        }
    }

    private fun encode(list: List<Heard>): String = JSONArray(list.map {
        JSONObject().put("sender", it.sender).put("text", it.text).put("received_at", it.receivedAt).put("request_id", it.requestId).put("heard_ms", it.heardMs)
    }).toString()

    /** Read strictly: a damaged copy holds nothing that can be sent (null), and the next write replaces it. */
    private fun decode(text: String): List<Heard>? = try {
        val rows = JSONArray(text)
        (0 until rows.length()).map { i ->
            val row = rows.getJSONObject(i)
            Heard(row.getString("sender"), row.getString("text"), row.getString("received_at"), row.getString("request_id"), row.getLong("heard_ms"))
        }
    } catch (e: JSONException) {
        null
    }
}

/** Whether this app may receive text messages now. */
internal fun smsAllowed(context: Context): Boolean =
    ContextCompat.checkSelfPermission(context, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED

/**
 * The SMS listener (plan section 3). Off in the manifest; on only while [ReceiverInbox.follow] says so. Only the phone's
 * telephony reaches it (`android.permission.BROADCAST_SMS` in the manifest), and the action is checked here too. One
 * broadcast is one message from one sender, in its parts; anything else is not handed over.
 */
class SmsIn : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return
        val parts = Telephony.Sms.Intents.getMessagesFromIntent(intent)?.toList().orEmpty()
        val senders = parts.map { it?.displayOriginatingAddress }.distinct()
        if (senders.size != 1) return
        ReceiverInbox.heard(context, senders.single(), parts.map { it?.messageBody })
    }
}
