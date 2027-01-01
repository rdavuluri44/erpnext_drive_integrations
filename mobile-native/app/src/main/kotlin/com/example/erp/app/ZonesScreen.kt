package com.example.erp.app

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import com.example.erp.core.Attendance
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.OutsideRule
import com.example.erp.core.Outcome
import com.example.erp.core.PeopleFound
import com.example.erp.core.PlaceRead
import com.example.erp.core.Presence
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.SiteZones
import com.example.erp.core.TeamSite
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WalkInvitation
import com.example.erp.core.Zone
import com.example.erp.core.ZoneApprover
import com.example.erp.core.ZoneStep
import com.example.erp.core.Zones
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Site zones against the server (rules in core `Zones`; P215, S8): [reader] for the lists (GET), [writer] for the steps
 * through the one [Saver] with its trace. [admin]: the person is the admin (core `Facts.manager`), who sees every site
 * and changes the settings and invitations; otherwise the sites where the person is the project manager. The server
 * decides again on every call. Nothing is kept on the phone.
 */
class ServerZones(private val reader: Transport, writer: Transport, tracer: Tracer, private val isAdmin: () -> Boolean) {
    val admin: Boolean get() = isAdmin()
    // The steps whose call never left the phone (no signal before sending), by tracking number.
    private val notSent = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()
    private val codes = RefusalCodes { method, args, id ->
        writer.call(method, args, id).also { if (it is Reply.NoConnection && !it.sent) notSent += id else notSent -= id }
    }
    private val saver = Saver(tracer, codes)

    private fun problem(reply: Reply): String? {
        if (reply is Reply.Answer && reply.status !in 200..299) Zones.refusal(reply.fields["code"])?.let { return it }
        return HrRead.why(reply)?.sentence
    }

    private fun <T> read(method: String, args: Map<String, String?>, parse: (Map<String, String?>) -> T?): Listed<T> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        problem(reply)?.let { return Listed(null, it, offline = reply is Reply.NoConnection, keeps = com.example.erp.core.Recovery.keeps(reply)) }
        return parse((reply as Reply.Answer).fields)?.let { Listed(it, null) } ?: Listed(null, Zones.UNREADABLE)
    }

    /** The sites shown: every site of `bootstrap` for the admin, else the person's sites as project manager. */
    fun sites(): Listed<List<TeamSite>> = read(ServerAttendance.BOOTSTRAP, emptyMap()) { boot ->
        Attendance.teamSites(mapOf("sites" to ServerAttendance.nested(boot["sites"])))?.filter { admin || it.approver }
    }

    fun zones(site: String): Listed<SiteZones> = read(Zones.ZONES, mapOf("site" to site)) {
        Zones.site(it, ServerAttendance.nested(it["zones"]), ServerAttendance.nested(it["main_boundary"]))
    }

    fun invitations(site: String): Listed<List<WalkInvitation>> = read(Zones.INVITATIONS, mapOf("site" to site)) { Zones.invitations(ServerAttendance.nested(it["invitations"])) }

    /** Z9 (b91, cleanup 3.56 f): the admin's people search for an invitation; [query] already as [Zones.query] gives it. */
    fun people(query: String, site: String): Listed<PeopleFound> = read(Zones.PEOPLE, Zones.peopleArgs(query, site)) { Zones.people(ServerAttendance.nested(it["people"]), it["more"]) }

    /**
     * One step: its result, the refusal's `code` when the server gave one, and whether the call surely never left the
     * phone. The zone calls take no request ID: never sent again by itself.
     */
    fun send(label: String, method: String, args: Map<String, String?>): ZoneSent {
        val id = UUID.randomUUID().toString()
        val result = saver.save(id, label, method, args)
        return ZoneSent(result, codes.take(id), notSent.remove(id))
    }
}

class ZoneSent(val result: SaveResult, val code: String?, val notSent: Boolean)

/** b86 review 1: the words after a step without an answer, by whether it left the phone; no Try again (no request ID). */
internal fun lostWords(sent: ZoneSent): String = if (sent.notSent) Zones.NOT_SENT else Zones.NOT_TOLD

