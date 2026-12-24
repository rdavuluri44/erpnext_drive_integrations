package com.example.erp.core

import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Base64

/*
 * The number-check receiver phone (S6 / P213, option A: MD, 10 December 2026; API.md "number_check_receive and
 * number_check_receiver_beat", "number_check_receiver_key_challenge and _register"). The admin names a few people's
 * own Android key phones as receivers (`bootstrap` `granted` `{module: number_receiver}`). Such a phone registers a
 * second key of its own, once, while its person is signed in: EC P-256 in the phone's chip, no fingerprint needed (so
 * it signs while the phone is locked), with the server's challenge inside its attestation. Every check-in and every
 * hand-over of a received code SMS is then signed by that key over a fixed first line and the canonical JSON of
 * exactly the fields sent, byte for byte as the server writes it (`number_check_rules._canonical`: keys sorted, `,`
 * and `:` only, only `"`, `\` and U+0000 to U+001F escaped, everything else as itself in UTF-8). These rules only
 * build what is signed and sent and read the answers; the server decides every call.
 *
 * Path table (one test per row in NumberReceiverTest, named by its number):
 *
 * | #    | Part                | Valid row                                                      | Invalid row / edge                                  |
 * |------|---------------------|----------------------------------------------------------------|-----------------------------------------------------|
 * | NR1  | the canonical JSON  | the server's own test vectors (test_the_signed_bytes), byte    | a lone surrogate in any text: null, nothing signed  |
 * |      |                     | for byte: `/`, DEL, C1, U+2028/9, `< > & = '` and non-ASCII    | (the server refuses it `receiver_signature_bad`); a |
 * |      |                     | as themselves; `\b \f \n \r \t`, other controls `\u00xx` lower | value of another kind (a decimal): null             |
 * | NR2  | the signed bytes    | `unformat-number_check_receive-v1\n` / `..._receiver_beat-v1\n`| one prefix can never stand for the other            |
 * |      |                     | + the canonical JSON of exactly the four fields                |                                                     |
 * | NR3  | sent_at, received_at| UTC, whole seconds, `2026-12-05T06:10:00Z`                     | milliseconds dropped, never rounded up              |
 * | NR4  | what is sent        | the fields signed, exactly as signed (absent: null), with      | a request ID the server would refuse: nothing       |
 * |      |                     | `signature` base64url without padding                          |                                                     |
 * | NR5  | the challenge       | standard base64, 16 to 256 bytes; `expires_in_s` a whole > 0   | anything else: null (nothing is made)               |
 * | NR6  | the chain           | a JSON list, leaf first, standard base64 DER, 1 to 10 items    | none or more than 10: null                          |
 * | NR7  | the check-in answer | ok, every_s > 0, silent_after_s, word (letters), state         | any field missing or damaged: null (unreadable)     |
 * | NR8  | an SMS of ours      | the word, one space, 8 code letters, then no letter or digit,  | longer than 500 characters, another word, a code    |
 * |      |                     | any case (ASCII only), at most 500 characters                  | letter outside the alphabet: not ours, never sent   |
 * | NR9  | refusals            | each receiver code its plain words and what the app does next  | an unknown code: the general answer's words         |
 * |      |                     | by itself (set the key up again, wait, stop and read again)    | (`HrRead.why`), never a guess                       |
 * | NR10 | an SMS heard        | one sender, its parts joined in order, ours ([ours]): kept     | no sender, no text, not ours: dropped on the spot,  |
 * |      |                     | with its own request ID and the time it arrived                | nothing kept or counted                             |
 * | NR11 | what waits          | at most 20, none older than 24 hours (the server matches late  | the 21st: the oldest goes; past 24 h: gone          |
 * |      |                     | messages up to 24 h); oldest first; the same ID on every try;  |                                                     |
 * |      |                     | a clock now behind the time heard (a restart): kept            |                                                     |
 * | NR12 | a hand-over answer  | 2xx ok: sent (gone); no connection, 5xx, 429, in_progress, an  | a refusal no resend can mend (an old app, a request |
 * |      |                     | unsafe connection: kept, sent again by itself with the same ID;| ID refused): dropped; not a receiver now: kept      |
 * |      |                     | an unknown key: set up again, then the same message again      | until the grant goes (then everything goes)         |
 * | NR13 | the screen's count  | "1 message waits to be handed over." / "2 messages wait ..."   | 0: nothing said; never a sender or a text           |
 */

