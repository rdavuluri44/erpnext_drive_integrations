package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.text.font.FontWeight
import com.example.erp.core.AppSettings
import com.example.erp.core.TasksDay
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Attendance
import com.example.erp.core.AttendanceState
import com.example.erp.core.EntryState
import com.example.erp.core.Lead
import com.example.erp.core.MyRequest
import com.example.erp.core.OwnAttendance
import com.example.erp.core.RequestKind
import com.example.erp.core.RequestState
import com.example.erp.core.SitesDay
import com.example.erp.core.Source
import com.example.erp.core.TeamDay
import com.example.erp.core.TeamState
import com.example.erp.core.TodayFacts
import com.example.erp.core.Waiting
import java.time.LocalDateTime
import java.time.LocalTime

/**
 * Test builds only: Today against a stand-in, because there is no sign-in and no server answer yet. Each choice
 * is one made-up day: the seven roles of the plan, and the situations every screen must handle. The numbers are
 * invented and nothing is asked from any server. Remove with the real Today (cleanup list).
 */
enum class Day(val label: String, val who: String) {
    SUPERVISOR("Site supervisor", "Site supervisor · Site A"),
    ENGINEER("Engineer", "Engineer · Site A, Site B"),
    PROJECT_MANAGER("Project manager", "Project manager · 3 sites"),
    HR("HR", "HR · Office"),
    ADMIN("Admin", "Admin · Office"),
    MANAGEMENT("Management", "Management"),
    STAFF("Staff", "Staff · Site A"),
    EVENING("Supervisor, evening", "Site supervisor · Site A"),
    NEW_PERSON("New person", "New here"),
    HOLIDAY("Holiday", "Site supervisor · Site A"),
    OFFLINE("No connection", "Site supervisor · Site A"),
    FAILED("A check failed", "Project manager · 3 sites"),
    QUIET("Nothing waiting", "Staff · Site A"),
}

/** The made-up person of the stand-in's Cockpit (the letters on its account button). */
const val STAND_IN_PERSON = "Test Person"

/**
 * The supervisor's own day, team and rejected entries as the attendance stand-in has them now, so Cockpit says what My
 * attendance and My team show (walk F16). The other roles stay made up.
 */
private fun standInSupervisor(now: LocalDateTime): TodayFacts {
    val today = StandInServer.ownFacts(true).days.orEmpty().firstOrNull { it.attendanceDate == now.toLocalDate() }
    val own = today?.checkOutTime?.let { OwnAttendance(AttendanceState.OUT, it.toLocalTime()) }
        ?: today?.checkInTime?.let { OwnAttendance(AttendanceState.IN, it.toLocalTime()) }
        ?: OwnAttendance(AttendanceState.NOT_IN)
    val team = StandInServer.teamFacts(true)
    val counts = team.teams.values.firstNotNullOfOrNull { it }?.let(Attendance::counts)
    return TodayFacts(
        attendance = own,
        team = counts?.let { TeamDay(it.marked, it.total, if (it.sent < it.total) TeamState.NOT_SENT else TeamState.SENT) },
        returned = team.records.orEmpty().count { EntryState.of(it.state) == EntryState.REJECTED || EntryState.of(it.state) == EntryState.RETURNED },
        // Walk R4: a supervisor has no Faces screen (P159), so no faces card; walk R12: Chat's number is the bar's.
        chatUnread = standInUnreadChats(now),
        // The vault card says the bar's Inbox number: the Inbox stand-in's own list.
        toApprove = Waiting(standInWaiting(now)), online = true,
    )
}

/** The tasks card's numbers: the tasks stand-in's own, counted as the bar counts them before a setting is changed (B51). */
private fun standInTasksDay(now: LocalDateTime): TasksDay {
    fun part(name: String) = if (name in AppSettings.DEFAULTS.tasksCount) standInTasksWaiting(now, listOf(name)) else null
    return TasksDay(part("overdue"), part("today"), part("to_confirm"))
}

private fun facts(day: Day, now: LocalDateTime): TodayFacts = madeUp(day, now).let {
    // A new person, a holiday and the quiet day have no tasks; everyone else has the stand-in's.
    if (day in setOf(Day.NEW_PERSON, Day.HOLIDAY, Day.QUIET)) it else it.copy(tasks = standInTasksDay(now))
}

