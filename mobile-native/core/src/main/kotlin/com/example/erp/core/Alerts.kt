package com.example.erp.core

import java.security.MessageDigest
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset

/**
 * Alerts: what the phone shows for a signal (plans of 27 and 28 November 2026, finalised by the owner).
 *
 * A signal carries no content: a kind, sometimes a count, a number of hours, a short code for the sort of thing and
 * the server's mark of it. No document type, no document name, no site. **Every word shown is
 * written here. Nothing shown is ever taken from the signal**, so a wrong or forged signal cannot put a name, an
 * amount or a text on a locked phone; a kind this app does not know is dropped. (This is true of every signal the
 * app handles. The server must send data-only signals: see `AlertService`.)
 */
enum class Strength {
    /** Rings: a decision waits for the person. */
    RING,

    /** The phone's normal alert sound. */
    ALERT,

    /** No sound: the alert appears or changes quietly. */
    QUIET,
}

/** One alert per slot on the phone, with its count. [id] is the phone's number for it; [lead] is where a tap goes (null: only into the app). */
enum class Slot(val id: Int, val lead: Lead?) {
    DECIDE(1, Lead.INBOX),
    REJECTED(2, Lead.INBOX),
    MESSAGE(3, Lead.CHAT),
    MAIL(4, Lead.MAIL),
    NOTICE(5, Lead.CHAT),

    /** Work given to the person, or overdue (the owner's `given` and `overdue`, 29 Nov): Tasks, normal sound, no ring. */
    WORK(6, Lead.TASKS),

    /** P396: the person's own access changed; a tap only opens the app, which then shows what they may do. */
    ACCESS(7, null),
}

/**
 * What an approval is about, for the words on a locked phone: "Payment waiting". A kind, never a name or an
 * amount. The words are written here; the signal only chooses among them.
 */
enum class About(val code: String, val noun: String) {
    ATTENDANCE("attendance", "Attendance"),
    PAYMENT("payment", "Payment"),
    PURCHASE("purchase", "Purchase"),
    LEAVE("leave", "Leave"),
    PETTY_CASH("petty_cash", "Petty cash"),
    STORE("store", "Store issue"),
    TASK("task", "Task"),
    MACHINERY("machinery", "Machinery working"),

    /** P290: a new worker's first face, for the project manager who confirms it. */
    FACE("face", "New face");

    val words: String get() = "$noun waiting"

    companion object {
        /** The server's short code; null when it sent none or one this app does not know. */
        fun of(code: String?): About? = entries.find { it.code == code }
    }
}

sealed interface AlertAction {
    /**
     * @param item set when exactly this one thing waits, so "Approve" and "Reject" on the alert can open it: the
     *   server's mark for an approval (looked up in "what waits for me"), the chat's or the mail's number
     *   otherwise. It is never shown.
     * @param test the phone's own test: it cannot be reminded of, only stopped.
     * @param about the sort of the one thing, with [item]: it travels with the tap so Inbox can say what it was when
     *   the thing no longer waits. One of the app's own codes, never text from the signal.
     */
    data class Show(val slot: Slot, val words: String, val strength: Strength, val item: String? = null, val test: Boolean = false, val about: About? = null) : AlertAction
    data class Remove(val slot: Slot) : AlertAction

    /** An unknown or broken signal: nothing is shown. */
    data object Ignore : AlertAction
}

/**
 * What the phone remembers between signals so it can count and remove: for each thing that waits, a short
 * the server's mark of it, which says nothing by itself. Nothing readable about the business is kept.
 */
data class AlertState(
    val deciding: Set<String> = emptySet(),
    val rejected: Set<String> = emptySet(),
    /** The chats with something unread, as fingerprints of their numbers. */
    val chats: Set<String> = emptySet(),
    val mails: Int = 0,
    val notices: Int = 0,
    /** Work given or overdue, by the server's mark, so its `remove` clears it. */
    val work: Set<String> = emptySet(),
    /**
     * The highest `seq` of the shown alerts that came with one, by their mark (the owner's S5, 2 Dec): a `remove` with a lower
     * one is a late removal of an earlier alert for the same thing, and is ignored. It never goes down while the alert
     * is shown: an older alert that arrives late, or one without a usable `seq`, leaves it (second review, 5 Dec).
     */
    val seqs: Map<String, Long> = emptyMap(),
    /**
     * P183: the mark of the "Several approvals wait on your phone" alert while it is shown (it stands for no document).
     * While set, the alert says the Several words whatever else arrives or is removed, also when the counted documents
     * are all removed (the phone cannot know how many were sent); it goes with its own removal, which Inbox gives
     * when `phone_pending` reads empty.
     */
    val several: String? = null,
)

object Alerts {
    private const val MAX_COUNT = 999
    private const val MAX_HOURS = 9999

    /**
     * The most fingerprints kept per list. A "decided elsewhere" signal can get lost on the way, so a list could
     * otherwise grow without end; the real Inbox sets the lists right when it loads (not built yet).
     */
    const val MAX_MARKS = 500

    /** S7 (BG-S9): "send what you hold now", nothing in it but its kind; never shown ([handle] ignores it too). */
    const val SEND_WAKE = "send_wake"

