package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Attendance
import com.example.erp.core.HrRead
import com.example.erp.core.LooseWorker
import com.example.erp.core.Outcome
import com.example.erp.core.Part
import com.example.erp.core.Pending
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.PendingTeamRequest
import com.example.erp.core.TeamDecisions
import com.example.erp.core.TeamRequests
import com.example.erp.core.TeamSite
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** A worker a request is about: first team ([change] false) or change of team, with the lead now (a user ID, never shown). */
class TeamWho(val employee: String, val name: String, val change: Boolean, val lead: String?, val pending: Boolean)

/**
 * Teams (A3, core `TeamRequests`) against the server: [reader] for the reads (GET), [writer] for `team_request` through
 * the one [Saver] with its trace and request ID. Blocks: off the main thread. Its reads go straight to the server
 * (never a kept copy: MainActivity gives it the plain reader); a request without an answer is kept in the outbox (TR7).
 */
class ServerTeams(
    private val reader: Transport, writer: Transport, tracer: Tracer,
    /** TR7 (outbox C58): keeps a request whose answer was lost, to send by itself; false: not kept. */
    private val keep: (Pending) -> Boolean = { false },
    /** The outbox's signed-in person (its items are theirs only); null: nothing is kept. */
    private val me: () -> String? = { null },
    /** TR7: the ID of a request with this key already kept in the outbox; null: none. */
    private val keptId: (String) -> String? = { null },
    private val clock: () -> Long = System::currentTimeMillis,
) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    private fun fields(method: String, args: Map<String, String?> = emptyMap()): Pair<Map<String, String?>?, Why?> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return null to it }
        return (reply as Reply.Answer).fields to null
    }

    /** TR1: the sites where this person asks for teams, from the start answer. */
    fun sites(): Part<List<TeamSite>> {
        val (boot, why) = fields(ServerAttendance.BOOTSTRAP)
        if (boot == null) return Part.Missing(why ?: Why.UNREADABLE)
        val sites = Attendance.teamSites(mapOf("sites" to ServerAttendance.nested(boot["sites"]))) ?: return Part.Missing(Why.UNREADABLE)
        return Part.Shown(TeamRequests.sites(sites))
    }

    /** TR3: the site's waiting requests. */
    fun waiting(site: String): Part<List<PendingTeamRequest>> {
        val (got, why) = fields(TeamDecisions.LIST, mapOf("site" to site, "state" to "Pending"))
        if (got == null) return Part.Missing(why ?: Why.UNREADABLE)
        return TeamDecisions.rows(ServerAttendance.nested(got["value"]))?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** TR2 or the site's team: the workers found by [search], for a first team ([change] false) or a change. */
    fun find(site: TeamSite, change: Boolean, search: String): Part<List<TeamWho>> {
        if (!change) {
            val (got, why) = fields(TeamRequests.UNASSIGNED, mapOf("site" to site.name, "search" to search.trim()))
            if (got == null) return Part.Missing(why ?: Why.UNREADABLE)
            val workers = TeamRequests.unassigned(ServerAttendance.nested(got["workers"])) ?: return Part.Missing(Why.UNREADABLE)
            return Part.Shown(workers.map { w: LooseWorker -> TeamWho(w.employee, w.name, false, null, w.pending) })
        }
        // The team of the shift now, else the site's first shift: the same people (a team is not per shift).
        val shift = site.shiftNow ?: site.shifts.firstOrNull()?.name ?: return Part.Shown(emptyList())
        val (got, why) = fields(ServerAttendance.TEAM, Attendance.teamArgs(site.name, shift) + ("search" to search.trim()))
        if (got == null) return Part.Missing(why ?: Why.UNREADABLE)
        val sheet = Attendance.teamSheet(got.mapValues { (k, v) -> if (k == "workers") ServerAttendance.nested(v) else v }) ?: return Part.Missing(Why.UNREADABLE)
        return Part.Shown(sheet.workers.map { TeamWho(it.employee, it.employeeName, true, it.supervisor, it.teamRequestPending) })
    }

    /** TR7: whether a request with [key] waits in the outbox already (it is sent by itself, never twice). */
    fun waitsKept(key: String): Boolean = keptId(key) != null

    /** TR7: the request kept in the outbox under its own ID, with exactly what was sent; false when it could not be. */
    fun keepLost(id: String, args: Map<String, String?>, what: String, employee: String, key: String): Boolean {
        val who = me() ?: return false
        return keep(Pending(id, TeamRequests.REQUEST, args, what, "team|$employee", key, who, clock(), tried = true))
    }

    /** TR5: one request under [id] (also the tracking number), and the refusal's `code` when the server gave one. */
    fun ask(id: String, args: Map<String, String?>): Pair<SaveResult, String?> {
        TeamRequestIds.sending = true
        try {
            return saver.save(id, "Ask for a team", TeamRequests.REQUEST, args) to codes.take(id)
        } finally {
            TeamRequestIds.sending = false
        }
    }
}

/** The request ID of each request not answered for good, in memory only: a retry is the same request. Wiped at sign-out. */
internal object TeamRequestIds {
    private val ids = HashMap<String, String>()
    var sending by mutableStateOf(false)