/** What the app does by itself after an answer (no person taps "Try again" where sending again is safe). */
enum class ReceiverNext {
    /** Done: nothing more. */
    NONE,

    /** Make and register the receiver key again (signed in only), then send again. */
    REGISTER,

    /** Send again by itself later (the next check-in, or after a while): safe, the same request counts once. */
    LATER,

    /** Stop and read `bootstrap` again: the admin may have switched this receiver off. */
    REREAD,

    /** Stop: only a person can change this (update the app, another phone). */
    STOP,
}

/** NR10: one SMS of ours waiting to be handed over: exactly as it arrived, its own request ID, and when it arrived (ms). */
data class Heard(val sender: String, val text: String, val receivedAt: String, val requestId: String, val heardMs: Long)

/** NR12: what one hand-over's answer means for the message. */
enum class Handed { SENT, KEEP, DROP, REGISTER, STOP }

/** One answer in the person's words, and what the app does next by itself. */
data class ReceiverSaid(val ok: Boolean, val words: String, val next: ReceiverNext)

/** `number_check_receiver_key_challenge`'s answer: the bytes to put in the key's attestation. */
class ReceiverChallenge(val challenge: ByteArray, val expiresInS: Long)

/** `number_check_receiver_beat`'s answer. [state] `testing` or `confirmed`. [keepMs]: `keep_s` (P310), else [NumberReceiver.KEEP_MS]. */
data class ReceiverBeat(val everyS: Long, val silentAfterS: Long, val word: String, val state: String, val keepMs: Long = NumberReceiver.KEEP_MS)

object NumberReceiver {
    const val RECEIVE = "erpnext_drive_integrations.phone_app.api.number_check_receive"
    const val BEAT = "erpnext_drive_integrations.phone_app.api.number_check_receiver_beat"
    const val CHALLENGE = "erpnext_drive_integrations.phone_app.api.number_check_receiver_key_challenge"
    const val REGISTER = "erpnext_drive_integrations.phone_app.api.number_check_receiver_key_register"

    /** NR2: the fixed first lines (`presence_rules.message`): a check-in can never pass as a hand-over. */
    const val RECEIVE_PREFIX = "unformat-number_check_receive-v1\n"
    const val BEAT_PREFIX = "unformat-number_check_receiver_beat-v1\n"

    /** NR8: the server's `ALPHABET`, `CODE_LENGTH` and `TEXT_MAX` (`number_check_rules`). */
    const val ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    const val CODE_LENGTH = 8
    const val TEXT_MAX = 500

    private const val CHAIN_MAX = 10
    private val STATES = setOf("testing", "confirmed")

    /**
     * NR1: the server's `json.dumps(fields, sort_keys=True, separators=(',', ':'), ensure_ascii=False)` as UTF-8. Values:
     * null, a text, a whole number or true/false. Null when a value cannot be written so (a lone surrogate, another kind).
     */
    fun canonical(fields: Map<String, Any?>): ByteArray? {
        val out = StringBuilder("{")
        for ((index, key) in fields.keys.sorted().withIndex()) {
            if (index > 0) out.append(',')
            if (!quote(key, out)) return null
            out.append(':')
            when (val value = fields[key]) {
                null -> out.append("null")
                is Boolean -> out.append(value)
                is Int, is Long -> out.append(value)
                is String -> if (!quote(value, out)) return null
                else -> return null
            }
        }
        return out.append('}').toString().toByteArray(Charsets.UTF_8)
    }