    /** S6 (RV-S4): the number-check receiver's wake-up; this app has no receiver module, so it is dropped. */
    const val RECEIVER_WAKE = "receiver_wake"

    /**
     * P396 (the owner and the MD, 25 Dec 2026): a role, a place in a site's team or the account changed. Nothing in it but its
     * kind; it gives nothing: the open app reads the start answer again ([AccessWatch]), a closed one at its next opening.
     */
    const val ACCESS_CHANGED = "access_changed"
    const val ACCESS_WORDS = "Your access in the app has changed."

    private val MARK = Regex("[0-9a-f]{32}")

    /**
     * The server's mark of one waiting thing: 32 hex characters, made there with a key of its own and different for
     * every person. The phone cannot make it and learns nothing from it; it only compares: the alert and its
     * removal carry the same one, and "what waits for me" lists it beside the thing it stands for.
     */
    private fun mark(data: Map<String, String>): String? = data["mark"]?.takeIf { MARK.matches(it) }

    /** A fingerprint of a chat's number, so the number itself is not kept. */
    private fun fingerprint(room: String): String =
        MessageDigest.getInstance("SHA-256").digest("room\n$room".toByteArray()).take(8).joinToString("") { "%02x".format(it) }

    /**
     * The order of a message for its mark (the owner's S5, 2 Dec 2026): digits, the moment its waiting record was made in
     * microseconds, compared as a 64-bit number, never as text or a time. [Seq.None]: the message has none (sent
     * before that release); [Seq.Damaged]: not digits, or too large for 64 bits.
     */
    sealed interface Seq {
        data object None : Seq
        data object Damaged : Seq
        data class Of(val value: Long) : Seq
    }

    /**
     * A4 (approval alerts under server load, 17 Dec 2026): the server's fixed id of one alert, the same in every resend
     * of it (asked of the owner; its name is ours until he names it).
     */
    const val ALERT_ID = "alert_id" // the owner's name (P292, renamed from event_id)

    /** A4: how many arrivals are remembered to drop a repeat; older ones may show again (an alert too many, never one lost). */
    const val SEEN_ALERTS = 200

    private val ALERT_ID_TEXT = Regex("[A-Za-z0-9_.:-]{1,100}")
    private val KIND_TEXT = Regex("[a-z_]{1,40}")

    /**
     * A4: what a repeat of one push has in common: its kind with the server's [ALERT_ID]; until the server sends it, the
     * kind, mark and `seq` together (one waiting record's one alert). Null: never taken for a repeat (no usable kind, a
     * damaged id, no `seq`). A chat push ([chatPush]) has no kind: its checked event ID, as a fingerprint.
     */
    fun repeatKey(data: Map<String, String>): String? {
        if (chatPush(data) == "message") return "chat:" + fingerprint(data.getValue("event_id"))
        val kind = data["kind"]?.takeIf(KIND_TEXT::matches) ?: return null
        val id = data[ALERT_ID]
        if (id != null) return id.takeIf(ALERT_ID_TEXT::matches)?.let { "id:$kind:$it" }
        val seq = seq(data) as? Seq.Of ?: return null
        return "$kind:${mark(data) ?: return null}:${seq.value}"
    }

    /** A4: the remembered arrivals after [key] came, or null when it came already (a repeat: nothing is done). */
    fun firstArrival(seen: List<String>, key: String): List<String>? = if (key in seen) null else (seen + key).takeLast(SEEN_ALERTS)

    /** A1: the words of the backup alert (it rings once, P321). Counts only. */
    fun missedWords(count: Int): String = "$count waiting for you"

    /**
     * A1: the background check read [listed] ("what waits for me", by mark). Something in it that no shown alert stands
     * for and that was not in the last list read ([seen], by this check or by Inbox) was missed: the words for one
     * alert, with the count of all that waits; null when nothing new is there. A "Several approvals" alert (P183) quiets
     * nothing here: it names no documents, so one whose own alert was lost could not be told apart and would stay silent.
     */
    fun missed(listed: Set<String>, state: AlertState, seen: Set<String>): String? =
        if ((listed - state.deciding - state.rejected - seen).isEmpty()) null else missedWords(listed.size)

    /**
     * P321: the marks of the background check's answer. Under the send-only token the server answers only
     * `{count, items: [{mark}]}` (P297); null when it is not a list or any row has no usable mark (fail closed).
     */
    fun listedMarks(items: Any?): Set<String>? =
        (items as? List<*>)?.map { row -> ((row as? Map<*, *>)?.get("mark") as? String)?.takeIf(MARK::matches) ?: return null }?.toSet()

    /**
     * P321: a moment as `seq` counts it (server `notifications/rules.py` `sequence`): microseconds since 1970 of the
     * **site's own wall clock**, not UTC. [serverMs] is the server's time (UTC), [zone] the site's `time_zone`.
     */
    fun seqAt(serverMs: Long, zone: ZoneId): Long = micros(LocalDateTime.ofInstant(Instant.ofEpochMilli(serverMs), zone))

    /** P321: how far an answer's `Date` may be from the server time the phone expects ([readAt]). */
    private const val DATE_OFF_MS = 2 * 60_000L

