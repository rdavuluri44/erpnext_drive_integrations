package com.example.erp.app

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.EntryState
import com.example.erp.core.Format
import com.example.erp.core.Holiday
import com.example.erp.core.HrRead
import com.example.erp.core.LeaveRequest
import com.example.erp.core.LeaveType
import com.example.erp.core.MyHr
import com.example.erp.core.OwnEntry
import com.example.erp.core.Part
import com.example.erp.core.PayRecord
import com.example.erp.core.Recovery
import com.example.erp.core.Reply
import com.example.erp.core.Slip
import com.example.erp.core.Tone
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

/** What HR's first page shows, part by part. [me] null with [boot] shown: the account has no employee record. */
class HrHome(
    val boot: Part<String?>,
    val balances: Part<List<LeaveType>>,
    val requests: Part<List<LeaveRequest>>,
    val checkIns: Part<List<OwnEntry>>,
    val holidays: Part<List<Holiday>>,
) {
    val me: String? get() = (boot as? Part.Shown)?.value
    val parts: List<Part<*>> get() = listOf(balances, requests, checkIns, holidays)
}

/**
 * My HR against the real server (Release 1, read only; rules and path table in core `HrRead`): every reading call is a
 * GET as the signed-in person through [reader]. The first page's reads are kept for reading offline (b34, core
 * OfflineCopies); payslips and pay never are. Every function blocks: call it off the main thread.
 */
class ServerHr(
    private val reader: Transport,
    /** Opens a path of the server in the phone's browser; false when no browser takes it. */
    val openWeb: (String) -> Boolean,
) {
    private fun <T> read(method: String, args: Map<String, String?> = emptyMap(), parse: (Map<String, String?>) -> T?): Part<T> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        return parse((reply as Reply.Answer).fields)?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** The first page: who the person is (`bootstrap`), then their balances, requests, check-ins and holidays. */
    fun home(): HrHome {
        val reply = reader.call(ServerAttendance.BOOTSTRAP, emptyMap(), UUID.randomUUID().toString())
        // The employee ID is text, or null on purpose for an account without an employee record; no field at all: damaged.
        val boot: Part<String?> = HrRead.why(reply)?.let { Part.Missing(it) }
            ?: (reply as Reply.Answer).fields.let { f -> if ("employee" in f) Part.Shown(f["employee"]?.trim()?.takeIf { it.isNotEmpty() }) else Part.Missing(Why.UNREADABLE) }
        val me = (boot as? Part.Shown)?.value
        // Without an employee ID nothing of the person's own is asked for (the page says why and shows no part).
        fun <T> mine(read: (String) -> Part<T>): Part<T> = if (me != null) read(me) else boot as? Part.Missing ?: Part.Missing(Why.NOT_ALLOWED)
        return HrHome(
            boot,
            mine { read(HrRead.BALANCES) { fields -> HrRead.balances(fields.mapValues { (_, v) -> ServerAttendance.nested(v) }) } },
            mine { id -> read(HrRead.REQUESTS, mapOf("employee" to id, "limit" to HrRead.REQUESTS_SHOWN.toString())) { HrRead.requests(ServerAttendance.nested(it["value"]), id) } },
            mine { read(ServerAttendance.MY_ATTENDANCE) { fields -> Attendance.ownDays(ServerAttendance.nested(fields["value"])) } },
            mine { id -> read(HrRead.HOLIDAYS, mapOf("employee" to id)) { HrRead.holidays(ServerAttendance.nested(it["value"])) } },
        )
    }

    /** P1: the person's own submitted payslips, newest first (P144: only [me]'s rows are taken). */
    fun slips(me: String): Part<List<Slip>> = read(
        HrRead.LIST,
        mapOf(
            "doctype" to "Salary Slip",
            "fields" to JSONArray(HrRead.SLIP_FIELDS).toString(),
            "filters" to JSONObject().put("employee", me).put("docstatus", 1).toString(),
            "order_by" to "start_date desc",
            "limit_page_length" to HrRead.SLIPS_SHOWN.toString(),
        ),
    ) { HrRead.slips(ServerAttendance.nested(it["value"]), me) }

    /** P2: the person's own salary package and bank details (`my_pay_details`). */
    fun pay(): Part<List<PayRecord>> = read(HrRead.PAY) { HrRead.pay(ServerAttendance.nested(it["employees"])) }

}

