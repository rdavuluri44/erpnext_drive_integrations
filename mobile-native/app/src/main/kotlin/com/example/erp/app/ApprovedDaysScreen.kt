package com.example.erp.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.example.erp.core.ApprovedDays
import com.example.erp.core.DayWords
import com.example.erp.core.EntryState
import com.example.erp.core.Exceptions
import com.example.erp.core.HrWrites
import com.example.erp.core.ListRow
import com.example.erp.core.Part
import com.example.erp.core.TeamSite
import com.example.erp.core.Why
import java.time.LocalDate

/*
 * P24 (owner, 22 and 23 December 2026; rules in core ApprovedDays): HR finds an approved day by site and date and cancels it
 * with one fingerprint. The list shows worker, site, date, shift and state only; the photo opens after the cancel, in Attendance
 * problems. Read live as the person, nothing kept, off screenshots (AdminPage).
 */

private typealias SignDay = (String, (Boolean, String?) -> Unit) -> Unit

/** The approved days of one site and date: the site (asked only with more than one), the date, the days, a page at a time. */
@Composable
internal fun ApprovedDaysPage(server: ServerHrPeople, writes: ServerAdminLists, sign: SignDay, onLeave: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    var sites by remember { mutableStateOf<Part<List<TeamSite>>?>(null) }
    var chosen by remember { mutableStateOf<TeamSite?>(null) }
    val today = remember { LocalDate.now() }
    var day by remember { mutableStateOf(today) }
    var round by remember { mutableIntStateOf(0) }
    var opened by remember { mutableStateOf<ListRow?>(null) }
    LaunchedEffect(version) {
        sites = null
        sites = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.sites() }
    }
    val list = (sites as? Part.Shown)?.value.orEmpty()
    val site = chosen ?: list.singleOrNull()
    val row = opened
    if (row != null) return ApprovedDayPage(writes, sign, row, onBack = { opened = null }, onFresh = { opened = null; round++ })
    if (site == null) return AdminPage(onLeave, ApprovedDays.TITLE) {
        when (val now = sites) {
            null -> Status(StatusKind.WAIT, "Reading your sites.")
            is Part.Missing -> MissingRead(now.why, again = { version++ })
            is Part.Shown -> {
                if (list.isEmpty()) Notice(StatusKind.INFO, ApprovedDays.NO_SITES) else SectionHeader("Site")
                for (each in list) RowCard(R.drawable.ic_groups, each.label, "", chevron = true, onClick = { chosen = each })
            }
        }
    }
    val days = rememberPaged(Triple(site.name, day, round)) { start -> server.approvedDays(day, site.name, start) }
    AdminPage({ if (chosen != null) chosen = null else onLeave() }, ApprovedDays.TITLE) {
        Text(ApprovedDays.MEANS, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        Text(site.label, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        DayPick("Day", day, today, DayWords.markChips(today), { !it.isAfter(today) }, null, { day = it }) // no sentence: nothing is marked here
        PagedRows(days, R.drawable.ic_person, ApprovedDays.EMPTY, onOpen = { opened = it }, pill = StatusKind.OK to EntryState.APPROVED.word)
    }
}

/** One approved day: who, where, when; "Cancel this day" leads to the questions. A cancel kept on the phone: said, no button. */
@Composable
private fun ApprovedDayPage(writes: ServerAdminLists, sign: SignDay, row: ListRow, onBack: () -> Unit, onFresh: () -> Unit) {
    var cancelling by remember(row) { mutableStateOf(false) }
    val heldAt = heldMadeAt(setOf(ApprovedDays.CANCEL)) { it["name"] == row.name }
    if (cancelling) return CancelDayPage(writes, sign, row, heldAt, onBack = { cancelling = false }, onFresh = onFresh)
    WhenHeldEnds(heldAt != null, onFresh)
    AdminPage(onBack, row.title) {
        DayFacts(row)
        Status(StatusKind.OK, EntryState.APPROVED.word)
        if (heldAt != null) Notice(StatusKind.WAIT, HrWrites.kept(heldAt)) else OutlineButton(ApprovedDays.CANCEL_BUTTON, { cancelling = true }, danger = true)
    }
}

/** The day in words with its shift, and the Employee number, so two shifts of one date and two workers of one name are told apart. */
@Composable
private fun DayFacts(row: ListRow) {
    Text(row.line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    Text("Employee number: ${row.facts["employee"]}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
}

/** What is right, why it happened and the reason, then one fingerprint (the admin's signed page). */
@Composable
private fun CancelDayPage(writes: ServerAdminLists, sign: SignDay, row: ListRow, heldAt: Long?, onBack: () -> Unit, onFresh: () -> Unit) {
    var what by remember(row) { mutableStateOf<String?>(null) }
    var cause by remember(row) { mutableStateOf<String?>(null) }
    var reason by remember(row) { mutableStateOf("") }
    ChangePage(
        writes, sign, ApprovedDays.CANCEL_TITLE, heldAt != null, onBack, onFresh,
        result = ApprovedDays::result, refusal = { code, sentence -> ApprovedDays.refusal(code) ?: sentence },
        keptWords = { HrWrites.kept(heldAt ?: System.currentTimeMillis()) },
    ) { submit ->
        Text(row.title, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        DayFacts(row)
        Text(ApprovedDays.CANCEL_MEANS, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        SectionHeader(ApprovedDays.WHAT_QUESTION)
        for ((word, text) in ApprovedDays.WHAT) Choice(text, what == word, { what = word })
        SectionHeader(Exceptions.QUESTION)
        for (each in Exceptions.REJECT_CAUSES) Choice(Exceptions.causeWord(each), cause == each, { cause = each })
        ReasonField(reason, { reason = ApprovedDays.limit(it) }, ApprovedDays.REASON_LABEL)
        MainButton(ApprovedDays.CONFIRM, {
            val args = ApprovedDays.cancelArgs(row, what, cause, reason)
            submit(args?.let { AdminChange(HrWrites.key(ApprovedDays.CANCEL, it), ApprovedDays.CANCEL, ApprovedDays.WHAT_KEPT, it, ApprovedDays.says(row, it)) }, ApprovedDays.problem(what, cause, reason))
        })
        OutlineButton(ApprovedDays.KEEP, onBack)
    }
}