    /**
     * P321: when the server read the list the check got, as `seq` counts: the answer's own time ([serverMs], its `Date`)
     * less the whole call ([tookMs]), so never after the reading. Never the phone's clock: [expectedMs] only refuses an
     * absurd `Date`. Null: not known (no `Date`, an absurd one, no zone), so a later alert for these marks rings.
     */
    fun readAt(serverMs: Long?, tookMs: Long, expectedMs: Long, zone: ZoneId?): Long? =
        if (serverMs == null || zone == null || kotlin.math.abs(serverMs - expectedMs) > DATE_OFF_MS) null else seqAt(serverMs - tookMs, zone)

    /** P321: the highest `seq` of a record Inbox lists with this `waiting_since` (the site's time, cut to the second). */
    fun seqOf(waitingSince: LocalDateTime): Long = micros(waitingSince.withNano(0).plusSeconds(1)) - 1

    private fun micros(time: LocalDateTime): Long = time.toEpochSecond(ZoneOffset.UTC) * 1_000_000 + time.nano / 1000

    /**
     * P321: the list the background check keeps: each mark of [listed] with the `seq` up to which it counts as rung. A mark
     * already in the last list ([seen]) keeps its own, so the first reading stands; a new one rings now and gets the
     * reading's time [readAt]; one a shown alert stands for gets none (this reading did not ring for it: that alert's own
     * `seq` counts). Null: not known.
     */
    fun kept(listed: Set<String>, state: AlertState, seen: Map<String, Long?>, readAt: Long?): Map<String, Long?> =
        listed.associateWith { if (it in seen) seen[it] else if (it in state.deciding || it in state.rejected) null else readAt }

    /**
     * P321: an alert ([data]) for a waiting record already rung or seen is shown quietly (its state still counts): its mark
     * is in the last list read ([listed], by the background check or by Inbox) and its `seq` is no higher than what is
     * known for the mark: the `seq` kept [before] from an earlier alert, or the one kept with the list ([kept], [seqOf]).
     * A higher one is a new record of the same document (its next step; the mark is per person and document) and rings,
     * also when the first step's alert and removal were both lost. With nothing to compare (no `seq`, or a list kept by an
     * earlier version of the app) it rings: one ring too many, never a silent approval. `approve_on_phone` (P183) always
     * rings: the person pressed the button on a computer just now.
     */
    fun counted(action: AlertAction, data: Map<String, String>, before: AlertState, listed: Map<String, Long?>): AlertAction {
        val mark = mark(data)
        if (action !is AlertAction.Show || mark == null || mark !in listed || data["kind"] == "approve_on_phone") return action
        val known = listOfNotNull(before.seqs[mark], listed[mark]).maxOrNull() ?: return action
        val seq = (seq(data) as? Seq.Of)?.value ?: return action
        return if (seq > known) action else action.copy(strength = Strength.QUIET)
    }

    /**
     * P321: the last list read after a removal ([data]) came: without its mark and the time kept with it, so the same
     * document rings again when it waits anew (a new record). Null: unchanged (not a removal, not listed, a damaged `seq`,
     * or a late removal of an alert still shown: [AlertAction.Ignore] for a mark [before] knows).
     */
    fun unlisted(data: Map<String, String>, handled: AlertAction, before: AlertState, listed: Map<String, Long?>): Map<String, Long?>? {
        if (data["kind"] != "remove") return null
        val mark = mark(data)?.takeIf { it in listed } ?: return null
        if (seq(data) == Seq.Damaged) return null
        val known = mark in before.deciding || mark in before.rejected || mark in before.work || mark == before.several
        return if (handled == AlertAction.Ignore && known) null else listed - mark
    }

    fun seq(data: Map<String, String>): Seq {
        val text = data["seq"] ?: return Seq.None
        if (text.isEmpty() || text.length > 19 || !text.all { it in '0'..'9' }) return Seq.Damaged
        return text.toLongOrNull()?.let { Seq.Of(it) } ?: Seq.Damaged
    }

    /**
     * The highest `seq` kept for [mark]. It never goes down: an older alert arriving late would otherwise let a late
     * removal take away the alert of a decision that still waits. An alert without a usable `seq` leaves what is kept.
     */
    private fun seqs(state: AlertState, mark: String?, data: Map<String, String>): Map<String, Long> {
        val seq = seq(data) as? Seq.Of
        if (mark == null || seq == null) return state.seqs
        return state.seqs + (mark to maxOf(seq.value, state.seqs[mark] ?: seq.value))
    }

    /**
     * P73, chat phase 4: a push of the chat server's own sender, known by its shape alone (every ERP signal names its
     * `kind`, this one never does) and read strictly: "message" only with a room ID and an event ID in the chat
     * standard's form, "read-chat" only when it says that nothing is unread (`unread` 0). Anything else, too many or too
     * long fields included, is null: nothing is shown, nothing is kept.
     * ponytail: a count above 0 without a message (read in one chat, others still unread) changes nothing: the push does
     * not say which chat was read. The alert's number may be too high until Chat is opened or nothing is unread.
     */
    fun chatPush(data: Map<String, String>): String? {
        if ("kind" in data || data.size > CHAT_FIELDS || data.entries.sumOf { it.key.length + it.value.length } > CHAT_CHARS) return null
        val room = data["room_id"].orEmpty()
        val event = data["event_id"].orEmpty()
        val message = ROOM_ID.matches(room) && EVENT_ID.matches(event)
        return when {
            !message && (room.isNotEmpty() || event.isNotEmpty()) -> null
            data["unread"] == "0" -> "read-chat"
            message -> "message"
            else -> null
        }
    }