private enum class HrPage { HOME, SLIPS, PAY }

private fun toneKind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

private val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

/** The web desk's own lists for what HR here only shows: leave applications, and the person's check-ins. */
internal const val LEAVE_ON_WEB = "/desk/leave-application"
internal const val ATTENDANCE_ON_WEB = "/desk/field-attendance-entry"

/**
 * S1 (second review, 2 Dec): while real pay is on screen the window is secure in every build: no screenshot, no
 * picture in the recent apps. A window that was secure already (a real build) stays so when the page goes.
 */
@Composable
internal fun KeepOffScreenshots() {
    val view = LocalView.current
    DisposableEffect(view) {
        val window = view.context.activity()?.window
        val already = window != null && window.attributes.flags and WindowManager.LayoutParams.FLAG_SECURE != 0
        if (window != null && !already) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        onDispose { if (window != null && !already) window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE) }
    }
}

private tailrec fun Context.activity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.activity()
    else -> null
}

/** Every page of the real HR is one scrolling column, so nothing is squeezed at any size. */
@Composable
private fun Page(onBack: () -> Unit, title: String, content: @Composable ColumnScope.() -> Unit) {
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            content()
        }
    }
}

@Composable
private fun Muted(text: String) = Text(text, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)

/** A part that could not be read says why, in its own place; never as empty. */
@Composable
private fun <T> Shown(part: Part<T>, content: @Composable (T) -> Unit) = when (part) {
    is Part.Shown -> content(part.value)
    is Part.Missing -> Status(if (part.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, part.why.sentence)
}

/**
 * HR under More in a real build (Release 1, read only): my leave balances and requests, my attendance by month,
 * holidays, my payslips and my pay and bank details. Asking for and cancelling leave are Release 2 (P145): no button
 * offers them, whatever `leave_apply` says, because the server has no call for them yet. Payslips and pay are read only
 * when their page opens, hidden until "Show", and forgotten when the page is left (the owner's decisions 13 and 26, P144).
 */
@Composable
fun ServerHrScreen(server: ServerHr, onLeave: () -> Unit, settings: AppSettings, today: LocalDate = LocalDate.now()) {
    var page by rememberSaveable { mutableStateOf(HrPage.HOME) }
    var version by remember { mutableIntStateOf(0) }
    var home by remember { mutableStateOf<HrHome?>(null) }
    // b34: the first page from the copy kept on the phone (no connection): its time. Payslips and pay are never kept.
    var asOf by remember { mutableStateOf<Long?>(null) }
    LaunchedEffect(version) {
        val kept = OfflineReads.read({ h: HrHome -> h.boot is Part.Shown && (h.parts + h.boot).none { it is Part.Missing && it.why == Why.UNREADABLE } }) { server.home() }
        asOf = kept.asOf
        home = kept.value
    }
    val back = { page = HrPage.HOME }
    val shown = home
    val me = shown?.me
    when {
        shown == null -> Page(onLeave, "HR") { Status(StatusKind.WAIT, "Reading your HR.") }
        page == HrPage.SLIPS && settings.payslips && me != null -> SlipsPage(server, me, back)
        page == HrPage.PAY && me != null -> PayPage(server, back)
        else -> HomePage(server, shown, settings, today, onLeave, onSlips = { page = HrPage.SLIPS }, onPay = { page = HrPage.PAY }, onAgain = { home = null; version++ }, asOf = asOf)
    }
}

@Composable
private fun HomePage(server: ServerHr, home: HrHome, settings: AppSettings, today: LocalDate, onLeave: () -> Unit, onSlips: () -> Unit, onPay: () -> Unit, onAgain: () -> Unit, asOf: Long? = null) = Page(onLeave, "HR") {
    val boot = home.boot
    KeptCopy(asOf, onAgain) {
        when {
            boot is Part.Missing -> MissingRead(boot.why, onAgain)
            home.me == null -> Notice(StatusKind.INFO, "Your account has no employee record, so there is nothing of your own here. Ask HR if this is wrong.")
            else -> HomeParts(server, home, settings, today, onSlips, onPay, onAgain)
        }
    }
}

@Composable
private fun HomeParts(server: ServerHr, home: HrHome, settings: AppSettings, today: LocalDate, onSlips: () -> Unit, onPay: () -> Unit, onAgain: () -> Unit) {
    val missing = home.parts.filterIsInstance<Part.Missing>()
    // b42: parts lost to the connection are read again by itself; a refusal among them keeps the "Try again" card.
    if (missing.isNotEmpty() && missing.all { Recovery.auto(it.why) }) {
        AutoRecover(true, onAgain)
        Notice(StatusKind.WARN, "Some parts could not be read. Each says why. ${Recovery.BY_ITSELF}")
        QuietRetry(onAgain)
    } else if (missing.isNotEmpty()) ActionMessage(StatusKind.WARN, "Some parts could not be read. Each says why.", "Try again", onAgain)

    Eyebrow("My leave")
    Shown(home.balances) { types ->
        if (types.isEmpty()) Muted("No leave is allocated to you yet.")
        for (type in types) {
            val line = "${MyHr.days(type.balance)} left" + type.allocated?.let { " of ${MyHr.days(it)}" }.orEmpty() + "."
            RowCard(R.drawable.ic_today, type.name, line)
        }
    }
    Muted("Leave is asked for on the web desk, not in this app.")
    OpenWebButton({ server.openWeb(LEAVE_ON_WEB) })

    Eyebrow("My requests")
    Shown(home.requests) { requests ->
        if (requests.isEmpty()) Muted("You have no leave requests.")
        for (row in requests) {
            val half = if (row.halfDay) " One half day${row.halfDayDate?.let { ": ${Format.date(it)}" }.orEmpty()}." else ""
            RowCard(R.drawable.ic_today, "${row.type}, ${MyHr.days(row.days)}", MyHr.span(row.from, row.to) + "." + half, pill = toneKind(row.state.tone) to row.state.word)
        }
    }

    Eyebrow("My attendance")
    Shown(home.checkIns) { entries -> MonthPart(entries, today, settings, server.openWeb) }

    Eyebrow("Holidays")
    Shown(home.holidays) { holidays ->
        val next = MyHr.upcoming(holidays, today, limit = 10)
        if (next.isEmpty()) Muted("No holidays ahead in your list.")
        else Panel { for (day in next) Text("${Format.date(day.date)}: ${day.name}", style = MaterialTheme.typography.bodyLarge) }
        Muted("Weekly days off are not listed.")
    }

    Eyebrow("My pay")
    if (settings.payslips) RowCard(R.drawable.ic_lock, "Payslips", "Read from the company system when you open them. Amounts stay hidden until you show them.", onClick = onSlips)
    RowCard(R.drawable.ic_lock, "Pay and bank details", "Your salary package and bank account, hidden until you show them.", onClick = onPay)
}

/** M1: my attendance by month, the months the server's list has and this month, one at a time. */
@Composable
private fun MonthPart(entries: List<OwnEntry>, today: LocalDate, settings: AppSettings, openWeb: (String) -> Boolean) {
    val months = HrRead.months(entries, today)
    var at by rememberSaveable { mutableIntStateOf(0) }
    val month = HrRead.month(entries, months[at.coerceIn(months.indices)])
    // Only a month that exists is offered: no button at either end that does nothing.
    if (at < months.lastIndex) OutlineButton("Earlier month", { at++ })
    if (at > 0) OutlineButton("Later month", { at-- })
    Panel {
        Text(MyHr.month(month.month), style = MaterialTheme.typography.titleMedium)
        if (month.days.isEmpty()) Text("No check-ins this month.", style = MaterialTheme.typography.bodyLarge)
        for (line in listOfNotNull(
            "Approved: ${month.approved}".takeIf { month.days.isNotEmpty() },
            "${HrRead.waitingWord(settings.attendanceUnapprovedWaiting)}: ${month.waiting}".takeIf { month.waiting > 0 },
            "Rejected: ${month.rejected}".takeIf { month.rejected > 0 },
            "In another state: ${month.other}".takeIf { month.other > 0 },
        )) Text(line, style = MaterialTheme.typography.bodyLarge)
        if (month.partial) Text("Older check-ins of this month may be missing here; the web desk has them all.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    }
    if (month.partial) OpenWebButton({ openWeb(ATTENDANCE_ON_WEB) })
    for (day in month.days) {
        val state = EntryState.of(day.state)
        val word = if (state.tone == Tone.WAITING) HrRead.waitingWord(settings.attendanceUnapprovedWaiting) else state.word
        val times = listOfNotNull(day.checkInTime?.let { "In ${it.format(CLOCK)}" }, day.checkOutTime?.let { "out ${it.format(CLOCK)}" }).joinToString(", ").ifEmpty { "No time recorded" }
        RowCard(R.drawable.ic_fingerprint, Format.date(day.attendanceDate), "$times.", pill = toneKind(state.tone) to word)
    }
}

/** P1: payslips, read when this page opens and forgotten when it is left; each net pay hidden until "Show". */
@Composable
private fun SlipsPage(server: ServerHr, me: String, onBack: () -> Unit) = Page(onBack, "Payslips") {
    KeepOffScreenshots()
    var version by remember { mutableIntStateOf(0) }
    var slips by remember { mutableStateOf<Part<List<Slip>>?>(null) }
    var shown by remember { mutableStateOf(setOf<String>()) }
    // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
    LaunchedEffect(version) { slips = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.slips(me) } }
    when (val read = slips) {
        null -> Status(StatusKind.WAIT, "Reading your payslips.")
        is Part.Missing -> MissingRead(read.why, { slips = null; version++ })
        is Part.Shown -> {
            Notice(StatusKind.INFO, "Amounts stay hidden until you show them. Nothing of them is kept on this phone.")
            if (read.value.isEmpty()) Muted("No payslips yet.")
            for (slip in read.value) {
                val month = MyHr.month(slip.start)
                Panel {
                    Text(month, style = MaterialTheme.typography.titleMedium)
                    val net = slip.net
                    when {
                        net == null -> Status(StatusKind.BAD, "The amount cannot be read on this phone.")
                        slip.id in shown -> {
                            Text("Net pay ${HrRead.money(net, slip.currency)}", style = MaterialTheme.typography.titleMedium)
                            SmallAction("Hide", { shown = shown - slip.id }, says = "Hide the net pay for $month")
                        }
                        else -> {
                            Muted("Net pay hidden")
                            SmallAction("Show", { shown = shown + slip.id }, says = "Show the net pay for $month")
                        }
                    }
                }
            }
        }
    }
}

/** P2, P3: pay and bank details, read when this page opens and forgotten when it is left; hidden until "Show". */
@Composable
private fun PayPage(server: ServerHr, onBack: () -> Unit) = Page(onBack, "Pay and bank details") {
    KeepOffScreenshots()
    var version by remember { mutableIntStateOf(0) }
    var pay by remember { mutableStateOf<Part<List<PayRecord>>?>(null) }
    var shown by remember { mutableStateOf(setOf<String>()) }
    LaunchedEffect(version) { pay = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.pay() } }
    when (val read = pay) {
        null -> Status(StatusKind.WAIT, "Reading your pay and bank details.")
        is Part.Missing -> MissingRead(read.why, { pay = null; version++ })

        is Part.Shown -> {
            Notice(StatusKind.INFO, "Only you see these here. They stay hidden until you show them, and nothing of them is kept on this phone. HR changes them.")
            if (read.value.isEmpty()) Muted("No pay details are recorded for you.")
            for (record in read.value) {
                val open = record.employee in shown
                Panel {
                    record.name?.let { Text(it, style = MaterialTheme.typography.titleMedium) }
                    val ctc = record.ctc
                    Text(
                        "Salary package (CTC): " + when {
                            ctc == null -> "not set"
                            open -> HrRead.money(ctc, record.currency)
                            else -> "hidden"
                        },
                        style = MaterialTheme.typography.bodyLarge,
                    )
                    Text("Paid by: ${record.mode ?: "not set"}", style = MaterialTheme.typography.bodyLarge)
                    Text("Bank: ${record.bank ?: "not set"}", style = MaterialTheme.typography.bodyLarge)
                    Text("Account: ${record.account?.let { if (open) it else HrRead.mask(it) } ?: "not set"}", style = MaterialTheme.typography.bodyLarge)
                    record.iban?.let { Text("IBAN: ${if (open) it else HrRead.mask(it)}", style = MaterialTheme.typography.bodyLarge) }
                    if (open) SmallAction("Hide", { shown = shown - record.employee }, says = "Hide the pay and bank details")
                    else SmallAction("Show", { shown = shown + record.employee }, says = "Show the pay and bank details")
                }
            }
        }
    }
}