/** A step's answer in words; [back]: the page offers only the way back to the list, which is read again. */
private class ZoneAnswer(val kind: StatusKind, val words: String, val back: Boolean)

/** One step at a time: the fingerprint question, then the call, then its answer in words. */
private class ZoneSending(private val server: ServerZones, private val sign: (String, (Boolean, String?) -> Unit) -> Unit, private val scope: CoroutineScope) {
    var busy by mutableStateOf(false)
    var answer by mutableStateOf<ZoneAnswer?>(null)

    fun send(question: String, label: String, method: String, args: Map<String, String?>, words: (Map<String, String?>) -> String?) {
        if (busy) return
        busy = true
        answer = null
        sign(question) { signed, trouble ->
            if (!signed) {
                busy = false
                answer = ZoneAnswer(StatusKind.NONE, trouble ?: "Not signed. Nothing was sent.", back = false)
                return@sign
            }
            scope.launch {
                try {
                    val sent = withContext(Dispatchers.IO) { server.send(label, method, args) }
                    val result = sent.result
                    val code = sent.code
                    answer = when (result.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> words(result.fields)?.let { ZoneAnswer(StatusKind.OK, it, back = true) } ?: ZoneAnswer(StatusKind.WARN, Zones.ANSWER_UNREADABLE, back = true)
                        // No request ID here: never sent again by itself; the list read again shows what was kept.
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> when {
                            result.unsafe -> ZoneAnswer(StatusKind.BAD, result.sentence, back = false)
                            // P216: paused by the server: nothing was done; the form stays, to send again later.
                            result.paused -> ZoneAnswer(StatusKind.NONE, Zones.PAUSED, back = false)
                            // Nothing left the phone: the form stays, to send when there is signal.
                            sent.notSent -> ZoneAnswer(StatusKind.NONE, lostWords(sent), back = false)
                            else -> ZoneAnswer(StatusKind.NONE, lostWords(sent), back = true)
                        }
                        else -> ZoneAnswer(StatusKind.BAD, Zones.refusal(code) ?: result.sentence, back = Zones.stale(code))
                    }
                } finally {
                    busy = false
                }
            }
        }
    }
}

@Composable
internal fun Field(label: String, value: String, onChange: (String) -> Unit, keyboard: KeyboardType = KeyboardType.Text) {
    OutlinedTextField(
        value, onChange, Modifier.fillMaxWidth(), label = { Text(label) }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge,
        keyboardOptions = KeyboardOptions(keyboardType = keyboard), shape = RoundedCornerShape(Look.Corner),
    )
}

/** The answer and what can be done next: Back to the zones after a step that ended, else the page's own [form]. */
@Composable
private fun Answered(sending: ZoneSending, onDone: () -> Unit, form: @Composable () -> Unit) {
    sending.answer?.let { Notice(it.kind, it.words) }
    when {
        sending.busy -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
        sending.answer?.back == true -> MainButton("Back to the zones", onDone)
        else -> form()
    }
}

private sealed interface ZonePage {
    data object Settings : ZonePage
    data object Circle : ZonePage
    data class Step(val zone: Zone, val step: ZoneStep) : ZonePage
    data object Invite : ZonePage

    /** b91: a walk of the site's edge, or with [zone] of a new zone. */
    data class Walk(val zone: Boolean) : ZonePage

    /** b144: a new zone drawn on the map. */
    data object Draw : ZonePage
}

/**
 * Site zones (P215): for each site its zones (name, kind, state), its three settings, and for the admin the open walk
 * invitations. The admin changes the settings and invites someone to walk the site; the admin or the site's project
 * manager adds a circle zone; the zone approver (the server's `may_decide`) approves, declines or stops using a zone.
 * Each step is signed with the fingerprint and sent once. [place] reads this phone's place for a circle's centre and a
 * walk. [walk] (b91): the admin walks the site's edge or a new zone (the server lets the admin, or an invited person).
 * [open]: the site to show first (its ID), when it is one of the person's.
 */
