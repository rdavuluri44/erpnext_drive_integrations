package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.DayWords
import com.example.erp.core.Format
import com.example.erp.core.HrFacts
import com.example.erp.core.Inbox
import com.example.erp.core.LeaveForm
import com.example.erp.core.LeaveRequest
import com.example.erp.core.LeaveState
import com.example.erp.core.MyHr
import com.example.erp.core.Outcome
import com.example.erp.core.ReadBack
import com.example.erp.core.SaveResult
import com.example.erp.core.Tone
import java.time.LocalDate
import java.time.YearMonth
import java.util.UUID

/** Every tap in HR that changes something outside the screen. */
class HrActions(
    /** The app's fingerprint question, showing what is signed; [done] gets true only after a real match. */
    val sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit,
    /**
     * Sends through the app's one [com.example.erp.core.Saver] (with its read-back) and calls [done] with the
     * server's answer, never before: nothing is shown as sent until then. [done] must run on the main thread: the
     * screen's guards against a second send are plain state read there (second review, 30 Nov).
     */
    val save: (id: String, action: String, method: String, args: Map<String, String?>, kinds: Map<String, ReadBack.Kind>, done: (SaveResult) -> Unit) -> Unit,
)

/**
 * The unsent leave form and the request IDs of what the server has not accepted yet. Held outside HR's screens by
 * whoever shows them, so leaving HR for More and coming back keeps the same IDs: a retry after "No connection" is
 * the same request, never a second one. A new ID is made only after the server accepted. In memory only.
 */
class HrDraft(private val newId: () -> String = { UUID.randomUUID().toString() }) {
    private var kept by mutableStateOf<LeaveForm?>(null)

    /**
     * A send of [form] under [requestId] got no answer, so it may have arrived. Until the server answers or the
     * person discards it, the form cannot change: a retry is exactly the same request under the same ID.
     */
    var unanswered by mutableStateOf(false)
        private set

    /** The unsent form. A change is ignored while [unanswered]. */
    var form: LeaveForm?
        get() = kept
        set(value) {
            if (!unanswered) kept = value
        }

    var requestId by mutableStateOf(newId())
        private set
    private val cancelIds = mutableMapOf<String, String>()

    /** The one ID for cancelling this request, until the server accepted it. */
    fun cancelId(request: String): String = cancelIds.getOrPut(request) { newId() }

    /** No answer came (no connection, or the server failed on the way): the request may have arrived. */
    fun noAnswer() {
        unanswered = true
    }

    /** The server answered with a refusal: nothing was stored and the ID is not used up, so the form may change again. */
    fun refused() {
        unanswered = false
    }

    /**
     * The real server refused it with its answer: the form may change, and the next send goes under a new ID, so a
     * changed request never meets the server's `request_id_mismatch`.
     */
    fun renew() {
        unanswered = false
        requestId = newId()
    }

    /** An app stopped mid-send ([ServerHr.unsent]): the request as it was sent, under its ID, unanswered. */
    fun restore(form: LeaveForm, id: String) {
        kept = form
        requestId = id
        unanswered = true
    }

    /** The server accepted it: the next request gets a new ID. */
    fun sent() {
        unanswered = false
        kept = null
        requestId = newId()
    }

    /** The person gave up an unanswered request on this phone; it may still exist on the server. */
    fun discard() = sent()

    /** At sign-out: the form with its reason, and every ID. */
    fun clear() {
        sent()
        cancelIds.clear()
    }

    fun cancelled(request: String) {
        cancelIds.remove(request)
    }
}

private enum class HrView { HOME, FORM, REQUEST, CANCEL, PAYSLIPS, RESULT }

private const val UNAVAILABLE = "Not available for your account."

private fun toneKind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

private fun stateLine(state: LeaveState) = when (state) {
    LeaveState.OPEN -> "Waiting for your leave approver."
    LeaveState.APPROVED -> "Approved."
    LeaveState.REJECTED -> "Rejected."
    LeaveState.CANCELLED -> "Cancelled."
    LeaveState.UNKNOWN -> "The answer has a state this app does not know. Nothing can be done with it here."
}

/**
 * HR (under More): my leave balances and requests, asking for leave, my attendance this month, payslips and
 * holidays. Built in: a request that would surely be refused cannot be sent and says why; sending and cancelling
 * pass through the one Saver, signed with the fingerprint where the setting asks for it (B33, off by default: these
 * are the person's own requests, not decisions for someone else); nothing shows as sent or cancelled before the
 * server's answer, and a retry keeps the same request ID, so a server that checks it takes it once; a payslip's amount shows only
 * after "Show" and is hidden again when the page is left. The leave approver's decisions are in their Inbox.
 * Whether leave is asked for here (B32), whether payslips are shown (B35) and how a check-in not yet approved is
 * counted (B30) follow [settings].
 */