private fun madeUp(day: Day, now: LocalDateTime): TodayFacts {
    val checkedIn = OwnAttendance(AttendanceState.IN, LocalTime.of(8, 57))
    val supervisor = standInSupervisor(now)
    // The unread numbers are the stand-in lists' own, as the bar counts them (walk R12, F6). Only HR has the Faces
    // screen (P159), so only HR's day has a faces card (walk R4).
    val chat = standInUnreadChats(now)
    val mail = standInUnreadMails(now)
    val manager = TodayFacts(
        attendance = checkedIn, toApprove = Waiting(8, oldestSince = now.minusHours(2)),
        sites = SitesDay(notSent = 1, verified = 1, approved = 1), chatUnread = chat, mailUnread = mail, online = true,
    )
    return when (day) {
        Day.SUPERVISOR -> supervisor
        Day.ENGINEER -> TodayFacts(
            attendance = checkedIn, toVerify = Waiting(12, sites = 2, deadline = now.toLocalDate().atTime(23, 30), urgent = 12), sites = SitesDay(notSent = 1, sent = 1), chatUnread = chat, mailUnread = mail, online = true,
        )
        Day.PROJECT_MANAGER -> manager
        Day.HR -> TodayFacts(attendance = checkedIn, toApprove = Waiting(3, oldestSince = now.minusHours(26)), facesMissing = 14, mailUnread = mail, online = true)
        Day.ADMIN -> TodayFacts(attendance = checkedIn, sites = SitesDay(notSent = 2, sent = 1, verified = 1, approved = 3), mailUnread = mail, online = true)
        Day.MANAGEMENT -> TodayFacts(toApprove = Waiting(5, oldestSince = now.minusHours(5)), sites = SitesDay(notSent = 2, sent = 1, verified = 1, approved = 3), chatUnread = chat, mailUnread = mail, online = true)
        Day.STAFF -> TodayFacts(attendance = OwnAttendance(AttendanceState.NOT_IN, outsideSite = true), myRequest = MyRequest(RequestKind.LEAVE, RequestState.WAITING), chatUnread = chat, online = true)
        Day.EVENING -> TodayFacts(attendance = OwnAttendance(AttendanceState.OUT, LocalTime.of(17, 32)), team = TeamDay(24, 24, TeamState.APPROVED), online = true)
        Day.NEW_PERSON -> TodayFacts(setUp = false, online = true)
        Day.HOLIDAY -> supervisor.copy(holiday = true, returned = 0, chatUnread = 0, toApprove = null)
        Day.OFFLINE -> supervisor.copy(online = false, waitingToSend = 3, asOf = now.minusMinutes(18), offlineHoursLeft = 3)
        Day.FAILED -> manager.copy(failed = listOf(Source.PURCHASES, Source.LEAVE))
        Day.QUIET -> TodayFacts(attendance = null, clockOffMinutes = -12, online = true)
    }
}

@Composable
fun TodayPreviewScreen(onOpen: (Lead) -> Unit, now: LocalDateTime = LocalDateTime.now(), open: Set<Lead> = Lead.entries.toSet(), onAccount: (() -> Unit)? = null, onComputer: (() -> Unit)? = null, computerNote: String = COMPUTER_LATER) {
    var day by rememberSaveable { mutableStateOf(Day.SUPERVISOR) }
    var retried by rememberSaveable { mutableStateOf(false) }
    // The QR button as in a real build: the route where it is offered, otherwise why not.
    Column(Modifier.fillMaxSize()) {
        // The design's test-build marker, and its strip of roles and situations: one capsule each, scrolled sideways.
        Pill(StatusKind.INFO, "Test build data", Modifier.padding(start = Look.Gap, top = 8.dp))
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = Look.Gap, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (each in Day.entries) {
                val chosen = each == day
                Surface(
                    selected = chosen, onClick = { day = each; retried = false }, modifier = Modifier.heightIn(min = Look.Touch), shape = RoundedCornerShape(50),
                    color = if (chosen) Look.Soft else Look.Surface, contentColor = if (chosen) Look.Accent else Look.Ink, border = BorderStroke(if (chosen) 2.dp else Look.LineWidth, if (chosen) Look.Accent else Look.Line),
                ) {
                    Box(Modifier.padding(horizontal = 16.dp), contentAlignment = Alignment.Center) {
                        Text(each.label, style = MaterialTheme.typography.labelMedium, fontWeight = if (chosen) FontWeight.Bold else FontWeight.SemiBold)
                    }
                }
            }
        }
        // "Try again" asks no server here: the stand-in shows the same made-up day with every check answered.
        val shown = facts(day, now).let { if (retried) it.copy(failed = emptyList()) else it }
        Box(Modifier.weight(1f)) { TodayScreen(day.who, shown, now, onOpen, onRefresh = { retried = true }, open = open, person = STAND_IN_PERSON, onAccount = onAccount, onComputer = onComputer, computerNote = computerNote) }
    }
}