    /** Google's own limit for a push's data is 4,096 bytes. */
    private const val CHAT_CHARS = 4096
    private const val CHAT_FIELDS = 20

    /** At most 200 characters, as every [reference]; the chat standard allows 255 for an event ID. */
    private val ROOM_ID = Regex("![!-~]{1,199}")
    private val EVENT_ID = Regex("\\$[!-~]{1,254}")

    private fun number(text: String?, max: Int): Int? = text?.takeIf { it.length <= 6 && it.all { c -> c in '0'..'9' } && it.isNotEmpty() }?.toInt()?.coerceIn(0, max)

    /** The sort of thing, from the server's short code; null when it sends none or one this app does not know. */
    fun about(data: Map<String, String>): About? = About.of(data["about"])

    /** "1 hour", "2 hours". */
    private fun hours(n: Int) = if (n == 1) "1 hour" else "$n hours"

    /** The button: "Remind me in 2 hours". The hours are a setting (B47); the person does not choose them. */
    fun remindLabel(hours: Int = AppSettings.DEFAULTS.remindHours): String = "Remind me in ${hours(hours)}"

    /** The same on an alert's banner, where room is short: "Remind in 2 hours". */
    fun remindShort(hours: Int = AppSettings.DEFAULTS.remindHours): String = "Remind in ${hours(hours)}"

    /** What the screen says after the button. */
    fun remindNote(hours: Int = AppSettings.DEFAULTS.remindHours): String =
        "You will be reminded in ${hours(hours)}, and again every ${if (hours == 1) "hour" else hours(hours)} while it waits."

    /**
     * "Remind me later" has come due (the developer's decision of 28 November 2026: at every hour of the day,
     * repeating until nothing waits; every 2 hours by default, a setting since 30 November). Nothing waiting any
     * more: nothing is shown and the repeat ends.
     */
    fun remind(state: AlertState, asked: Boolean = false): AlertAction = when {
        // P183: how many wait is not known from the alert: never "an approval" in the singular, never a number.
        state.several != null -> AlertAction.Show(Slot.DECIDE, SEVERAL_REMINDER, Strength.RING)
        state.deciding.isNotEmpty() -> AlertAction.Show(Slot.DECIDE, reminderWords(state.deciding.size, null), Strength.RING)
        // Asked for inside the app, on something the phone had no alert for: reminded of all the same.
        asked -> AlertAction.Show(Slot.DECIDE, reminderWords(1, null), Strength.RING)
        else -> AlertAction.Ignore
    }

    fun chatWords(chats: Int): String = if (chats <= 1) "New message" else "New messages in $chats chats"

    fun mailWords(count: Int): String = if (count <= 1) "New mail" else "$count new mails"

    fun noticeWords(count: Int): String = if (count <= 1) "Notice" else "$count notices"

    /** A short opaque number of a chat or a mail, as the signal carries it; null when missing or absurd. */
    private fun reference(text: String?): String? = text?.takeIf { it.isNotEmpty() && it.length <= 200 }

    fun waitingWords(count: Int): String = if (count <= 1) "Approval waiting" else "$count approvals waiting"

    fun rejectedWords(count: Int): String = if (count <= 1) "Rejected" else "$count rejected"

    /**
     * Work: "New task for you" (`given`), "Task overdue" (`overdue`), "A task for you" (one left after a removal),
     * "3 tasks for you". The server sends work for Tasks only (`notifications/rules.py`).
     */
    fun workWords(count: Int, kind: String? = null): String = when {
        count > 1 -> "$count tasks for you"
        kind == "given" -> "New task for you"
        kind == "overdue" -> "Task overdue"
        else -> "A task for you"
    }

    fun reminderWords(count: Int, hours: Int?): String {
        val since = hours?.takeIf { it > 0 }?.let { if (it == 1) "1 hour" else "$it hours" }
        return when {
            count <= 1 -> "Reminder: an approval " + (since?.let { "has been waiting for $it" } ?: "is still waiting")
            else -> "Reminder: $count approvals are still waiting" + since?.let { ", the oldest for $it" }.orEmpty()
        }
    }

    /** What a test shows; it says that it is one. */
    const val TEST_WORDS = "Test alert. This is how an approval rings."

    /**
     * P183 (the owner, 4 Dec): verify, approve or pay pressed on a computer signed in by this phone's QR code (or a tablet)
     * is sent to the phone as the alert `approve_on_phone`. Fixed words: no document type, name or amount; it rings
     * like an approval; its mark is the item's mark in `waiting` (and in `phone_pending`), so a `remove` or a reading
     * of the list takes it away as any other.
     */
    const val FROM_COMPUTER_WORDS = "An approval was sent to your phone from a computer."

