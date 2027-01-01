package com.example.erp.app

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import com.example.erp.core.AdminLists
import com.example.erp.core.Format
import com.example.erp.core.NumberCheck
import com.example.erp.core.Outcome
import com.example.erp.core.Presence
import com.example.erp.core.ReceiverRow
import com.example.erp.core.ReceiverStep
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.Tone
import java.time.LocalDateTime
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private fun details(row: ReceiverRow): String {
    val now = LocalDateTime.now()
    return listOfNotNull(
        AdminLists.numberEnding(row.number),
        AdminLists.batteryWords(row),
        row.lastHeard?.let { "Last check-in: ${Format.dateTime(it, now)}" } ?: "No check-in yet",
        row.lastUsedAt?.let { "Last used for a check: ${Format.dateTime(it, now)}" },
    ).joinToString("\n")
}

/** A receiver step opened: [row] null is a new receiver. */
private class ReceiverOpened(val step: ReceiverStep, val row: ReceiverRow?)

/**
 * Admin: number-check receivers (AD6): each receiver phone, on or off, its state, battery, last check-in and the silent
 * mark (S6, NP-16); only the number's last four digits. "Send the test message" for one that waits for it opens the
 * messaging app with the text ready (the admin presses Send there), then the list is read again. S6 (MD-2): add a
 * receiver, switch one off or on again, each with a reason, signed with the fingerprint and sent once.
 * [hears] as on [ReceiverScreen]: this version hears no number checks, so the page says so and offers only Switch off (a
 * receiver left on is still named to people, whose messages nobody would read).
 */
@Composable
fun ReceiversScreen(server: ServerAdminLists, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, hears: Boolean = false) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    // The receiver whose test message is being asked for; the answer of the last one in words.
    var asking by remember { mutableStateOf<String?>(null) }
    // Read again by itself without a connection or when asked to wait, not while a test message is asked for; no step is open then (one opens
    // only from a list just read). The last answer in words stays.
    val read = rememberListed(version, byItself = asking == null) { server.receivers() }
    var answer by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var opened by remember { mutableStateOf(false) }
    var step by remember { mutableStateOf<ReceiverOpened?>(null) }
    val again: () -> Unit = { answer = null; opened = false; version++ }

    step?.let { open ->
        ReceiverPage(server, open, sign, hears, onBack = { step = null }, onFresh = { step = null; again() })
        return
    }

    fun test(row: ReceiverRow) {
        if (asking != null) return
        asking = row.name
        answer = null
        scope.launch {
            try {
                val (message, problem) = withContext(Dispatchers.IO) { server.testMessage(row.name) }
                answer = when {
                    message == null -> StatusKind.BAD to (problem ?: NumberCheck.BAD_NUMBER)
                    server.openSms(message.to, message.text) -> {
                        opened = true
                        StatusKind.INFO to "Your messaging app opens with the text ready. Press Send there, then come back and read the list again."
                    }
                    else -> StatusKind.BAD to NumberCheck.NO_MESSAGING
                }
            } finally {
                asking = null
            }
        }
    }

    AdminPage(onLeave, "Number-check receivers") {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the receivers.")
            read.value == null -> ListedProblem(read, byItself = asking == null, again = again)
            else -> {
                if (read.problem != null) ListedProblem(read, byItself = asking == null, again = again)
                val list = read.value
                val fresh = read.problem == null && !AdminListIds.sending
                if (!hears) Notice(StatusKind.WARN, RECEIVER_OFF) else {
                    Notice(if (AdminLists.inUse(list) == 0) StatusKind.WARN else StatusKind.OK, AdminLists.header(list))
                    Text("Phones that receive the text messages of number checks.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                }
                answer?.let { (kind, words) -> Notice(kind, words) }
                if (opened) MainButton("Read again", again)
                if (fresh && hears) OutlineButton("Add a receiver phone", { step = ReceiverOpened(ReceiverStep.ADD, null) })
                for (row in list.items) {
                    val (tone, words) = if (!hears && row.enabled) Tone.CARE to "Switched on" else AdminLists.stateWords(row)
                    RowCard(R.drawable.ic_phone, row.person, details(row), pill = adminTone(tone) to words)
                    if (hears) AdminLists.silentWords(row, list)?.let { Status(StatusKind.WARN, it) }
                    if (hears && AdminLists.canTest(row) && read.problem == null) {
                        if (asking == row.name) Status(StatusKind.WAIT, "Asking for the test message.")
                        else OutlineButton("Send the test message to ${row.person}", { test(row) })
                    }
                    if (fresh) for (each in AdminLists.receiverSteps(row).filter { hears || it == ReceiverStep.REMOVE }) {
                        val label = if (each == ReceiverStep.REMOVE) "Switch off ${row.person}" else "Switch on ${row.person} again"
                        OutlineButton(label, { step = ReceiverOpened(each, row) }, danger = each == ReceiverStep.REMOVE)
                    }
                }
            }
        }
    }
}

@Composable
private fun LineField(label: String, value: String, onChange: (String) -> Unit, keyboard: KeyboardType) {
    OutlinedTextField(
        value, onChange, Modifier.fillMaxWidth(), label = { Text(label) }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge,
        keyboardOptions = KeyboardOptions(keyboardType = keyboard), shape = RoundedCornerShape(Look.Corner),
    )
}

