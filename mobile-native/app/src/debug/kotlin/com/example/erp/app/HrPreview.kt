package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.CheckIn
import com.example.erp.core.HrFacts
import com.example.erp.core.Holiday
import com.example.erp.core.LeaveForm
import com.example.erp.core.LeaveRequest
import com.example.erp.core.LeaveState
import com.example.erp.core.LeaveType
import com.example.erp.core.MyHr
import com.example.erp.core.Outcome
import com.example.erp.core.Payslip
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.math.BigDecimal
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalTime

/**
 * Test builds only: HR against a stand-in, because there is no sign-in and the server has no leave call yet. The
 * balances, requests, the month of attendance and the three payslips are made up and live in memory only. Sending
 * and cancelling go through the real Saver (with a pretend server and its read-back), so the same answers come
 * back as from a real one; the fingerprint question is the real one. The "Signal" button plays "no connection";
 * a Sick Leave of more than 3 days plays a refusal by a server rule. Remove with the real HR (cleanup list).
 *
 * @param sign the app's real fingerprint question.
 * @param onLeave back to More.
 * @param draft the unsent form and its request IDs. By default one for the whole test build, so leaving HR for More
 *   and coming back keeps them (the frame may hold its own instead).
 */
@Composable
fun HrPreviewScreen(
    sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, today: LocalDate = LocalDate.now(), draft: HrDraft = StandInDraft,
    settings: AppSettings = AppSettings.DEFAULTS,
) {
    var online by remember { mutableStateOf(true) }
    var requests by remember { mutableStateOf(sampleRequests(today)) }
    val types = remember { sampleTypes() }
    val holidays = remember { sampleHolidays(today) }
    val signal = remember { booleanArrayOf(true) }
    val saver = remember { Saver(Tracer(), standInServer(signal)) }
    signal[0] = online
    val facts = HrFacts(
        me = ME, types = types, requests = requests, checkIns = sampleCheckIns(today, holidays), holidays = holidays, payslips = samplePayslips(today),
        shiftStarts = mapOf("Day" to LocalTime.of(9, 0)), graceMinutes = 10, online = online,
    )
    val actions = HrActions(
        sign = sign,
        save = { id, action, method, args, kinds, done ->
            val answer = saver.save(id, action, method, args, kinds, readBack = { fields -> Reply.Answer(200, fields = fields) })
            // "Stored differently" was stored too: the screen says it was sent, so the list has it.
            if (answer.outcome == Outcome.SAVED || answer.outcome == Outcome.STORED_DIFFERENTLY) {
                requests = when (method) {
                    MyHr.APPLY -> requests + sentRequest(args, types, holidays)
                    else -> requests.map { if (it.id == args["name"]) it.copy(state = LeaveState.CANCELLED) else it }
                }
            }
            done(answer)
        },
    )
    Column(Modifier.fillMaxSize()) {
        OutlineButton(if (online) "Signal: on (stand-in)" else "Signal: off (stand-in)", { online = !online }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        Box(Modifier.weight(1f)) { HrScreen(facts, today, actions, onLeave, draft, settings) }
    }
}

private const val ME = "EMP-A"

/** Test builds only: the stand-in's draft, outside every screen, so it outlives leaving HR. */
internal val StandInDraft = HrDraft()

/** Sign-out, and a different person signing in: the unsent leave form and its IDs go. */
internal fun forgetHrDraft() = StandInDraft.clear()

/** The pretend server: answers what it was sent, with a record name; refuses a long Sick Leave like a server rule would. */
private fun standInServer(signal: BooleanArray) = Transport { method, args, _ ->
    val from = args["from_date"]?.let(LocalDate::parse)
    val to = args["to_date"]?.let(LocalDate::parse)
    when {
        !signal[0] -> Reply.NoConnection("stand-in: signal off")
        method == MyHr.APPLY && args["leave_type"] == "Sick Leave" && from != null && to != null && to.isAfter(from.plusDays(2)) ->
            Reply.Answer(417, message = "Sick Leave of more than 3 days needs a doctor's note. Give it to HR first.")
        else -> Reply.Answer(200, fields = args + ("name" to (args["name"] ?: "LA-${args["request_id"]?.take(8)}")))
    }
}

private fun sentRequest(args: Map<String, String?>, types: List<LeaveType>, holidays: List<Holiday>): LeaveRequest {
    val form = LeaveForm(
        args["leave_type"], LocalDate.parse(args["from_date"]), LocalDate.parse(args["to_date"]), args["half_day"] == "1",
        args["half_day_date"]?.let(LocalDate::parse), args["description"].orEmpty(),
    )
    val days = MyHr.count(form, types.firstOrNull { it.name == form.type }, holidays.map { it.date }.toSet())
    return LeaveRequest("LA-${args["request_id"]?.take(8)}", ME, form.type.orEmpty(), form.from!!, form.to!!, days, LeaveState.OPEN, form.halfDay, form.halfDayDate, form.reason.ifEmpty { null })
}

private fun sampleTypes() = listOf(
    LeaveType("Casual Leave", BigDecimal("4.5"), BigDecimal("12")),
    LeaveType("Sick Leave", BigDecimal("6"), BigDecimal("6")),
    LeaveType("Earned Leave", BigDecimal.ZERO, BigDecimal("15")),
    LeaveType("Leave Without Pay", BigDecimal.ZERO, withoutPay = true),
)

private fun sampleRequests(today: LocalDate): List<LeaveRequest> {
    val first = today.withDayOfMonth(1)
    return listOf(
        LeaveRequest("LA-open", ME, "Casual Leave", today.plusDays(10), today.plusDays(11), BigDecimal("2"), LeaveState.OPEN, reason = "Family function", modified = "2026-11-28 10:00:00"),
        LeaveRequest("LA-approved", ME, "Sick Leave", first.plusDays(2), first.plusDays(3), BigDecimal("2"), LeaveState.APPROVED),
        LeaveRequest("LA-rejected", ME, "Casual Leave", first.minusDays(20), first.minusDays(20), BigDecimal("0.5"), LeaveState.REJECTED, halfDay = true, halfDayDate = first.minusDays(20), reason = "Bank work"),
        LeaveRequest("LA-cancelled", ME, "Earned Leave", first.minusDays(40), first.minusDays(38), BigDecimal("3"), LeaveState.CANCELLED),
    )
}

/** Sundays from last month to two months ahead, and one festival. */
private fun sampleHolidays(today: LocalDate): List<Holiday> =
    generateSequence(today.withDayOfMonth(1).minusMonths(1)) { it.plusDays(1) }.takeWhile { it.isBefore(today.plusMonths(2)) }
        .filter { it.dayOfWeek == DayOfWeek.SUNDAY }.map { Holiday(it, "Sunday") }.toList() + Holiday(today.plusDays(20), "Festival")

/** A check-in on every working day of this month before today, but one absent day; two of them late; the last not approved yet. */
private fun sampleCheckIns(today: LocalDate, holidays: List<Holiday>): List<CheckIn> {
    val off = holidays.map { it.date }.toSet()
    val first = today.withDayOfMonth(1)
    val leave = setOf(first.plusDays(2), first.plusDays(3))
    val days = generateSequence(first) { it.plusDays(1) }.takeWhile { it.isBefore(today) }.filter { it !in off && it !in leave }.toList()
    return days.drop(1).mapIndexed { n, day -> CheckIn(day, "Day", if (n == days.size - 2) "Open" else MyHr.APPROVED, day.atTime(if (n % 7 == 3) LocalTime.of(9, 25) else LocalTime.of(8, 52))) }
}

private fun samplePayslips(today: LocalDate): List<Payslip> = (1..3).map { back ->
    val start = today.withDayOfMonth(1).minusMonths(back.toLong())
    Payslip("SS-$back", start, start.plusMonths(1).minusDays(1), if (back == 3) "48750.50" else "52500")
}