    /**
     * P183 (the owner, 5 Dec): several documents approved together on a computer send one more `approve_on_phone` alert with
     * `about` = `approvals` and a mark that stands for no document. Fixed words without a number (any count comes
     * from `phone_pending`); the tap opens Inbox's list, never one item; the mark is not counted among what waits.
     */
    const val SEVERAL_WORDS = "Several approvals wait on your phone"
    const val SEVERAL_REMINDER = "Reminder: several approvals are still waiting"

    /** The Several alert's mark when its signal carried none that can be used. */
    private val NO_ITEM = "0".repeat(32)

    /**
     * One signal in, the new state and what to do out. The server's kinds (the owner's shapes of 28 November 2026,
     * `v: 2`: a kind, `mark`, and `about` when the server has a code):
     * `approval`, `verify` (something waits for a decision), `hr_confirm` (a project manager's own day waits for HR: rings and
     * leads to Inbox like an approval), `approve_on_phone` (P183: pressed on a computer, sent here;
     * fixed words, rings like an approval), `returned` (something came back to its sender, shown
     * as "rejected"), `given` and `overdue` (work for the person, under Tasks), `reminder`, `remove`. `message` and `mail` are for the chat and mail senders. `notice` is
     * not used: the owner said on 28 November 2026 that no notice signal comes from the server; a notice arrives
     * as a chat alert for the Notices room. `access_changed` (P396): the person's own access changed.
     * `test` is the phone's own. `read` (with `what`: chat, mail or notice) says that something was read elsewhere.
     * The chat server's own sender does not use these kinds; its shape is read by [chatPush].
     */
    fun handle(data: Map<String, String>, state: AlertState): Pair<AlertState, AlertAction> {
        val kind = data["kind"] ?: chatPush(data)
        when (kind) {
            "approval", "verify", "hr_confirm", "approve_on_phone" -> {
                // Several at once: its mark is no item's, so nothing is counted or opened by it.
                if (kind == "approve_on_phone" && data["about"] == "approvals") {
                    val mark = mark(data)
                    // The same alert sent twice rings once.
                    if (mark != null && mark == state.several) return state to AlertAction.Ignore
                    return state.copy(several = mark ?: NO_ITEM) to AlertAction.Show(Slot.DECIDE, SEVERAL_WORDS, Strength.RING)
                }
                val mark = mark(data)
                val deciding = if (mark == null || state.deciding.size >= MAX_MARKS) state.deciding else state.deciding + mark
                // A signal without a usable mark still rings: a real approval is never dropped for a missing field.
                // When this is the only thing waiting, the alert says its kind and can lead straight to it.
                val only = mark != null && deciding == setOf(mark) && state.several == null
                val words = when {
                    // P183: several wait; one more alert never narrows that to one item or a number.
                    state.several != null -> SEVERAL_WORDS
                    // P183: fixed words, whatever `about` says; with others waiting, the count as for any approval.
                    kind == "approve_on_phone" && (only || deciding.isEmpty()) -> FROM_COMPUTER_WORDS
                    only || deciding.isEmpty() -> about(data)?.words ?: waitingWords(1)
                    else -> waitingWords(deciding.size)
                }
                // An alert is shown as it comes, whatever was removed before it (the owner, 2 Dec): `waiting` corrects the list.
                return state.copy(deciding = deciding, seqs = seqs(state, mark.takeIf { it in deciding }, data)) to AlertAction.Show(Slot.DECIDE, words, Strength.RING, item = mark.takeIf { only }, about = about(data).takeIf { only })
            }
            "returned" -> {
                val mark = mark(data)
                val rejected = if (mark == null || state.rejected.size >= MAX_MARKS) state.rejected else state.rejected + mark
                // The only one: a tap opens it in Inbox, where "what waits for me" lists it by the same mark (b11).
                val only = mark != null && rejected == setOf(mark)
                return state.copy(rejected = rejected, seqs = seqs(state, mark.takeIf { it in rejected }, data)) to AlertAction.Show(Slot.REJECTED, rejectedWords(rejected.size), Strength.ALERT, item = mark.takeIf { only }, about = about(data).takeIf { only })
            }
            // Work for the person (the owner, 29 Nov: Tasks, normal sound, never a ring). "What waits for me" does not
            // list work, so the tap leads to Tasks, not to one task.
            "given", "overdue" -> {
                val mark = mark(data)
                val work = if (mark == null || state.work.size >= MAX_MARKS) state.work else state.work + mark
                return state.copy(work = work, seqs = seqs(state, mark.takeIf { it in work }, data)) to AlertAction.Show(Slot.WORK, workWords(work.size, kind), Strength.ALERT)
            }
            "reminder" -> {
                val count = number(data["count"], MAX_COUNT) ?: return state to AlertAction.Ignore
                if (count == 0) return state to AlertAction.Ignore
                return state to AlertAction.Show(Slot.DECIDE, reminderWords(count, number(data["oldest_hours"], MAX_HOURS)), Strength.RING)
            }
            "remove" -> {
                val mark = mark(data) ?: return state to AlertAction.Ignore
                // The owner's S5 (2 Dec): a lower `seq` than the shown alert's is a late removal of an earlier alert: ignored.
                // Equal or higher removes; none, or an alert shown without one, applies as before. A damaged `seq` never
                // removes anything (fail safe: an alert too many, never one lost).
                when (val seq = seq(data)) {
                    Seq.Damaged -> return state to AlertAction.Ignore
                    is Seq.Of -> state.seqs[mark]?.let { shown -> if (seq.value < shown) return state to AlertAction.Ignore }
                    Seq.None -> Unit
                }
                val seqs = state.seqs - mark
                return when (mark) {
                    // P183: the Several alert goes; what is counted stays as it is.
                    state.several -> state.copy(several = null, seqs = seqs) to if (state.deciding.isEmpty()) AlertAction.Remove(Slot.DECIDE) else AlertAction.Show(Slot.DECIDE, waitingWords(state.deciding.size), Strength.QUIET)
                    in state.deciding -> {
                        val left = state.deciding - mark
                        // P183: one of several was decided; others may still wait, so the Several alert stays until
                        // Inbox reads `phone_pending` (empty: its removal).
                        state.copy(deciding = left, seqs = seqs) to when {
                            state.several != null -> AlertAction.Show(Slot.DECIDE, SEVERAL_WORDS, Strength.QUIET)
                            left.isNotEmpty() -> AlertAction.Show(Slot.DECIDE, waitingWords(left.size), Strength.QUIET)
                            else -> AlertAction.Remove(Slot.DECIDE)
                        }
                    }
                    in state.rejected -> {
                        val left = state.rejected - mark
                        state.copy(rejected = left, seqs = seqs) to if (left.isEmpty()) AlertAction.Remove(Slot.REJECTED) else AlertAction.Show(Slot.REJECTED, rejectedWords(left.size), Strength.QUIET)
                    }
                    in state.work -> {
                        val left = state.work - mark
                        state.copy(work = left, seqs = seqs) to if (left.isEmpty()) AlertAction.Remove(Slot.WORK) else AlertAction.Show(Slot.WORK, workWords(left.size), Strength.QUIET)
                    }
                    else -> state to AlertAction.Ignore
                }
            }
            "message" -> {
                // Without a `kind` only the room ID that [chatPush] checked counts, never a `room` beside it.
                val room = reference(data["room"].takeIf { "kind" in data } ?: data["room_id"])
                // One alert for all chats, counting the chats, not the messages. A chat without a number counts once.
                val chats = if (state.chats.size >= MAX_MARKS) state.chats else state.chats + (room?.let { fingerprint(it) } ?: "?")
                // A message in a busy room makes no sound; one to me alone, or one that names me, does.
                // The chat sender marks it itself: `prio` is "high" for those and "normal" for a busy room.
                val strength = if (data["prio"] == "normal") Strength.QUIET else Strength.ALERT
                return state.copy(chats = chats) to AlertAction.Show(Slot.MESSAGE, chatWords(chats.size), strength, item = room.takeIf { chats.size == 1 })
            }
            "mail" -> {
                // The sender's own count wins; without one (the owner's mail sender sends none), each signal is one more.
                val count = number(data["count"], MAX_COUNT) ?: (state.mails + 1).coerceAtMost(MAX_COUNT)
                if (count == 0) return state.copy(mails = 0) to AlertAction.Remove(Slot.MAIL)
                // The owner's mail shape (P149): `sound` is `normal` or `silent`. Only `normal` makes a sound, and only
                // when the count went up; a missing or unknown one stays quiet, as before.
                val strength = if (data["sound"] == "normal" && count > state.mails) Strength.ALERT else Strength.QUIET
                return state.copy(mails = count) to AlertAction.Show(Slot.MAIL, mailWords(count), strength, item = reference(data["mail"]).takeIf { count == 1 })
            }
            "notice" -> {
                val count = number(data["count"], MAX_COUNT) ?: (state.notices + 1).coerceAtMost(MAX_COUNT)
                if (count == 0) return state.copy(notices = 0) to AlertAction.Remove(Slot.NOTICE)
                return state.copy(notices = count) to AlertAction.Show(Slot.NOTICE, noticeWords(count), Strength.QUIET)
            }
            // Read here or on another device: the alert goes, or its count goes down without a sound. A `read` without
            // `what` is ignored, also the owner's mail `read` (P149) that has only `mark` today: `what: "mail"` was
            // asked for (ML-A1). Nothing is guessed from the mark.
            "read", "read-chat" -> when (if (kind == "read-chat") "chat" else data["what"]) {
                "chat" -> {
                    val room = reference(data["room"].takeIf { "kind" in data })
                    val left = if (room == null) emptySet() else state.chats - fingerprint(room)
                    return state.copy(chats = left) to if (left.isEmpty()) AlertAction.Remove(Slot.MESSAGE) else AlertAction.Show(Slot.MESSAGE, chatWords(left.size), Strength.QUIET)
                }
                "mail" -> return state.copy(mails = 0) to AlertAction.Remove(Slot.MAIL)
                "notice" -> return state.copy(notices = 0) to AlertAction.Remove(Slot.NOTICE)
                else -> return state to AlertAction.Ignore
            }
            // P396: nothing in the signal is read. Information: no sound, as a notice.
            ACCESS_CHANGED -> return state to AlertAction.Show(Slot.ACCESS, ACCESS_WORDS, Strength.QUIET)
            "test" -> return state to AlertAction.Show(Slot.DECIDE, TEST_WORDS, Strength.RING, test = true)
            else -> return state to AlertAction.Ignore
        }
    }
}