@Composable
fun HrScreen(facts: HrFacts, today: LocalDate, actions: HrActions, onLeave: () -> Unit, draft: HrDraft = remember { HrDraft() }, settings: AppSettings = AppSettings.DEFAULTS) {
    var view by rememberSaveable { mutableStateOf(HrView.HOME) }
    var openId by rememberSaveable { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    // The last cancel got no answer: its button says "Try again", as its sentence does (review, 1 Dec).
    var cancelRetry by remember { mutableStateOf(false) }
    // The fingerprint question is open: nothing is sent yet, the button is switched off and a second tap asks nothing.
    var asking by remember { mutableStateOf(false) }
    DisposableEffect(Unit) { onDispose { FingerprintQuestion.left(asking) } } // b78: its open question is closed
    val form = draft.form ?: LeaveForm(from = today, to = today)
    val home = { view = HrView.HOME; trouble = null; openId = null }
    val request = MyHr.mine(facts).firstOrNull { it.id == openId }
    val fingerprint = settings.ownRequestFingerprint
    val gap = remember { RetryGap() }

    /** The person's own request goes with the fingerprint only where the setting asks for it (B33). */
    fun signed(what: String, go: () -> Unit) {
        if (!fingerprint) return go()
        asking = true
        actions.sign(what) { signed, why -> asking = false; if (signed) go() else trouble = why }
    }

    fun send() {
        // A second tap while it is asked or on its way, or one that comes after the page is left (the request was
        // answered and the draft moved on); or "Try again" tapped twice, or just after the answer was lost.
        if (asking || sending || view != HrView.FORM || (draft.unanswered && gap.tooSoon())) return
        val type = facts.types.orEmpty().firstOrNull { it.name == form.type } ?: return
        val asked = MyHr.count(form, type, facts.holidays.orEmpty().map { it.date }.toSet())
        val sent = form
        trouble = null
        signed("Ask for ${MyHr.days(asked)} of ${Inbox.short(type.name)}: ${MyHr.span(sent.from!!, sent.to!!, MyHr.halfDayOf(sent).takeIf { sent.halfDay })}") {
            run {
                sending = true
                gap.mark()
                val id = draft.requestId
                actions.save(id, "Leave request", MyHr.APPLY, MyHr.applyArgs(sent, id), MyHr.applyKinds) { answer ->
                    sending = false
                    if (answer.outcome == Outcome.SAVED || answer.outcome == Outcome.STORED_DIFFERENTLY) {
                        val words = "Sent. Your leave approver decides it, and its state shows here under My requests."
                        result = if (answer.outcome == Outcome.SAVED) StatusKind.OK to words else StatusKind.WARN to "$words ${answer.sentence}"
                        draft.sent()
                        view = HrView.RESULT
                    } else {
                        if (answer.outcome == Outcome.NO_CONNECTION || answer.outcome == Outcome.SERVER_FAILED) { draft.noAnswer(); gap.mark() } else draft.refused()
                        trouble = answer.sentence
                    }
                }
            }
        }
    }

    fun discard() {
        draft.discard()
        result = StatusKind.WARN to "Discarded on this phone. The first request may already have arrived: check My requests before you ask again."
        trouble = null
        view = HrView.RESULT
    }

    fun cancel(target: LeaveRequest) {
        if (asking || sending || view != HrView.CANCEL) return
        trouble = null
        signed("Cancel leave request: ${Inbox.short(target.type)}, ${MyHr.span(target.from, target.to)}") {
            run {
                sending = true
                val id = draft.cancelId(target.id)
                actions.save(id, "Cancel leave request", MyHr.CANCEL, MyHr.cancelArgs(target, id), emptyMap()) { answer ->
                    sending = false
                    cancelRetry = answer.outcome == Outcome.NO_CONNECTION || answer.outcome == Outcome.SERVER_FAILED
                    if (answer.outcome == Outcome.SAVED || answer.outcome == Outcome.STORED_DIFFERENTLY) {
                        draft.cancelled(target.id)
                        result = StatusKind.OK to "Cancelled. Your leave approver no longer has it."
                        view = HrView.RESULT
                    } else {
                        trouble = answer.sentence
                    }
                }
            }
        }
    }

    when {
        view == HrView.FORM && facts.types != null && settings.leaveApply -> {
            BackHandler(onBack = home)
            if (draft.unanswered) UnansweredView(facts, today, form, trouble, sending, asking, fingerprint, onBack = home, onRetry = ::send, onDiscard = ::discard)
            else LeaveFormView(facts, today, form, trouble, sending, asking, fingerprint, onForm = { draft.form = it }, onBack = home, onSend = ::send)
        }
        view == HrView.REQUEST && request != null -> {
            BackHandler(onBack = home)
            RequestView(request, facts.me, onBack = home, onCancel = { trouble = null; view = HrView.CANCEL })
        }
        view == HrView.CANCEL && request != null && MyHr.canCancel(request, facts.me) -> {
            val back = { trouble = null; cancelRetry = false; view = HrView.REQUEST }
            BackHandler(onBack = back)
            CancelView(request, facts.online, trouble, sending, fingerprint, cancelRetry, onBack = back, onCancel = { cancel(request) })
        }
        view == HrView.PAYSLIPS && settings.payslips -> {
            BackHandler(onBack = home)
            PayslipsView(facts, onBack = home)
        }
        view == HrView.RESULT && result != null -> {
            BackHandler(onBack = home)
            HrPage {
                TopBar(onBack = home)
                Text("HR", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                result?.let { (kind, words) -> Notice(kind, words) }
                OutlineButton("Back to HR", home)
            }
        }
        else -> {
            BackHandler(onBack = onLeave)
            HomeView(
                facts, today, settings, onBack = onLeave, onAsk = { trouble = null; view = HrView.FORM }, onOpen = { openId = it; view = HrView.REQUEST },
                onPayslips = { view = HrView.PAYSLIPS },
            )
        }
    }
}

/** Every HR screen is one scrolling page in one readable column, so nothing is squeezed at any size. */
@Composable
private fun HrPage(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

@Composable
private fun Unavailable() = Text(UNAVAILABLE, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)

@Composable
private fun HomeView(facts: HrFacts, today: LocalDate, settings: AppSettings, onBack: () -> Unit, onAsk: () -> Unit, onOpen: (String) -> Unit, onPayslips: () -> Unit) = HrPage {
    TopBar(onBack = onBack)
    Text("HR", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (!facts.online) Notice(StatusKind.NONE, "No connection. This is the last copy. Sending needs a connection.")
    if (facts.hr) Notice(StatusKind.INFO, "You have the HR role. Here you see your own records.")

    Eyebrow("My leave")
    val types = facts.types
    if (types == null) Unavailable() else {
        if (types.isEmpty()) Text("No leave is allocated to you yet.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        for (type in types) {
            val line = if (type.withoutPay) "No balance needed." else "${MyHr.days(type.balance)} left" + type.allocated?.let { " of ${MyHr.days(it)}" }.orEmpty() + "."
            RowCard(R.drawable.ic_today, type.name, line)
        }
        if (settings.leaveApply) MainButton("Ask for leave", onAsk, forward = true)
        else Text(LEAVE_OFF, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    }

    Eyebrow("My requests")
    if (facts.requests == null) Unavailable() else {
        val mine = MyHr.mine(facts)
        if (mine.isEmpty()) Text("You have no leave requests.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        for (row in mine) {
            RowCard(R.drawable.ic_today, "${row.type}, ${MyHr.days(row.days)}", MyHr.span(row.from, row.to), pill = toneKind(row.state.tone) to row.state.word, onClick = { onOpen(row.id) })
        }
    }

    val month = YearMonth.from(today)
    Eyebrow("My attendance, ${MyHr.month(month)}")
    if (facts.checkIns == null) Unavailable() else {
        val count = MyHr.month(month, today, facts, settings.attendanceUnapprovedWaiting)
        Panel {
            for (line in listOfNotNull(
                "Present: ${count.present} (late ${count.late})",
                "Waiting for approval: ${count.waiting}".takeIf { count.waiting > 0 },
                "Absent: ${count.absent}",
                "On leave: ${count.onLeave}",
                "Holidays: ${count.holiday}",
            )) Text(line, style = MaterialTheme.typography.bodyLarge)
            // Said only before today's check-in (walk F14).
            if (facts.checkIns.orEmpty().none { it.date == today && it.checkIn != null }) Text("Counted up to yesterday; today counts once you check in.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
    }

    if (settings.payslips) {
        Eyebrow("Payslips")
        val slips = facts.payslips
        if (slips == null) Unavailable() else {
            RowCard(R.drawable.ic_lock, "Payslips", if (slips.isEmpty()) "No payslips yet." else "${slips.size} payslips. Amounts stay hidden until you show them.", onClick = onPayslips)
        }
    }

    Eyebrow("Holidays")
    val holidays = facts.holidays
    if (holidays == null) Unavailable() else {
        val next = MyHr.upcoming(holidays, today)
        if (next.isEmpty()) Text("No holidays ahead in your list.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        else Panel { for (day in next) Text("${Format.date(day.date)}: ${day.name}", style = MaterialTheme.typography.bodyLarge) }
    }
}

/** The leave form; [workFromHome]: the real server's work-from-home tick is offered (P174). Shared with the real HR. */
@Composable
internal fun LeaveFormView(facts: HrFacts, today: LocalDate, form: LeaveForm, trouble: String?, sending: Boolean, asking: Boolean, fingerprint: Boolean, onForm: (LeaveForm) -> Unit, onBack: () -> Unit, onSend: () -> Unit, workFromHome: Boolean = false) = HrPage {
    TopBar(onBack = onBack)
    Text("Ask for leave", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Eyebrow("Kind of leave")
    for (type in facts.types.orEmpty()) {
        val left = if (type.withoutPay) "no balance needed" else "${MyHr.days(type.balance)} left"
        Choice("${type.name}, $left", form.type == type.name, { onForm(form.copy(type = type.name)) })
    }
    val from = form.from ?: today
    val to = form.to ?: today
    val holidays = facts.holidays.orEmpty()
    // P314: days before today are blocked only while `pastAllowed` is off (the server does not say so yet: then it refuses such a day itself); holidays and own requests are named under the calendar.
    val notes = holidays.map { DayNote(it.date, it.date, DayWords.holiday(it, today), NoteKind.HOLIDAY) } +
        facts.requests.orEmpty().filter { it.employee == facts.me && (it.state == LeaveState.OPEN || it.state == LeaveState.APPROVED) }.map { DayNote(it.from, it.to, DayWords.asked(it, today), NoteKind.ASKED) }
    DaysPick(
        from, to, today, DayWords.dueChips(today).take(2), { facts.pastAllowed || !it.isBefore(today) }, DayWords.LEAVE_NOT_BEFORE_TODAY.takeUnless { facts.pastAllowed },
        notes, { a, b -> onForm(form.copy(from = a, to = b)) }, "First day" to "Last day",
        countFor = { a, b -> DayWords.leaveCount(form.copy(from = a, to = b), facts.types.orEmpty().firstOrNull { it.name == form.type }, holidays.map { it.date }.toSet(), today) },
    )
    SwitchRow("Half day", "One of the days is half a day.", form.halfDay, { onForm(form.copy(halfDay = it, halfDayDate = if (it) from else null)) })
    if (form.halfDay && from != to) HalfDayPick(from, to, form.halfDayDate ?: from, today, { onForm(form.copy(halfDayDate = it)) })
    if (workFromHome) SwitchRow("Work from home", "Work from home on these days instead. Your leave approver decides it with the leave. Not for supervisors.", form.workFromHome, { onForm(form.copy(workFromHome = it)) })
    ReasonField(form.reason, { onForm(form.copy(reason = it.take(MyHr.MAX_REASON))) }, "Reason (optional)")
    val refusal = MyHr.refusal(form, facts, today)
    val type = facts.types.orEmpty().firstOrNull { it.name == form.type }
    if (refusal != null) Notice(StatusKind.WARN, refusal.sentence)
    else Status(StatusKind.INFO, "This asks for ${MyHr.days(MyHr.count(form, type, facts.holidays.orEmpty().map { it.date }.toSet()))} of ${type?.name}.")
    if (trouble != null) RefusalNotice(trouble)
    when {
        sending -> Status(StatusKind.WAIT, "Sending. It counts as sent only when the company system answers.")
        refusal != null -> Unit
        // Nothing is signed that cannot be sent now.
        !facts.online -> Notice(StatusKind.NONE, "No connection: you can send it when you have signal.")
        // Send exists only when the request may be sent.
        else -> MainButton(if (fingerprint) "Send with your fingerprint" else "Send", onSend, enabled = !asking)
    }
    OutlineButton("Do not send", onBack)
}

/** After a send without an answer: the request as it was sent, unchangeable, with only "Try again" and "Discard". */
@Composable
internal fun UnansweredView(facts: HrFacts, today: LocalDate, form: LeaveForm, trouble: String?, sending: Boolean, asking: Boolean, fingerprint: Boolean, onBack: () -> Unit, onRetry: () -> Unit, onDiscard: () -> Unit) = HrPage {
    TopBar(onBack = onBack)
    Text("Ask for leave", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Notice(
        StatusKind.WARN,
        "This request is kept on this phone. It may not have been sent, or it may already have arrived. Try again sends exactly the same request; look in My requests first: if it is there, discard this one. " +
            "Discard forgets it on this phone only: the first request may still exist, so check My requests.",
    )
    val type = facts.types.orEmpty().firstOrNull { it.name == form.type }
    Panel {
        Text(form.type.orEmpty(), style = MaterialTheme.typography.titleMedium)
        Text(MyHr.span(form.from ?: today, form.to ?: today), style = MaterialTheme.typography.bodyLarge)
        Text("This asked for ${MyHr.days(MyHr.count(form, type, facts.holidays.orEmpty().map { it.date }.toSet()))}.", style = MaterialTheme.typography.bodyLarge)
        if (form.reason.isNotBlank()) Text(form.reason.trim(), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    }
    if (trouble != null && trouble != UNSENT) RefusalNotice(trouble) // UNSENT: the page above says it already
    when {
        sending -> Status(StatusKind.WAIT, "Sending. It counts as sent only when the company system answers.")
        !facts.online -> Notice(StatusKind.NONE, "No connection: you can send it when you have signal.")
        else -> MainButton(if (fingerprint) "Try again with your fingerprint" else "Try again", onRetry, enabled = !asking)
    }
    OutlineButton("Discard", onDiscard, danger = true)
}

@Composable
internal fun RequestView(request: LeaveRequest, me: String, onBack: () -> Unit, onCancel: () -> Unit, mayCancel: Boolean = true) = HrPage {
    TopBar(onBack = onBack)
    Text(request.type, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Text(MyHr.span(request.from, request.to), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    val half = request.halfDayDate?.let { " One half day: ${Format.date(it)}." }.orEmpty()
    Text(MyHr.days(request.days) + "." + half, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    Status(toneKind(request.state.tone), stateLine(request.state))
    request.reason?.let {
        Eyebrow("Reason")
        Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    }
    when {
        MyHr.canCancel(request, me) && mayCancel -> OutlineButton("Cancel this request", onCancel, danger = true)
        request.state == LeaveState.APPROVED -> Text(com.example.erp.core.LeaveSend.APPROVED_NOT_YOURS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        else -> Unit
    }
}

@Composable
internal fun CancelView(request: LeaveRequest, online: Boolean, trouble: String?, sending: Boolean, fingerprint: Boolean, retry: Boolean, onBack: () -> Unit, onCancel: () -> Unit) = HrPage {
    TopBar(onBack = onBack)
    Text("Cancel this request?", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Notice(StatusKind.WARN, "Your request for ${request.type}, ${MyHr.span(request.from, request.to)}, is cancelled and your leave approver no longer has it. This cannot be undone; a new request can be made.")
    if (trouble != null) RefusalNotice(trouble)
    when {
        sending -> Status(StatusKind.WAIT, "Cancelling. It counts as cancelled only when the company system answers.")
        // Nothing is signed that cannot be sent now.
        !online -> Notice(StatusKind.NONE, "No connection: you can cancel it when you have signal.")
        retry -> OutlineButton(if (fingerprint) "Try again with your fingerprint" else "Try again", onCancel, danger = true)
        else -> OutlineButton(if (fingerprint) "Yes, cancel it with your fingerprint" else "Yes, cancel it", onCancel, danger = true)
    }
    OutlineButton("Keep the request", onBack)
}

@Composable
private fun PayslipsView(facts: HrFacts, onBack: () -> Unit) = HrPage {
    NoErrorPicture()
    TopBar(onBack = onBack)
    Text("Payslips", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    // Shown amounts live only while this page is open.
    var shown by remember { mutableStateOf(setOf<String>()) }
    val slips = facts.payslips
    if (slips == null) Unavailable() else {
        Notice(StatusKind.INFO, "Amounts stay hidden until you show them, and are hidden again when you leave this page.")
        if (slips.isEmpty()) Text("No payslips yet.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        for (slip in MyHr.payslips(slips)) {
            val month = MyHr.month(slip.start)
            val pay = MyHr.netPay(slip)
            Panel {
                Text(month, style = MaterialTheme.typography.titleMedium)
                when {
                    pay == null -> Status(StatusKind.BAD, "The amount cannot be read on this phone.", report = true)
                    slip.id in shown -> {
                        Text("Net pay $pay", style = MaterialTheme.typography.titleMedium)
                        SmallAction("Hide", { shown = shown - slip.id }, says = "Hide the net pay for $month")
                    }
                    else -> {
                        Text("Net pay hidden", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                        SmallAction("Show", { shown = shown + slip.id }, says = "Show the net pay for $month")
                    }
                }
            }
        }
    }
}