@Composable
fun ZonesScreen(server: ServerZones, place: PlaceReader, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, walk: ServerWalk? = null, open: String? = null) {
    var version by remember { mutableIntStateOf(0) }
    // Without a connection the sites are read again by themselves once it is back.
    val read = rememberListed(version, byItself = true) { server.sites() }
    var chosen by remember { mutableStateOf<TeamSite?>(null) }
    var asked by remember(open) { mutableStateOf(open) }
    val sites = read?.value
    val only = sites?.singleOrNull()
    (chosen ?: sites?.firstOrNull { it.name == asked })?.let { site ->
        SiteZonesPage(server, site, place, sign, walk, onBack = { if (only != null) onLeave() else { chosen = null; asked = null } })
        return
    }
    if (only != null) {
        SiteZonesPage(server, only, place, sign, walk, onBack = onLeave)
        return
    }
    AdminPage(onLeave, "Site zones", test = TestPage.SITE_ZONES) {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading your sites.")
            sites == null -> ListedProblem(read) { version++ }
            sites.isEmpty() -> Notice(StatusKind.INFO, "You look after the zones of no site.")
            else -> {
                Text("Zones are the places of a site where a check-in counts as at the site.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                for (site in sites) RowCard(R.drawable.ic_fact_check, site.label, "Its zones and settings", chevron = true, onClick = { chosen = site })
            }
        }
    }
}

@Composable
private fun SiteZonesPage(server: ServerZones, site: TeamSite, place: PlaceReader, sign: (String, (Boolean, String?) -> Unit) -> Unit, walk: ServerWalk?, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    var page by remember { mutableStateOf<ZonePage?>(null) }
    val sending = remember { ZoneSending(server, sign, scope) }
    // Each list is read again by itself once the connection is back, what is drawn and the last answer in words stay; never
    // while a form, a walk or a drawing is open, or something is signed or sent.
    val quiet = page == null && !sending.busy
    val read = rememberListed(version, byItself = quiet) { server.zones(site.name) }
    val invitations = if (server.admin) rememberListed(version, byItself = quiet) { server.invitations(site.name) } else null
    val again: () -> Unit = { page = null; sending.answer = null; version++ }
    val zones = read?.value
    val zoneWalks = walk?.let { rememberZoneWalks(it) } == true

    page?.let { open ->
        val back: () -> Unit = {
            if (sending.answer?.back == true) again()
            else if (!sending.busy) {
                page = null
                sending.answer = null
            }
        }
        when {
            zones == null -> page = null
            open == ZonePage.Settings -> SettingsPage(site, zones, sending, back, again)
            open == ZonePage.Circle -> CirclePage(site, zones.mayDecide, place, sending, back, again)
            open is ZonePage.Step -> StepPage(site, open, sending, back, again)
            open == ZonePage.Invite -> InvitePage(server, site, sending, back, again)
            open is ZonePage.Walk -> walk?.let { WalkPage(it, site.name, site.label, open.zone, place, mayDecide = zones.mayDecide, approveSigned = zones.approveSigned, onBack = again) }
            open == ZonePage.Draw -> walk?.let { DrawFencePage(it, site.name, site.label, place, mayDecide = zones.mayDecide, approveSigned = zones.approveSigned, onWalk = { page = ZonePage.Walk(zone = zoneWalks) }, onBack = again) }
        }
        return
    }

    AdminPage({ if (!sending.busy) onBack() }, "Zones: ${site.label}", test = TestPage.SITE_ZONES) {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the zones.")
            zones == null -> ListedProblem(read, byItself = quiet, again = again)
            else -> {
                if (read.problem != null) ActionMessage(StatusKind.NONE, read.problem, "Try again", onAct = again)
                val fresh = read.problem == null && !sending.busy
                sending.answer?.let { Notice(it.kind, it.words) }
                Eyebrow("Settings")
                for (line in Zones.settingsLines(zones.settings)) Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                if (server.admin && fresh) OutlineButton("Change the zone settings", { sending.answer = null; page = ZonePage.Settings })
                Eyebrow("Zones")
                if (zones.walked) Status(StatusKind.OK, Zones.WALKED)
                if (zones.zones.isEmpty() && !zones.walked) Text(Zones.NONE_YET, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                val now = LocalDateTime.now()
                for (zone in zones.zones) {
                    RowCard(R.drawable.ic_fact_check, zone.label, Zones.line(zone, now), pill = adminTone(zone.state.tone) to zone.state.word)
                    // F15 (b144): a drawn zone's check on site, only when the server says.
                    zone.onSite?.let { (confirmed, words) -> Status(if (confirmed) StatusKind.OK else StatusKind.INFO, words) }
                    if (fresh) for (step in Zones.steps(zone, zones.mayDecide)) {
                        OutlineButton("${step.button} ${zone.label}", { sending.answer = null; page = ZonePage.Step(zone, step) }, danger = step != ZoneStep.APPROVE)
                    }
                }
                if (fresh && (server.admin || site.approver)) OutlineButton("Add a circle zone", { sending.answer = null; page = ZonePage.Circle })
                // b91 (3.56 a): the server lets the admin walk any site; anyone else walks with an invitation (More, Walk a site).
                if (fresh && server.admin && walk != null) {
                    Eyebrow("Walk")
                    OutlineButton("Walk the edge of the site", { sending.answer = null; page = ZonePage.Walk(zone = false) })
                    // b91 review 1: a zone walk only on a server whose walk takes `zone`.
                    if (zoneWalks) OutlineButton("Walk a new zone", { sending.answer = null; page = ZonePage.Walk(zone = true) })
                    // b144: or draw it on the map, once a build has a map (the page says when the server cannot, and offers the walk).
                    if (buildFenceMap() != null) OutlineButton("Draw a new zone on the map", { sending.answer = null; page = ZonePage.Draw })
                }
                if (invitations != null) Invitations(site, invitations, fresh, sending, onDone = again, onInvite = { sending.answer = null; page = ZonePage.Invite })
            }
        }
    }
}