/**
 * Phone makers whose own battery rules can stop alerts while the app is closed (b11, 2 Dec 2026). The steps are the
 * app's own words for where the switches are on each maker's phones; the names of the switches differ between
 * versions, so each step names what to look for. Never a promise that alerts will then arrive.
 */
enum class Maker(val steps: List<String>) {
    SAMSUNG(
        listOf(
            "Settings, Apps, this app, Battery: choose Unrestricted.",
            "Settings, Battery (or Battery and device care), Background usage limits: this app must not be in \"Sleeping apps\" or \"Deep sleeping apps\". Remove it there if it is.",
        ),
    ),
    XIAOMI(
        listOf(
            "Settings, Apps, Manage apps, this app: switch Autostart on.",
            "On the same page, Battery saver (or Battery): choose No restrictions.",
        ),
    ),
    OPPO(
        listOf(
            "Settings, Apps, App management, this app: switch Auto launch on (on some phones it is under Battery usage, \"Allow auto launch\").",
            "On the same page, Battery usage: allow background activity.",
        ),
    ),
    VIVO(
        listOf(
            "Settings, Battery, Background power consumption management: choose Allow for this app.",
            "Settings, Apps (or i Manager), Autostart: switch this app on.",
        ),
    ),
    OTHER(listOf("Settings, Apps, this app, Battery: choose Unrestricted or Not optimised.")),
    ;