    /** One JSON text, escaped as Python's `json` does with `ensure_ascii=False`; false for a lone surrogate. */
    private fun quote(text: String, out: StringBuilder): Boolean {
        out.append('"')
        var i = 0
        while (i < text.length) {
            val c = text[i]
            when {
                c.isHighSurrogate() -> {
                    if (i + 1 >= text.length || !text[i + 1].isLowSurrogate()) return false
                    out.append(c).append(text[i + 1])
                    i++
                }
                c.isLowSurrogate() -> return false
                c == '"' -> out.append("\\\"")
                c == '\\' -> out.append("\\\\")
                c == '\b' -> out.append("\\b")
                c == '\u000C' -> out.append("\\f")
                c == '\n' -> out.append("\\n")
                c == '\r' -> out.append("\\r")
                c == '\t' -> out.append("\\t")
                c < ' ' -> out.append("\\u00").append(HEX[c.code shr 4]).append(HEX[c.code and 15])
                else -> out.append(c)
            }
            i++
        }
        out.append('"')
        return true
    }

    private const val HEX = "0123456789abcdef"

    private fun prefixed(prefix: String, document: ByteArray?): ByteArray? = document?.let { prefix.toByteArray(Charsets.UTF_8) + it }

    /** NR2: what the receiver key signs for one hand-over; null when it cannot be signed. */
    fun receiveBytes(sender: String, text: String, receivedAt: String?, requestId: String): ByteArray? =
        prefixed(RECEIVE_PREFIX, canonical(mapOf("received_at" to receivedAt, "request_id" to requestId, "sender" to sender, "text" to text)))

    /**
     * NR2: what the receiver key signs for one check-in. The app sends every field as text (its calls carry text
     * only), so the battery is signed as the text sent ("41"), exactly as the server reads it back.
     */
    fun beatBytes(batteryPct: Any?, charging: Any?, requestId: String, sentAt: String): ByteArray? =
        prefixed(BEAT_PREFIX, canonical(mapOf("battery_pct" to batteryPct, "charging" to charging, "request_id" to requestId, "sent_at" to sentAt)))

    private val UTC: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss'Z'").withZone(ZoneOffset.UTC)

    /** NR3: a moment in the server's form, UTC, whole seconds (milliseconds dropped). */
    fun utc(epochMs: Long): String = UTC.format(Instant.ofEpochSecond(Math.floorDiv(epochMs, 1000L)))