@Composable
private fun Invitations(site: TeamSite, read: Listed<List<WalkInvitation>>?, fresh: Boolean, sending: ZoneSending, onDone: () -> Unit, onInvite: () -> Unit) {
    Eyebrow("Walk invitations")
    Text("Open invitations to walk this site. Cancel one that is no longer needed.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    val list = read?.value
    if (list != null && read.problem != null) Status(StatusKind.NONE, read.problem) // also over a kept empty list
    when {
        read == null -> Status(StatusKind.WAIT, "Reading the invitations.")
        list == null -> {
            Status(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", report = true)
            if (!sending.busy && sending.answer?.back != true) SmallAction("Try again", onDone)
        }
        list.isEmpty() -> Text("No open invitation.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        else -> {
            val now = LocalDateTime.now()
            for (one in list) {
                RowCard(R.drawable.ic_person, one.to, Zones.invitationLine(one, now), pill = StatusKind.WAIT to "Open")
                if (fresh && read.problem == null) OutlineButton("Cancel the invitation of ${one.to}", {
                    sending.send("Cancel the walk invitation of ${one.to} at ${site.label}", "Cancel a walk invitation", Zones.CANCEL_INVITE, mapOf("token" to one.name)) {
                        "Cancelled. The invitation can no longer be used."
                    }
                }, danger = true)
            }
        }
    }
    if (sending.answer?.back == true) OutlineButton("Read the list again", onDone)
    // b91 (3.56 f): the walk screen exists, so the admin invites someone (the server: `people` and `issue_token`, admin only).
    if (fresh) OutlineButton("Invite someone to walk this site", onInvite)
}

/**
 * Z9 (b91, 3.56 f): the admin finds a person by name and invites them to walk the site once (`issue_token`, signed
 * with the fingerprint, sent once). The invited person sees it under More, "Walk a site" (`bootstrap` `granted`); the
 * token itself is never shown. A second invitation while one is open is refused `token_already_open`, in its words.
 */
@Composable
private fun InvitePage(server: ServerZones, site: TeamSite, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    var typed by remember { mutableStateOf("") }
    var found by remember { mutableStateOf<Listed<PeopleFound>?>(null) }
    var reading by remember { mutableStateOf(false) }
    AdminPage(onBack, "Invite someone to walk") {
        Text(site.label, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Answered(sending, onDone) {
            Text("The person walks the edge of the site, or a new zone, once with the app. They see the invitation under More.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            Field("Name of the person", typed, { typed = it.take(100) })
            val query = Zones.query(typed)
            if (reading) Status(StatusKind.WAIT, "Finding people.")
            else MainButton("Find", {
                if (query != null) {
                    reading = true
                    scope.launch {
                        found = withContext(Dispatchers.IO) { server.people(query, site.name) }
                        reading = false
                    }
                }
            }, enabled = query != null)
            if (query == null) Text(Zones.refusal("query_too_short") ?: "", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            val list = found?.value
            when {
                reading || found == null -> Unit
                list == null -> Status(if (found?.offline == true) StatusKind.NONE else StatusKind.BAD, found?.problem ?: "", report = true)
                list.people.isEmpty() -> Text(Zones.NOBODY, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                else -> {
                    for (who in list.people) {
                        RowCard(R.drawable.ic_person, who.shown, "Invite to walk ${site.label} once")
                        OutlineButton("Invite ${who.shown}", {
                            sending.send(Zones.inviteQuestion(site.label, who), "Invite someone to walk a site", Zones.INVITE, Zones.inviteArgs(site.name, who)) { fields ->
                                val until = Attendance.time(fields["expires_at"])?.let { " It is open until ${Format.dateTime(it, LocalDateTime.now())}." }.orEmpty()
                                "Invited. ${who.shown} sees it under More, Walk a site.$until"
                            }
                        })
                    }
                    if (list.more) Text(Zones.MORE, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                }
            }
        }
    }
}

@Composable
private fun SettingsPage(site: TeamSite, zones: SiteZones, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    val now = zones.settings
    var approver by remember { mutableStateOf(now.approver) }
    var outside by remember { mutableStateOf(now.outside) }
    var km by remember { mutableStateOf(now.maxKm?.stripTrailingZeros()?.toPlainString().orEmpty()) }
    var reason by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    AdminPage(onBack, "Zone settings: ${site.label}", test = TestPage.SITE_ZONES) {
        Answered(sending, onDone) {
            Eyebrow("Who approves a new zone")
            for (each in ZoneApprover.entries) Choice(each.word, approver == each, { approver = each })
            Eyebrow("A check-in outside every zone")
            for (each in OutsideRule.entries) Choice("${each.word}: ${Zones.outsideWords(each)}", outside == each, { outside = each })
            Eyebrow("How far a zone may be from the site")
            Field("Distance in km (1 to 200)", km, { km = it.take(6) }, KeyboardType.Decimal)
            ReasonField(reason, { reason = Presence.limit(it) }, Zones.REASON_LABEL)
            problem?.let { Status(StatusKind.WARN, it) }
            MainButton("Save with your fingerprint", {
                val args = Zones.settingsArgs(site.name, now, approver, outside, km, reason)
                problem = when {
                    km.isNotBlank() && Zones.kmTyped(km) == null -> Zones.KM_PROBLEM
                    Presence.reasonProblem(reason) != null -> Presence.reasonProblem(reason)
                    args == null -> "Nothing was changed."
                    else -> null
                }
                if (args != null && problem == null) {
                    sending.send(Zones.settingsQuestion(site.label, args), "Change the zone settings", Zones.SETTINGS, args) { "Saved. The zone settings of ${site.label} are changed." }
                }
            })
        }
    }
}

@Composable
private fun CirclePage(site: TeamSite, mayDecide: Boolean, place: PlaceReader, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    var name by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var latitude by remember { mutableStateOf("") }
    var longitude by remember { mutableStateOf("") }
    var radius by remember { mutableStateOf("") }
    var note by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var reading by remember { mutableStateOf(false) }
    AdminPage(onBack, "Add a circle zone", test = TestPage.SITE_ZONES) {
        Text(site.label, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
        Answered(sending, onDone) {
            Text("A circle around a centre. Stand at the centre and use this phone's place, or type it.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            Field("Name of the zone", name, { name = it.take(Zones.LABEL_MAX + 10) })
            if (reading) Status(StatusKind.WAIT, "Finding this phone's place.")
            else OutlineButton("Use this phone's place as the centre", {
                reading = true
                note = null
                place.read { found ->
                    reading = false
                    note = when (found) {
                        is PlaceRead.Missing -> StatusKind.WARN to found.why.line
                        is PlaceRead.Fix -> if (found.mock) StatusKind.WARN to "This place comes from an app that makes up places, so it is not used."
                        else Zones.centreTooRough(found.accuracyM)?.let { StatusKind.WARN to it } ?: run {
                            latitude = Zones.typed(found.latitude)
                            longitude = Zones.typed(found.longitude)
                            StatusKind.OK to "This phone's place, within ${found.accuracyM.toInt()} m."
                        }
                    }
                }
            })
            note?.let { (kind, words) -> Status(kind, words) }
            Field("Latitude of the centre", latitude, { latitude = it.take(14) }, KeyboardType.Decimal)
            Field("Longitude of the centre", longitude, { longitude = it.take(14) }, KeyboardType.Decimal)
            Field("Radius in metres", radius, { radius = it.take(6) }, KeyboardType.Number)
            // Z11: only a person who may approve zones can have it in use at once; for anyone else it waits.
            if (mayDecide) ReasonField(reason, { reason = Presence.limit(it) }, Zones.REASON_OPTIONAL)
            else Text(Zones.WAITS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            MainButton("Add with your fingerprint", {
                val said = if (mayDecide) reason else ""
                val args = Zones.circleArgs(site.name, name, latitude, longitude, radius, said)
                if (args == null) note = StatusKind.WARN to (Zones.circleProblem(name, latitude, longitude, radius, said) ?: "Check what you typed.")
                else sending.send(Zones.circleQuestion(site.label, args), "Add a circle zone", Zones.CIRCLE, args, Zones::answered)
            })
        }
    }
}

@Composable
private fun StepPage(site: TeamSite, open: ZonePage.Step, sending: ZoneSending, onBack: () -> Unit, onDone: () -> Unit) {
    var reason by remember { mutableStateOf("") }
    var problem by remember { mutableStateOf<String?>(null) }
    val zone = open.zone
    AdminPage(onBack, "${open.step.button} ${zone.label}", test = TestPage.SITE_ZONES) {
        RowCard(R.drawable.ic_fact_check, zone.label, Zones.line(zone, LocalDateTime.now()), pill = adminTone(zone.state.tone) to zone.state.word)
        Answered(sending, onDone) {
            // P298 (M3): before approving a drawn zone, its area and what still has to happen.
            if (open.step == ZoneStep.APPROVE && zone.drawn) Notice(StatusKind.INFO, com.example.erp.core.DrawnFence.APPROVE_DRAWN)
            if (open.step == ZoneStep.RETIRE) Notice(StatusKind.WARN, "Check-ins in this zone no longer count as at the site. It stays in the list as history.")
            ReasonField(reason, { reason = Presence.limit(it) }, Zones.REASON_LABEL)
            problem?.let { Status(StatusKind.WARN, it) }
            OutlineButton("${open.step.button} with your fingerprint", {
                val args = Zones.stepArgs(open.step, zone, reason)
                problem = Presence.reasonProblem(reason)
                if (args != null) sending.send(Zones.stepQuestion(open.step, zone, site.label), "${open.step.button} a zone", Zones.method(open.step), args, Zones::answered)
            }, danger = open.step != ZoneStep.APPROVE)
        }
    }
}