    companion object {
        /** From the phone's `Build.MANUFACTURER` and `Build.BRAND`: POCO and Redmi phones name Xiaomi as their maker. */
        fun of(manufacturer: String?, brand: String?): Maker {
            val names = listOfNotNull(manufacturer, brand).map { it.trim().lowercase() }
            return when {
                names.any { it == "samsung" } -> SAMSUNG
                names.any { it in setOf("xiaomi", "redmi", "poco") } -> XIAOMI
                names.any { it in setOf("oppo", "realme", "oneplus") } -> OPPO
                names.any { it in setOf("vivo", "iqoo") } -> VIVO
                else -> OTHER
            }
        }
    }
}

/**
 * b129: "Remind me later" for one thing that rang alone: the server's mark (opaque), when it rings again (ms since 1970)
 * and its sort (the app's own code). Kept on the phone beside the alerts' marks; it names nothing.
 */
/** b132: [times] is how many reminders this thing has had (set or rung), 1 to [Snoozes.MAX_TIMES]. */
data class Snooze(val mark: String, val at: Long, val about: About? = null, val times: Int = 1)

/**
 * b129: the reminders of single things (one alarm each). Several things that rang together keep the list's one reminder
 * ([Alerts.remind]). A reminder goes when its thing is decided, leaves the list, or at sign-out.
 *
 * b132 (MD, 18 Dec 2026): at most [MAX_TIMES] reminders per thing. After the second has rung the thing stays in Inbox
 * under "Needs you now", shown as overdue ([spent]), and cannot be reminded of again ([add] refuses).
 */
object Snoozes {
    /** The most things reminded of one by one; past it, the list's own reminder is used. */
    const val MAX = 20

    /** The most reminders of one thing (MD, 18 Dec 2026). */
    const val MAX_TIMES = 2

    /** The overdue row's words, after the last reminder rang. */
    const val OVERDUE = "Overdue: reminded twice, still waiting"

    private val MARK = Regex("[0-9a-f]{32}")

    /** Only a server mark can be reminded of on its own: the reminder opens the thing by it. */
    fun ok(mark: String?): Boolean = mark != null && MARK.matches(mark)

    /** One kept entry: "mark=at=about=times" (about may be empty). */
    fun write(snooze: Snooze): String = "${snooze.mark}=${snooze.at}=${snooze.about?.code.orEmpty()}=${snooze.times}"

    /**
     * The kept entries. One that cannot be read is dropped: a reminder too few, never one for a wrong thing (the thing
     * itself still waits in Inbox). More than [MAX] still to ring: the soonest are kept; every spent (overdue) entry is
     * kept besides, as [add] does not count them (b132 review). An entry of b129 (three parts) counts as one reminder.
     */
    fun read(entries: Set<String>, nowMs: Long): Map<String, Snooze> = entries.mapNotNull { entry ->
        val parts = entry.split('=')
        val at = parts.getOrNull(1)?.takeIf { it.length <= 19 && it.isNotEmpty() && it.all { c -> c in '0'..'9' } }?.toLongOrNull()
        val times = if (parts.size == 3) 1 else parts.getOrNull(3)?.toIntOrNull()?.takeIf { it in 1..MAX_TIMES }
        if (parts.size !in 3..4 || !ok(parts[0]) || at == null || at <= 0L || times == null) null else Snooze(parts[0], at, About.of(parts[2]), times)
    }.partition { spent(it, nowMs) }.let { (spent, live) -> spent + live.sortedBy { it.at }.take(MAX) }.associateBy { it.mark }