    @Synchronized
    fun of(key: String): String = ids.getOrPut(key) { UUID.randomUUID().toString() }

    @Synchronized
    fun forget(key: String) {
        ids.remove(key)
    }

    @Synchronized
    fun clear() = ids.clear()
}

@Composable
private fun TeamsPage(onBack: () -> Unit, title: String, content: @Composable ColumnScope.() -> Unit) {
    // Workers' names and teams: no screenshot and no picture in the recent apps, in every build.
    KeepOffScreenshots()
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            content()
        }
    }
}

/**
 * Teams under More (A3): a site's waiting team requests, "Ask for a first team" (a worker without a team) and "Change a
 * worker's team"; each request with the new lead, optional remarks and the fingerprint. The approver decides it.
 */
@Composable
fun TeamsScreen(server: ServerTeams, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    var sites by remember { mutableStateOf<Part<List<TeamSite>>?>(null) }
    var chosen by remember { mutableStateOf<String?>(null) }
    var waiting by remember { mutableStateOf<Part<List<PendingTeamRequest>>?>(null) }
    // The step on screen: null the list; false/true finding a worker for a first team / a change; then the request.
    var finding by remember { mutableStateOf<Boolean?>(null) }
    var who by remember { mutableStateOf<TeamWho?>(null) }
    LaunchedEffect(version) { sites = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.sites() } }
    val list = (sites as? Part.Shown)?.value.orEmpty()
    val site = list.firstOrNull { it.name == chosen } ?: list.firstOrNull()
    LaunchedEffect(site?.name, version) {
        waiting = null
        site?.let { s -> waiting = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.waiting(s.name) } }
    }
    val person = who
    val find = finding
    when {
        site != null && person != null -> AskPage(server, sign, site, person, onBack = { who = null }, onDone = { who = null; finding = null; version++ })
        site != null && find != null -> FindPage(server, site, find, onBack = { finding = null }) { who = it }
        else -> TeamsPage(onLeave, "Teams") {
            Text("Ask for a new worker's first team, or for a change of team. The approver decides each request in their Inbox; until then nothing changes.",
                style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            when (val now = sites) {
                null -> Status(StatusKind.WAIT, "Reading your sites.")
                is Part.Missing -> MissingRead(now.why, { sites = null; version++ })
                is Part.Shown -> if (site == null) Notice(StatusKind.INFO, "You ask for teams at no site.") else {
                    if (list.size > 1) {
                        Eyebrow("Site")
                        for (s in list) Choice(s.label, s.name == site.name, { chosen = s.name })
                    }
                    MainButton("Ask for a first team", { finding = false })
                    OutlineButton("Change a worker's team", { finding = true })
                    SectionHeader("Waiting for approval")
                    when (val w = waiting) {
                        null -> Status(StatusKind.WAIT, "Reading the requests.")
                        is Part.Missing -> MissingRead(w.why, { version++ })
                        is Part.Shown -> {
                            if (w.value.isEmpty()) Text("No team request of this site waits.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                            for (r in w.value) RowCard(R.drawable.ic_groups, r.employeeName, TeamRequests.line(r), pill = StatusKind.WAIT to "Waiting")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FindPage(server: ServerTeams, site: TeamSite, change: Boolean, onBack: () -> Unit, onPick: (TeamWho) -> Unit) {
    val scope = rememberCoroutineScope()
    var search by remember(change) { mutableStateOf("") }
    var found by remember(change) { mutableStateOf<Part<List<TeamWho>>?>(null) }
    var reading by remember(change) { mutableStateOf(false) }
    fun look() {
        if (reading) return
        reading = true
        scope.launch {
            try {
                found = withContext(Dispatchers.IO) { server.find(site, change, search) }
            } finally {
                reading = false
            }
        }
    }
    LaunchedEffect(change) { look() }
    TeamsPage(onBack, if (change) "Change a worker's team" else "Ask for a first team") {
        Text(if (change) "Workers of ${site.label}." else "Workers without a team.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        OutlinedTextField(search, { search = it.take(100) }, Modifier.fillMaxWidth(), label = { Text("Find a worker by name or ID") }, singleLine = true,
            textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
        OutlineButton("Find", { look() })
        when (val now = found) {
            null -> Status(StatusKind.WAIT, "Reading the workers.")
            is Part.Missing -> MissingRead(now.why, { look() })
            is Part.Shown -> {
                if (reading) Status(StatusKind.WAIT, "Reading the workers.")
                if (now.value.isEmpty()) Text("No worker found.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                for (w in now.value) {
                    val lead = w.lead?.let { site.supervisors[it] ?: "a lead of another site" }
                    val text = listOfNotNull(w.employee, lead?.let { "Lead now: $it" }).joinToString(" · ")
                    if (w.pending) RowCard(R.drawable.ic_groups, w.name, text, pill = StatusKind.WAIT to "A request waits")
                    else RowCard(R.drawable.ic_groups, w.name, text, chevron = true, onClick = { onPick(w) })
                }
            }
        }
    }
}

@Composable
private fun AskPage(server: ServerTeams, sign: (String, (Boolean, String?) -> Unit) -> Unit, site: TeamSite, who: TeamWho, onBack: () -> Unit, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    var lead by remember(who.employee) { mutableStateOf<String?>(null) }
    var remarks by remember(who.employee) { mutableStateOf("") }
    var answer by remember(who.employee) { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var done by remember(who.employee) { mutableStateOf(false) }
    // Sent without an answer: Try again sends exactly this again (its key), nothing else.
    var kept by remember(who.employee) { mutableStateOf<Pair<String, Map<String, String?>>?>(null) }
    var asking by remember(who.employee) { mutableStateOf(false) }
    var onWay by remember(who.employee) { mutableStateOf(false) }
    val shown = remember(who.employee) { AtomicBoolean(true) }
    DisposableEffect(who.employee) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } }
    val back = { if (!(onWay || TeamRequestIds.sending)) (if (done) onDone() else onBack()) }
    val leads = TeamRequests.leads(site, who.lead)

    // One request (its key and exactly what goes, with its request ID): sent, and kept by the outbox when no answer came.
    fun go(key: String, sent: Map<String, String?>, id: String) {
        onWay = true
        scope.launch {
            try {
                // TR7: kept already (an earlier try): the outbox sends it by itself, never a second time from here.
                if (withContext(Dispatchers.IO) { server.waitsKept(key) }) {
                    kept = null
                    done = true
                    answer = StatusKind.WAIT to TeamRequests.KEPT
                    return@launch
                }
                val (result, code) = withContext(Dispatchers.IO) { server.ask(id, sent) }
                when {
                    result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> {
                        TeamRequestIds.forget(key)
                        kept = null
                        done = true
                        answer = StatusKind.OK to (if (Requests.repeated(result.fields)) SAVED_BEFORE else TeamRequests.ASKED)
                    }
                    result.outcome == Outcome.NO_CONNECTION || result.outcome == Outcome.SERVER_FAILED || code == "in_progress" -> {
                        // TR7 (MD 9 Dec: automatic, no human retry): kept and sent by itself under the same request ID.
                        if (withContext(Dispatchers.IO) { server.keepLost(id, sent, "Team request: ${who.name}", who.employee, key) }) {
                            // The outbox owns its ID now (waitsKept stops a second send while it waits); the same request
                            // asked later, after the kept one was answered, gets a new ID.
                            TeamRequestIds.forget(key)
                            kept = null
                            done = true
                            answer = StatusKind.WAIT to TeamRequests.KEPT
                        } else {
                            kept = key to sent
                            answer = StatusKind.NONE to (Requests.sentence(code) ?: result.sentence)
                        }
                    }
                    else -> {
                        TeamRequestIds.forget(key)
                        kept = null
                        answer = StatusKind.BAD to (TeamRequests.refusal(code) ?: result.sentence)
                    }
                }
            } finally {
                onWay = false
            }
        }
    }

    fun send(key: String, leadName: String) {
        if (asking || onWay || TeamRequestIds.sending) return
        asking = true
        sign("Ask for a team: ${who.name}, lead $leadName") { signed, trouble ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            // The request ID only now (signed); the payload carries it too.
            val id = TeamRequestIds.of(key)
            val sent = TeamRequests.args(site.name, lead, who.employee, remarks, id)
            if (sent == null) {
                answer = StatusKind.WARN to (TeamRequests.problem(lead, remarks) ?: TeamRequests.NO_LEAD)
                return@sign
            }
            go(key, sent, id)
        }
    }

    TeamsPage(back, who.name) {
        Text(if (who.change) "Change of team at ${site.label}. Lead now: ${who.lead?.let { site.supervisors[it] } ?: "not known here"}." else "First team at ${site.label}.",
            style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        answer?.let { (kind, words) -> Notice(kind, words) }
        val again = kept
        when {
            onWay || TeamRequestIds.sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> MainButton("Back to Teams", back)
            // TR7: only where the outbox could not keep it; the same request again, already signed for.
            again != null -> MainButton("Try again", { go(again.first, again.second, TeamRequestIds.of(again.first)) })
            leads.isEmpty() -> Notice(StatusKind.INFO, "This site has no other lead to choose.")
            else -> {
                SectionHeader("The new team's lead")
                for ((user, name) in leads) Choice(name, user == lead, { lead = user; answer = null })
                ReasonField(remarks, { remarks = it.take(TeamRequests.REMARKS_MAX + 1); answer = null }, "Remarks (optional, up to 2,000 characters)")
                MainButton("Ask with your fingerprint", {
                    val chosen = lead
                    val problem = TeamRequests.problem(chosen, remarks)
                    if (problem != null || chosen == null) answer = StatusKind.WARN to (problem ?: TeamRequests.NO_LEAD)
                    else send(TeamRequests.key(site.name, chosen, who.employee, remarks), site.supervisors[chosen] ?: "")
                })
            }
        }
        if (!done) OutlineButton("Back", back)
    }
}
