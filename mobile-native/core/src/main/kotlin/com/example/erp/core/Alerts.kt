package com.example.erp.core

import java.security.MessageDigest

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

/** One alert per slot on the phone, with its count. [id] is the phone's number for it; [lead] is where a tap goes. */
enum class Slot(val id: Int, val lead: Lead) {
    DECIDE(1, Lead.INBOX),
    REJECTED(2, Lead.INBOX),
    MESSAGE(3, Lead.CHAT),
    MAIL(4, Lead.MAIL),
    NOTICE(5, Lead.CHAT),

    /** Work given to the person, or overdue (the owner's `given` and `overdue`, 29 Nov): Tasks, normal sound, no ring. */
    WORK(6, Lead.TASKS),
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
     * `approval`, `verify` (something waits for a decision), `approve_on_phone` (P183: pressed on a computer, sent here;
     * fixed words, rings like an approval), `returned` (something came back to its sender, shown
     * as "rejected"), `given` and `overdue` (work for the person, under Tasks), `reminder`, `remove`. `message` and `mail` are for the chat and mail senders. `notice` is
     * not used: the owner said on 28 November 2026 that no notice signal comes from the server; a notice arrives
     * as a chat alert for the Notices room.
     * `test` is the phone's own. `read` (with `what`: chat, mail or notice) says that something was read elsewhere.
     * The chat server's own sender does not use these kinds: it names a room (`room_id`) and gives the unread count
     * (`unread`), so that shape is read too.
     */
    fun handle(data: Map<String, String>, state: AlertState): Pair<AlertState, AlertAction> {
        val kind = data["kind"] ?: when {
            data["unread"] == "0" -> "read-chat"
            "room_id" in data || "event_id" in data -> "message"
            else -> null
        }
        when (kind) {
            "approval", "verify", "approve_on_phone" -> {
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
                val room = reference(data["room"] ?: data["room_id"])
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
                    val room = reference(data["room"])
                    val left = if (room == null) emptySet() else state.chats - fingerprint(room)
                    return state.copy(chats = left) to if (left.isEmpty()) AlertAction.Remove(Slot.MESSAGE) else AlertAction.Show(Slot.MESSAGE, chatWords(left.size), Strength.QUIET)
                }
                "mail" -> return state.copy(mails = 0) to AlertAction.Remove(Slot.MAIL)
                "notice" -> return state.copy(notices = 0) to AlertAction.Remove(Slot.NOTICE)
                else -> return state to AlertAction.Ignore
            }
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