    /** The signature as the server reads it: base64url without padding. */
    fun signature(der: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(der)

    /** NR4: one check-in's fields, exactly as signed. Null when the request ID is not one the server takes. */
    fun beatArgs(batteryPct: String?, charging: String?, requestId: String, sentAt: String, signature: String): Map<String, String?>? {
        if (!Requests.valid(requestId)) return null
        return mapOf("battery_pct" to batteryPct, "charging" to charging, "request_id" to requestId, "sent_at" to sentAt, "signature" to signature)
    }

    /** NR4: one hand-over's fields, exactly as signed. Null when the request ID is not one the server takes. */
    fun receiveArgs(sender: String, text: String, receivedAt: String?, requestId: String, signature: String): Map<String, String?>? {
        if (!Requests.valid(requestId)) return null
        return mapOf("sender" to sender, "text" to text, "received_at" to receivedAt, "request_id" to requestId, "signature" to signature)
    }

    /** NR5: the challenge answer, read strictly. */
    fun challenge(fields: Map<String, String?>): ReceiverChallenge? {
        val bytes = try {
            Base64.getDecoder().decode(fields["challenge"] ?: return null)
        } catch (e: IllegalArgumentException) {
            return null // not base64: nothing is made
        }
        val seconds = fields["expires_in_s"]?.toLongOrNull()?.takeIf { it > 0 } ?: return null
        return if (bytes.size in 16..256) ReceiverChallenge(bytes, seconds) else null
    }

    /** NR6: `number_check_receiver_key_register`'s `chain`: a JSON list, leaf first, standard base64 DER each. */
    fun registerArgs(chain: List<ByteArray>): Map<String, String?>? {
        if (chain.isEmpty() || chain.size > CHAIN_MAX || chain.any { it.isEmpty() }) return null
        return mapOf("chain" to chain.joinToString(",", "[", "]") { "\"" + Base64.getEncoder().encodeToString(it) + "\"" })
    }

    /** NR7: the check-in answer, read strictly; null when any part cannot be read. */
    fun beat(fields: Map<String, String?>): ReceiverBeat? {
        if (fields["ok"] != "true") return null
        val every = fields["every_s"]?.toLongOrNull()?.takeIf { it > 0 } ?: return null
        val silent = fields["silent_after_s"]?.toLongOrNull()?.takeIf { it > 0 } ?: return null
        val word = fields["word"]?.takeIf { it.isNotEmpty() && it.all { c -> c in 'A'..'Z' } } ?: return null
        val state = fields["state"]?.takeIf { it in STATES } ?: return null
        // P310: the server's `number_check_late_hours` (1 to 72 h); missing (an older server) or out of range: 24 h.
        val keep = fields["keep_s"]?.toLongOrNull()?.takeIf { it in 3_600L..72 * 3_600L }?.let { it * 1_000 } ?: KEEP_MS
        return ReceiverBeat(every, silent, word, state, keep)
    }

    private fun upper(c: Char): Char = if (c in 'a'..'z') c - 32 else c

    /**
     * NR8 (RV-S2): whether an SMS is one of ours, as the server's `leading_code` reads it: [word], one space, 8 letters
     * of the alphabet, then no letter or digit; any case, ASCII only; at most 500 characters (counted as the server
     * counts them). Any other SMS stays on the phone. Plain steps, no regex (E20).
     */
    fun ours(text: String, word: String): Boolean {
        if (word.isEmpty() || text.codePointCount(0, text.length) > TEXT_MAX) return false
        val start = word.length + 1
        if (text.length < start + CODE_LENGTH) return false
        if (!word.indices.all { upper(text[it]) == word[it] } || text[word.length] != ' ') return false
        if (!(start until start + CODE_LENGTH).all { upper(text[it]) in ALPHABET }) return false
        val after = text.getOrNull(start + CODE_LENGTH) ?: return true
        return !(after in 'A'..'Z' || after in 'a'..'z' || after in '0'..'9')
    }

    /** The server's fixed word (`WORD`), used until a check-in answer gives it. */
    const val WORD = "VERIFY"
    const val MOST_WAITING = 20
    const val KEEP_MS = 24 * 3_600_000L

    /**
     * NR10: one broadcast's message: one [sender] and its [parts] in order. Kept only when it is ours ([ours]); every
     * other message is dropped here, never kept, logged or counted. [requestId] is the message's own, for every try.
     */
    fun heard(sender: String?, parts: List<String?>, word: String, nowMs: Long, requestId: String): Heard? {
        if (sender.isNullOrEmpty() || parts.isEmpty() || parts.any { it == null }) return null
        val text = parts.joinToString("")
        if (!ours(text, word) || !Requests.valid(requestId)) return null
        return Heard(sender, text, utc(nowMs), requestId, nowMs)
    }

    /** NR11: what waits, oldest first: [new] added, at most [MOST_WAITING], none older than [keepMs] (the server's `keep_s`). */
    fun keep(waiting: List<Heard>, new: Heard?, nowMs: Long, keepMs: Long = KEEP_MS): List<Heard> =
        // A clock now behind the time heard (a negative age) keeps them.
        (waiting + listOfNotNull(new)).filter { nowMs - it.heardMs < keepMs }.sortedBy { it.heardMs }.takeLast(MOST_WAITING)

    /** NR12: a hand-over's answer. */
    fun handed(reply: Reply): Handed {
        if (reply is Reply.Answer && reply.status in 200..299) return if (reply.fields["ok"] == "true") Handed.SENT else Handed.KEEP
        if (reply is Reply.Unsafe || reply is Reply.NoConnection) return Handed.KEEP
        if ((reply as Reply.Answer).fields["code"] == "in_progress" || reply.status == 408 || reply.status == 409) return Handed.KEEP
        return when (refused(reply).next) {
            ReceiverNext.REGISTER -> Handed.REGISTER
            ReceiverNext.LATER, ReceiverNext.NONE -> Handed.KEEP
            ReceiverNext.REREAD -> Handed.STOP
            ReceiverNext.STOP -> Handed.DROP
        }
    }

    /** NR13: how many wait, never what. */
    fun waitingWords(count: Int): String? = when {
        count <= 0 -> null
        count == 1 -> "1 message waits to be handed over."
        else -> "$count messages wait to be handed over."
    }

    /** P370: messages sealed on this phone that cannot be read, and the question before they are removed. */
    const val UNREADABLE = "Older messages saved on this phone cannot be read, so they cannot be handed over."

    /** [UNREADABLE]; that new ones still go only while the app may receive them ([allowed]). */
    fun unreadableWords(allowed: Boolean): String = if (allowed) "$UNREADABLE New messages are still handed over." else UNREADABLE

    const val REMOVE_UNREADABLE = "Remove the older messages from this phone? They will not be handed over."

    const val ANDROID_WORDS = "Android's question says \"send and view SMS messages\". This app never sends a message and never reads your older ones."
    const val ALLOW = "Allow messages"
    const val NOT_ALLOWED = "This phone cannot hand over any message yet: the app may not receive text messages."
    const val RESTRICTED_TITLE = "If Android says \"Restricted setting\""
    val RESTRICTED_STEPS = listOf(
        "Tap Allow messages once. If Android says \"Restricted setting\", tap OK.",
        "Tap Open this app's settings.",
        "Tap the three dots at the top right, then Allow restricted settings, and confirm with your PIN or fingerprint.",
        "Come back here and tap Allow messages again. Tap Allow.",
    )
    const val OPEN_SETTINGS = "Open this app's settings"

    // Plain truth until the background check-in exists (cleanup 3.58 b): nothing goes while the app is closed or locked.
    const val ON = "Switched on. Keep this app open on this phone: messages are handed over while it is open."
    const val TESTING = "Switched on. The admin still sends this phone its test message."
    const val KEY_AGAIN = "The company system did not know this phone's receiver key. The app is setting up a new one by itself."
    const val CLOCK = "This phone's clock is wrong. Open the phone's Settings, then Date and time, and switch on automatic date and time. The app checks in again by itself."
    const val LATER = "The app tries again by itself in a few minutes."

    /** NR9: a refusal of any receiver call in words, with what the app does next by itself. */
    fun refused(reply: Reply): ReceiverSaid {
        val code = (reply as? Reply.Answer)?.fields?.get("code")
        fun stop(words: String) = ReceiverSaid(false, words, ReceiverNext.STOP)
        fun later(words: String) = ReceiverSaid(false, "$words $LATER", ReceiverNext.LATER)
        return when (code) {
            "receiver_key_needed", "receiver_signature_bad" -> ReceiverSaid(false, KEY_AGAIN, ReceiverNext.REGISTER)
            "challenge_expired" -> ReceiverSaid(false, "Setting up took too long. The app starts again by itself.", ReceiverNext.REGISTER)
            "receiver_clock_wrong" -> ReceiverSaid(false, CLOCK, ReceiverNext.LATER)
            "receiver_signature_needed", "receiver_key_unsupported" -> stop("This copy of the app cannot receive number checks. Update the app.")
            "receiver_key_not_attested" -> stop("This phone did not pass the company's phone check, so it cannot receive number checks. Use an unchanged phone with its newest updates, and tell the admin.")
            "attestation_list_stale" -> later("Phones cannot be checked just now. The admin is told.")
            "attestation_not_configured" -> later("Receiver phones cannot be set up just now. The admin is told.")
            "not_allowed" -> ReceiverSaid(false, "This phone is not a number-check receiver now. Ask the admin.", ReceiverNext.REREAD)
            "send_only" -> ReceiverSaid(false, "Open the app with your fingerprint to set this phone up.", ReceiverNext.REREAD)
            else -> Requests.sentence(code)?.let(::stop) ?: when (val why = HrRead.why(reply)) {
                null -> ReceiverSaid(false, Why.UNREADABLE.sentence, ReceiverNext.LATER)
                Why.NO_CONNECTION -> later("No connection.")
                Why.SERVER_FAILED, Why.SLOW_DOWN -> later("The company system could not answer just now.")
                Why.CLOCK_WRONG -> ReceiverSaid(false, CLOCK, ReceiverNext.LATER)
                Why.SIGNED_OUT, Why.SWITCHED_OFF, Why.NOT_ALLOWED -> ReceiverSaid(false, why.sentence, ReceiverNext.REREAD)
                else -> stop(why.sentence) // not safe, not offered, unreadable: a person looks at it
            }
        }
    }
}