    /**
     * [kept] with [mark] set to ring at [at]. A reminder set again before it rang is only moved; one set after it rang
     * counts as the next (b132). Null when [mark] is no server mark, [MAX] others are kept already, or the thing has had
     * its [MAX_TIMES] reminders.
     */
    fun add(kept: Map<String, Snooze>, mark: String?, at: Long, about: About?, nowMs: Long): Map<String, Snooze>? {
        // b132 (review): only things still to be reminded of take the MAX places; spent (overdue) ones do not.
        if (mark == null || !ok(mark) || (mark !in kept && kept.values.count { !spent(it, nowMs) } >= MAX)) return null
        val had = kept[mark]
        if (!mayRemind(had, nowMs)) return null
        val times = if (had == null) 1 else if (had.at > nowMs) had.times else had.times + 1
        return kept + (mark to Snooze(mark, at, about, times))
    }

    /** Whether one more reminder of this thing may be set: none kept, one still to ring, or fewer than [MAX_TIMES] rung. */
    fun mayRemind(snooze: Snooze?, nowMs: Long): Boolean = snooze == null || snooze.at > nowMs || snooze.times < MAX_TIMES

    /** b132: the last reminder rang ([at] passed, [MAX_TIMES] had): the thing is overdue, listed under "Needs you now". */
    fun spent(snooze: Snooze, nowMs: Long): Boolean = snooze.times >= MAX_TIMES && snooze.at <= nowMs

    /** The server's day window for reminders: from [DAY_FROM] o'clock until [DAY_UNTIL] o'clock. */
    const val DAY_FROM = 7
    const val DAY_UNTIL = 21

    /**
     * P320 (Opus review): an automatic reminder (the second, set by itself) keeps the server's day window: one that would
     * ring before 07:00 or from 21:00 rings at the next 07:00 instead. The first, which the person asked for, rings when asked.
     */
    fun inDay(at: Long, zone: ZoneId = ZoneId.systemDefault()): Long {
        val time = Instant.ofEpochMilli(at).atZone(zone)
        val open = time.toLocalDate().atTime(DAY_FROM, 0).atZone(zone)
        return when {
            time.hour < DAY_FROM -> open
            time.hour >= DAY_UNTIL -> open.plusDays(1)
            else -> time
        }.toInstant().toEpochMilli()
    }

    /** b132: after a reminder rang: the next one, or null when the thing had its last (it is kept, as [spent]). */
    fun rang(snooze: Snooze, nextAt: Long): Snooze? = if (snooze.times < MAX_TIMES) snooze.copy(at = nextAt, times = snooze.times + 1) else null

    /**
     * The mark whose reminder a signal ends: a `remove` that took it off what waits. A late removal (a lower `seq`) leaves
     * it waiting, so its reminder stays; a damaged `seq` ends nothing (an alert too many, never one lost).
     */
    fun endedBy(data: Map<String, String>, before: AlertState, after: AlertState): String? {
        if (data["kind"] != "remove") return null
        val mark = data["mark"]?.takeIf { ok(it) } ?: return null
        if (mark in after.deciding) return null
        if (mark !in before.deciding && Alerts.seq(data) is Alerts.Seq.Damaged) return null
        return mark
    }

    /** The reminder of one thing: rings with fixed words, names nothing, and its tap opens that thing. */
    fun due(snooze: Snooze): AlertAction.Show =
        AlertAction.Show(Slot.DECIDE, Alerts.reminderWords(1, null), Strength.RING, item = snooze.mark, about = snooze.about)

    /** Inbox's line: "Rings again at 15:40", or with the day when that is not today ("Rings again on 18-Dec 00:40"). */
    fun ringsAgain(at: java.time.LocalDateTime, now: java.time.LocalDateTime): String =
        if (at.toLocalDate() == now.toLocalDate()) "Rings again at ${Format.time(at)}" else "Rings again on ${Format.dayTime(at)}"

    /** b132: the ring page's line after "Remind me": "Will ring again at 15:40". */
    fun willRingAgain(at: java.time.LocalDateTime, now: java.time.LocalDateTime): String = ringsAgain(at, now).replaceFirst("Rings", "Will ring")
}

/** P334: the app's one line before Android's own battery question. */
const val BATTERY_ASK = "Allow the app to run in the background, so approval alerts and check-ins arrive."

/** P334: the battery card on Cockpit ([BatteryStep.CARD]). */
const val BATTERY_CARD_TITLE = "Battery setting for alerts"
const val BATTERY_CARD_TEXT = "This phone may stop the app to save battery, and then you can miss alerts for approvals."
const val BATTERY_CARD_LATER = "Not now"

/** P334: what the first page after sign-in says about the battery, one at a time: Android's question, then the card. */
enum class BatteryStep { ASK, CARD }

/**
 * P334 (the owner and the MD, 21 December 2026). [asked]: Android's own question was asked on this phone; it is asked
 * once, on every maker's phone, and not where Android already leaves the app alone ([batteryFree]). [cardDone]: the card
 * was answered. The card is only for the makers with a switch of their own (Autostart), which Android's question does not
 * touch, so it comes after "Allow" too: it never looks at [batteryFree].
 */
fun batteryStep(maker: Maker, batteryFree: Boolean, asked: Boolean, cardDone: Boolean): BatteryStep? = when {
    !asked && !batteryFree -> BatteryStep.ASK
    !cardDone && maker in setOf(Maker.XIAOMI, Maker.OPPO, Maker.VIVO) -> BatteryStep.CARD
    else -> null
}
