package com.example.erp.app

import androidx.activity.compose.BackHandler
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
import com.example.erp.core.Approvals
import com.example.erp.core.Attendance
import com.example.erp.core.Inbox
import com.example.erp.core.OtherApprovals
import com.example.erp.core.PendingTeamRequest
import com.example.erp.core.Recovery
import com.example.erp.core.Said
import com.example.erp.core.SignedDecision
import com.example.erp.core.TeamDecisions
import com.example.erp.core.TeamSite
import com.example.erp.core.ThenStep
import com.example.erp.core.WaitingItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * R8: one team request (core `TeamDecisions`, T4 to T8): read again by its name, the worker and both teams shown, and
 * exactly the server's decision (`can_decide`), signed with the fingerprint. Only on a live read: a kept copy decides
 * nothing. Never the web.
 */
@Composable
internal fun TeamRequestPage(
    server: ServerInbox, item: WaitingItem, sign: (String, (Boolean, String?) -> Unit) -> Unit, sending: Boolean, onSending: (Boolean) -> Unit,
    onBack: () -> Unit, onDecided: () -> Unit, onCheckIn: (() -> Unit)?, onSignOut: (() -> Unit)?,
) {
    val scope = rememberCoroutineScope()
    var readCount by remember(item.mark) { mutableIntStateOf(0) }
    var loaded by remember(item.mark) { mutableStateOf(false) }
    // The list as read (null: unreadable), the copy's time when it came from the phone, and the sites' names.
    var rows by remember(item.mark) { mutableStateOf<List<PendingTeamRequest>?>(null) }
    var asOf by remember(item.mark) { mutableStateOf<Long?>(null) }
    var sites by remember(item.mark) { mutableStateOf(emptyList<TeamSite>()) }
    var asking by remember(item.mark) { mutableStateOf(false) }
    var trouble by remember(item.mark) { mutableStateOf<String?>(null) }
    var remark by remember(item.mark) { mutableStateOf("") }
    var said by remember(item.mark) { mutableStateOf<Pair<Boolean, Said>?>(null) }
    // P319: the decision last sent, for its `request_status` and the page's own resend of a `busy` one.
    var sent by remember(item.mark) { mutableStateOf<SentDecision?>(null) }
    var step by remember(item.mark) { mutableStateOf<ThenStep?>(null) }
    var confirm by remember(item.mark) { mutableStateOf(false) }
    // T11: the version a `changed` came back for; a second `changed` on it is the worker's team having moved.
    var changedAt by remember(item.mark) { mutableStateOf<String?>(null) }
    val shown = remember(item.mark) { java.util.concurrent.atomic.AtomicBoolean(true) }
    DisposableEffect(item.mark) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } }
    val back = { if (!sending) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(item.mark, readCount) {
        loaded = false
        val kept = OfflineReads.read({ it != null }) { server.teamRequests() }
        rows = kept.value
        asOf = kept.asOf
        loaded = true
    }
    LaunchedEffect(item.mark, readCount) { sites = OfflineReads.read({ it.isNotEmpty() }) { server.sites() }.value }
    val request = rows?.firstOrNull { it.name == item.name }
    // "I have looked" belongs to one version of one request.
    var seen by remember(item.mark, request?.version) { mutableStateOf(false) }
    val siteLabel = request?.site?.let { name -> sites.firstOrNull { it.name == name }?.label ?: name }

    /** [args] sent under [id]: the first send, and the page's own resend of a `busy` one (SD5: the same request). */
    fun send(approve: Boolean, version: String?, key: String, id: String, args: Map<String, String?>) {
        onSending(true)
        scope.launch {
            try {
                val (result, code) = withContext(Dispatchers.IO) { server.teamDecide(id, args) }
                val answer = TeamDecisions.said(approve, result, code, changedBefore = code == "changed" && changedAt == version)
                if (code == "changed") changedAt = version
                if (!answer.keepId) InboxIds.forget(key)
                step = OtherApprovals.next(code).takeIf { !answer.done }
                said = approve to answer
                if (answer.done || answer.reread) onDecided()
            } finally {
                onSending(false)
            }
        }
    }

    fun decide(approve: Boolean) {
        val r = request ?: return
        if (asking || sending || asOf != null || !r.canDecide) return
        TeamDecisions.remarkProblem(remark)?.let { trouble = it; return }
        trouble = null
        asking = true
        sign(TeamDecisions.question(approve, r, siteLabel, remark)) { signed, why ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                trouble = why
                return@sign
            }
            val key = TeamDecisions.idKey(approve, r, remark)
            val id = InboxIds.of(key)
            val args = TeamDecisions.args(approve, r, remark, id)
            if (args == null) {
                trouble = TeamDecisions.NO_VERSION
                return@sign
            }
            sent = SentDecision(key, id) { send(approve, r.version, key, id, args) }
            send(approve, r.version, key, id, args)
        }
    }

    if (confirm && onSignOut != null) SignOutDialog(onSignOut = { confirm = false; onSignOut() }, onCancel = { confirm = false })
    InboxPage {
        TopBar(onBack = back)
        Text(request?.let(TeamDecisions::heading) ?: TeamDecisions.HEADING, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        val answer = said
        when {
            answer != null -> {
                val (approve, words) = answer
                DecisionAnswer(words)
                when (step) {
                    ThenStep.CHECK_IN -> if (onCheckIn != null) MainButton("Check in", onCheckIn) else Notice(StatusKind.INFO, OtherApprovals.CHECK_IN_WHERE)
                    ThenStep.SIGN_OUT -> if (onSignOut != null) MainButton("Sign out", { confirm = true })
                    null -> Unit
                }
                NotSettled(words, sent, sending, server::status, arrived = { said = approve to Approvals.HAS_ARRIVED; onDecided() }) { said = null; decide(approve) }
                if (words.lookAgain || words.reread) MainButton(if (words.lookAgain) "Look at it again" else "Read it again", { said = null; seen = false; trouble = null; readCount++ })
                OutlineButton("Back to the list", back)
            }
            !loaded -> Status(StatusKind.WAIT, "Reading the team request.")
            rows == null -> {
                AutoRecover(true) { readCount++ }
                Notice(StatusKind.NONE, "${TeamDecisions.NOT_READ} ${Recovery.BY_ITSELF}")
                QuietRetry { readCount++ }
            }
            request == null -> {
                Notice(StatusKind.INFO, TeamDecisions.GONE)
                OutlineButton("Back to the list", { onDecided(); onBack() })
            }
            else -> KeptCopy(asOf, { readCount++ }) {
                Text(Inbox.short(request.employeeName), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                Panel { for (line in TeamDecisions.lines(request, siteLabel)) Text(line, style = MaterialTheme.typography.bodyLarge) }
                val held = heldDecision(setOf(TeamDecisions.DECIDE), request.name)
                // S1: the outbox finished the kept decision: read the request again.
                WhenHeldEnds(held) { readCount++ }
                when {
                    sending -> Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")
                    held -> Notice(StatusKind.WAIT, SignedDecision.KEPT)
                    asOf != null -> Notice(StatusKind.NONE, NEEDS_CONNECTION_DECIDE)
                    !request.canDecide || request.version == null -> {
                        Notice(StatusKind.INFO, TeamDecisions.NOTHING_FOR_YOU)
                        MainButton("Read it again", { readCount++ })
                    }
                    else -> {
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        ReasonField(remark, { remark = it.take(Attendance.MAX_REMARKS + 1) }, "Remarks (optional)")
                        SwitchRow("I have looked at everything above", "Needed before you can decide.", seen, { seen = it })
                        if (seen) {
                            MainButton("Approve with your fingerprint", { decide(true) })
                            OutlineButton("Reject with your fingerprint", { decide(false) }, danger = true)
                        }
                    }
                }
            }
        }
    }
}