/** One receiver step (S6, MD-2): its fields, signed with the fingerprint, sent once; Try again with the same request. */
@Composable
private fun ReceiverPage(server: ServerAdminLists, open: ReceiverOpened, sign: (String, (Boolean, String?) -> Unit) -> Unit, hears: Boolean, onBack: () -> Unit, onFresh: () -> Unit) {
    val scope = rememberCoroutineScope()
    val row = open.row
    val step = open.step
    var user by remember { mutableStateOf("") }
    var number by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var answer by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var done by remember { mutableStateOf(false) }
    var stale by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    var onWay by remember { mutableStateOf(false) }
    var sent by remember { mutableStateOf(false) }
    // A step sent without an answer for good: exactly these fields go again under the same request ID.
    var kept by remember { mutableStateOf<Pair<String, Map<String, String?>>?>(null) }
    val shown = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } }
    val back = { if (!(onWay || AdminListIds.sending)) (if (sent) onFresh() else onBack()) }
    // Review 6 (SD13): a step the outbox still keeps for this receiver (or any kept add, for a new one) is not offered again.
    val held = if (row == null) heldWhere(setOf(AdminLists.RECEIVER_ADD))
    else heldWhere(setOf(AdminLists.RECEIVER_ADD, AdminLists.RECEIVER_REMOVE)) { it["receiver"] == row.name || (row.user != null && it["user"] == row.user) }
    WhenHeldEnds(held && !onWay, onFresh) // not while this page sends: the answer is its own
    // Review 3: Switch on again has its own words; the add words only for a real add.
    val again = step == ReceiverStep.ADD && row != null
    val button = if (again) "Switch on" else step.button
    val title = when {
        row == null -> "Add a receiver phone"
        step == ReceiverStep.REMOVE -> "Switch off ${row.person}"
        else -> "Switch on ${row.person} again"
    }

    fun send(key: String, args: Map<String, String?>) {
        if (asking || onWay || AdminListIds.sending) return
        asking = true
        val who = row?.person ?: args["user"].orEmpty()
        val what = listOfNotNull("$button: $who", args["number"]?.let { AdminLists.numberEnding(it) }, "Reason: ${args["reason"]}").joinToString(". ")
        sign(what) { signed, trouble ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            sent = true
            onWay = true
            // The request ID only now (signed): a step never sent leaves none behind. A retry finds the same one.
            val id = AdminListIds.of(key)
            scope.launch {
                try {
                    val (result, code) = withContext(Dispatchers.IO) { server.send(id, step, args + ("request_id" to id)) }
                    // b113 (SD6): a signed change kept on the phone sends by itself, so no Try again.
                    if (result.kept) {
                        kept = null
                        done = true
                        answer = StatusKind.WAIT to result.sentence
                    } else when (result.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            AdminListIds.forget(key)
                            kept = null
                            done = true
                            val (ok, words) = AdminLists.receiverResult(step, result.fields, again)
                            answer = (if (ok) StatusKind.OK else StatusKind.WARN) to (if (ok && Requests.repeated(result.fields)) SAVED_BEFORE else words)
                        }
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> if (result.unsafe) {
                            AdminListIds.forget(key)
                            kept = null
                            answer = StatusKind.BAD to result.sentence
                        } else {
                            kept = key to args
                            answer = StatusKind.NONE to result.sentence
                        }
                        else -> if (code == "in_progress") {
                            kept = key to args
                            answer = StatusKind.NONE to (AdminLists.receiverRefusal(code) ?: result.sentence)
                        } else {
                            AdminListIds.forget(key)
                            kept = null
                            stale = code == "not_found"
                            answer = StatusKind.BAD to (AdminLists.receiverRefusal(code) ?: result.sentence)
                        }
                    }
                } finally {
                    onWay = false
                }
            }
        }
    }

    AdminPage(back, title) {
        row?.let { Text(AdminLists.numberEnding(it.number), style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
        answer?.let { (kind, words) -> Notice(kind, words) }
        val keptStep = kept
        when {
            onWay || AdminListIds.sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> MainButton("Back to the list", back)
            stale -> MainButton("Read the list again", back)
            held -> Notice(StatusKind.WAIT, com.example.erp.core.SignedDecision.noAnswer())
            keptStep != null -> {
                Text("Reason: ${keptStep.second["reason"]}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                MainButton("Try again", { send(keptStep.first, keptStep.second) })
            }
            else -> {
                if (step == ReceiverStep.REMOVE) Notice(StatusKind.WARN, if (hears) "It stops receiving the text messages of number checks. You can switch it on again later." else "Its number is no longer given to people.")
                else Text("The SIM must be in the person's own Android key phone. It waits for its test message after this.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (step == ReceiverStep.ADD && row == null) LineField("Their sign-in mail address", user, { user = it.take(AdminLists.USER_MAX) }, KeyboardType.Email)
                if (step == ReceiverStep.ADD) LineField("Number of the SIM in their phone", number, { number = it.take(AdminLists.NUMBER_MAX) }, KeyboardType.Phone)
                ReasonField(reason, { reason = Presence.limit(it) }, "Reason (5 to 1,000 characters)")
                if (reason.isNotEmpty()) Presence.reasonProblem(reason)?.let { Status(StatusKind.WARN, it) }
                OutlineButton("$button with your fingerprint", {
                    val args = AdminLists.receiverArgs(step, row, user, number, reason, "")
                    if (args == null) answer = StatusKind.WARN to (AdminLists.receiverProblem(step, row, user, number, reason) ?: Presence.REASON_SHORT)
                    else send(AdminLists.receiverKey(step, row, user, number, reason), args - "request_id")
                }, danger = step == ReceiverStep.REMOVE)
            }
        }
    }
}
