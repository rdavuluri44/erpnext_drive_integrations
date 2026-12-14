package com.example.erp.app

import androidx.compose.foundation.layout.ColumnScope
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
import com.example.erp.core.AdminPhone
import com.example.erp.core.AdminSetting
import com.example.erp.core.AdminUser
import com.example.erp.core.Outcome
import com.example.erp.core.PeopleStep
import com.example.erp.core.Presence
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.SetupChoice
import com.example.erp.core.SetupOptions
import com.example.erp.core.SignedDecision
import com.example.erp.core.SiteForm
import com.example.erp.core.SiteMember
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/*
 * The admin's jobs on the key phone (b113, rules in core AdminPhone; MD, 8 and 13 December 2026: every admin action
 * on the phone, nothing pointed to a computer): People (roles, account on or off), Settings, Site setup. Every change
 * is a signed decision: one fingerprint, a reason, one request ID; kept and sent again by itself after a lost answer
 * (core SignedDecision SD6); while the outbox keeps one, its page says so and offers nothing (SD13). Nothing is kept
 * on the phone; no screenshot in any build (AdminPage).
 */

private typealias Sign = (String, (Boolean, String?) -> Unit) -> Unit

/** A change ready to sign: [key] finds its request ID, [args] go without it, [says] is the fingerprint question's line. */
internal class AdminChange(val key: String, val method: String, val label: String, val args: Map<String, String?>, val says: String)

/**
 * One signed change on its own page: [form] draws the fields and calls its argument with the change (or the reason it
 * cannot go yet). The answer in words by [result] and [refusal]; after [AdminPhone.stale] codes only "Read the list again".
 */
@Composable
internal fun ChangePage(
    server: ServerAdminLists, sign: Sign, title: String, held: Boolean, onBack: () -> Unit, onFresh: () -> Unit,
    result: (Map<String, String?>) -> Pair<Boolean, String>,
    refusal: (String?, String) -> String = { code, sentence -> AdminPhone.refusal(code) ?: sentence },
    form: @Composable ColumnScope.(submit: (AdminChange?, String?) -> Unit) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var answer by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var done by remember { mutableStateOf(false) }
    var stale by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    var onWay by remember { mutableStateOf(false) }
    var sent by remember { mutableStateOf(false) }
    var kept by remember { mutableStateOf<AdminChange?>(null) }
    val shown = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } }
    val back = { if (!(onWay || AdminListIds.sending)) (if (sent) onFresh() else onBack()) }
    WhenHeldEnds(held, onFresh)

    fun send(change: AdminChange) {
        if (asking || onWay || AdminListIds.sending) return
        asking = true
        sign(change.says) { signed, trouble ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            sent = true
            onWay = true
            // The request ID only now (signed): a change never sent leaves none behind. A retry finds the same one.
            val id = AdminListIds.of(change.key)
            scope.launch {
                try {
                    val (got, code) = withContext(Dispatchers.IO) { server.change(id, change.label, change.method, change.args + ("request_id" to id)) }
                    // SD6: kept on the phone with its signature; it sends by itself, so no Try again.
                    if (got.kept) {
                        kept = null
                        done = true
                        answer = StatusKind.WAIT to got.sentence
                    } else when (got.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            AdminListIds.forget(change.key)
                            kept = null
                            done = true
                            val (ok, words) = result(got.fields)
                            answer = (if (ok) StatusKind.OK else StatusKind.WARN) to (if (ok && Requests.repeated(got.fields)) SAVED_BEFORE else words)
                        }
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> if (got.unsafe) {
                            AdminListIds.forget(change.key)
                            kept = null
                            answer = StatusKind.BAD to got.sentence
                        } else {
                            kept = change
                            answer = StatusKind.NONE to got.sentence
                        }
                        else -> if (code == "in_progress") {
                            kept = change
                            answer = StatusKind.NONE to refusal(code, got.sentence)
                        } else {
                            AdminListIds.forget(change.key)
                            kept = null
                            stale = AdminPhone.stale(code)
                            answer = StatusKind.BAD to refusal(code, got.sentence)
                        }
                    }
                } finally {
                    onWay = false
                }
            }
        }
    }

    AdminPage(back, title) {
        answer?.let { (kind, words) -> Notice(kind, words) }
        val again = kept
        when {
            onWay || AdminListIds.sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> MainButton("Back to the list", back)
            stale -> MainButton("Read the list again", back)
            held -> Notice(StatusKind.WAIT, SignedDecision.KEPT)
            again != null -> {
                Text("Reason: ${again.args["reason"]}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                MainButton("Try again", { send(again) })
            }
            else -> form { change, problem -> if (change == null) answer = StatusKind.WARN to (problem ?: Presence.REASON_SHORT) else send(change) }
        }
    }
}

/** The reason field with its problem under it (5 to 1,000 characters, as every admin change). */
@Composable
private fun Reason(reason: String, onChange: (String) -> Unit) {
    ReasonField(reason, { onChange(Presence.limit(it)) }, "Reason (5 to 1,000 characters)")
    if (reason.isNotEmpty()) Presence.reasonProblem(reason)?.let { Status(StatusKind.WARN, it) }
}

@Composable
private fun Field(label: String, value: String, onChange: (String) -> Unit, keyboard: KeyboardType = KeyboardType.Text, lines: Boolean = false) {
    OutlinedTextField(
        value, onChange, Modifier.fillMaxWidth(), label = { Text(label) }, singleLine = !lines, minLines = if (lines) 3 else 1,
        textStyle = MaterialTheme.typography.bodyLarge, keyboardOptions = KeyboardOptions(keyboardType = keyboard), shape = RoundedCornerShape(Look.Corner),
    )
}

private fun line(person: AdminUser): String = listOfNotNull(
    if (person.roles.isEmpty()) "No roles" else "Roles: " + person.roles.joinToString(", "),
    "This is you".takeIf { person.own },
).joinToString(". ")

// P242 (owner, 14 December 2026): "ERP access off", in the app's plain words "company system access" (the words check forbids "ERP"); never the person's sign-in.
private fun state(person: AdminUser) = if (person.enabled) StatusKind.OK to "Company system access on" else StatusKind.NONE to "Company system access off"

/** Admin: People (A1). Search a person, give or take a role from the allowed list, switch the account off or on. */
@Composable
fun PeopleScreen(server: ServerAdminLists, sign: Sign, onLeave: () -> Unit) {
    var search by remember { mutableStateOf("") }
    var asked by remember { mutableStateOf("") }
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.users(asked) }
    var opened by remember { mutableStateOf<String?>(null) }
    var step by remember { mutableStateOf<PeopleStep?>(null) }
    val again: () -> Unit = { version++ }
    val users = read?.value
    val person = users?.items?.firstOrNull { it.user == opened }
    if (person != null && read.problem == null) {
        val chosen = step
        if (chosen != null) {
            PeopleChange(server, sign, person, chosen, users.assignable, onBack = { step = null }, onFresh = { step = null; opened = null; again() })
            return
        }
        AdminPage({ opened = null }, person.person) {
            val (kind, words) = state(person)
            Status(kind, words)
            Text(line(person), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            val steps = AdminPhone.steps(person, users.assignable)
            if (person.own) Text("Another admin changes your own account.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
            val roles = steps.filter { it.role != null }
            if (roles.isNotEmpty()) SectionHeader("Roles")
            else if (!person.own) Text("No role may be given or taken on the phone. The owner decides which roles are on that list.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            for (each in roles) OutlineButton(each.button, { step = each }, danger = each.kind == PeopleStep.Kind.TAKE)
            val account = steps.filter { it.role == null }
            if (account.isNotEmpty()) SectionHeader("Account")
            for (each in account) OutlineButton(each.button, { step = each }, danger = each.kind == PeopleStep.Kind.OFF || each.kind == PeopleStep.Kind.BLOCK)
        }
        return
    }
    AdminPage(onLeave, "People") {
        Field("Search by name", search, { search = it.take(100) })
        MainButton("Search", { asked = search; again() })
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the people.")
            users == null -> ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = again)
            else -> {
                if (read.problem != null) ActionMessage(StatusKind.NONE, read.problem, "Try again", onAct = again)
                if (users.assignable.isNotEmpty()) Text("Roles you can give or take here: ${users.assignable.joinToString(", ")}.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (users.items.isEmpty()) Notice(StatusKind.INFO, "Nobody found.")
                if (users.count >= users.limit && users.limit > 0) Notice(StatusKind.INFO, "Only the first ${users.limit} are shown. Search by name to find someone.")
                for (row in users.items) {
                    RowCard(R.drawable.ic_person, row.person, line(row), pill = state(row), chevron = true, onClick = if (read.problem == null) ({ opened = row.user }) else null)
                }
            }
        }
    }
}

@Composable
private fun PeopleChange(server: ServerAdminLists, sign: Sign, person: AdminUser, step: PeopleStep, assignable: List<String>, onBack: () -> Unit, onFresh: () -> Unit) {
    var reason by remember { mutableStateOf("") }
    val held = heldDecision(setOf(AdminPhone.ROLE_SET, AdminPhone.USER_ENABLE, com.example.erp.core.AdminLists.BLOCK), person.user, "user")
    val block = step.kind == PeopleStep.Kind.BLOCK
    ChangePage(
        server, sign, "${step.button}: ${person.person}", held, onBack, onFresh,
        // The block's answer step by step, as on Phones (core AdminLists.blockResult).
        result = { fields ->
            if (!block) AdminPhone.peopleResult(step, fields)
            else com.example.erp.core.AdminLists.blockResult(fields["code"], ServerAttendance.nested(fields["steps"])).let { read ->
                !read.partly to (listOf(read.headline(false)) + read.lines.map { it.words }).joinToString(" ")
            }
        },
        refusal = { code, sentence -> (if (block) com.example.erp.core.AdminLists.blockRefusal(code) else AdminPhone.refusal(code)) ?: sentence },
    ) { submit ->
        when (step.kind) {
            PeopleStep.Kind.BLOCK -> Notice(StatusKind.WARN, com.example.erp.core.AdminLists.BLOCK_WARNING)
            PeopleStep.Kind.OFF -> Notice(StatusKind.WARN, AdminPhone.OFF_WARNING)
            PeopleStep.Kind.TAKE -> Notice(StatusKind.WARN, "They lose what this role lets them do, at once.")
            else -> Unit
        }
        Reason(reason) { reason = it }
        OutlineButton("${step.button} with your fingerprint", {
            val args = AdminPhone.peopleArgs(person, step, assignable, reason)
            submit(
                args?.let { AdminChange(AdminPhone.peopleKey(person, step, reason), step.kind.method, step.button, it, "${step.button}: ${person.person}. Reason: ${it["reason"]}") },
                Presence.reasonProblem(reason),
            )
        }, danger = step.kind != PeopleStep.Kind.GIVE && step.kind != PeopleStep.Kind.ON)
    }
}

/** Admin: Settings (A4). Every page and setting with its value; a change signed; the owner's security settings read only. */
@Composable
fun AdminSettingsScreen(server: ServerAdminLists, sign: Sign, onLeave: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.settings() }
    var opened by remember { mutableStateOf<Pair<String, String>?>(null) }
    val again: () -> Unit = { version++ }
    val item = read?.value?.flatMap { it.items }?.firstOrNull { it.page to it.key == opened }
    if (item != null && item.mayChange && read.problem == null) {
        SettingChange(server, sign, item, onBack = { opened = null }, onFresh = { opened = null; again() })
        return
    }
    AdminPage(onLeave, "Settings") {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the settings.")
            read.value == null -> ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = again)
            else -> {
                if (read.problem != null) ActionMessage(StatusKind.NONE, read.problem, "Try again", onAct = again)
                if (read.value.isEmpty()) Notice(StatusKind.INFO, "No settings to show.")
                for (page in read.value) {
                    SectionHeader(page.title)
                    for (each in page.items) {
                        val text = listOfNotNull(AdminPhone.valueWords(each), each.range?.let { "Allowed: $it" }, AdminPhone.OWNER_ONLY.takeIf { !each.mayChange }).joinToString("\n")
                        RowCard(
                            R.drawable.ic_fact_check, each.label, text, pill = if (each.ownerOnly) StatusKind.WARN to "Security" else null,
                            chevron = each.mayChange, onClick = if (each.mayChange && read.problem == null) ({ opened = each.page to each.key }) else null,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun SettingChange(server: ServerAdminLists, sign: Sign, item: AdminSetting, onBack: () -> Unit, onFresh: () -> Unit) {
    var value by remember { mutableStateOf(item.value) }
    var reason by remember { mutableStateOf("") }
    // Review 7: held by page and key (two pages may share a key).
    val held = heldWhere(setOf(AdminPhone.SETTING_SET)) { it["page"] == item.page && it["key"] == item.key }
    ChangePage(
        server, sign, item.label, held, onBack, onFresh, result = AdminPhone::settingResult, refusal = { code, sentence -> AdminPhone.settingRefusal(code, sentence) ?: sentence },
    ) { submit ->
        Text("Now: ${AdminPhone.valueWords(item)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        item.range?.let { Text("Allowed: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
        if (item.default.isNotEmpty()) Text("Default: ${item.default.replace("\n", ", ")}. Leave it empty to use the default.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        if (item.ownerOnly) Notice(StatusKind.WARN, "This is a security setting.")
        Field(if (item.list) "New value (one per line)" else "New value", value, { value = it.take(2000) }, lines = item.list)
        Reason(reason) { reason = it }
        OutlineButton("Save with your fingerprint", {
            val args = AdminPhone.settingArgs(item, value, reason)
            submit(
                args?.let { AdminChange(AdminPhone.settingKey(item, value, reason), AdminPhone.SETTING_SET, "Change a setting", it, "Change ${item.label} to \"${it["value"].orEmpty().ifEmpty { "the default" }}\". Reason: ${it["reason"]}") },
                AdminPhone.settingProblem(item, value, reason),
            )
        })
    }
}

/** What the site setup has open: a site's form ([name] null: a new site), or the two standard shifts. */
private sealed interface SiteOpen {
    data class Site(val name: String?) : SiteOpen
    data object Shifts : SiteOpen
}

/** Admin: Site setup (A2). The sites; a new one or a change to one (members and shifts too); the two standard shifts. */
@Composable
fun SiteSetupScreen(server: ServerAdminLists, sign: Sign, onLeave: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.siteSetup() }
    var open by remember { mutableStateOf<SiteOpen?>(null) }
    val again: () -> Unit = { version++ }
    val setup = read?.value
    val held = heldWhere(setOf(AdminPhone.SAVE_SITE, AdminPhone.CREATE_SHIFTS))
    when (val now = open) {
        SiteOpen.Shifts -> {
            var reason by remember { mutableStateOf("") }
            ChangePage(server, sign, "The two standard shifts", held, { open = null }, { open = null; again() }, result = AdminPhone::siteResult) { submit ->
                Text("Makes the day shift (07:00 to 19:00) and the night shift (19:00 to 07:00) where they are missing. Nothing else changes.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                Reason(reason) { reason = it }
                OutlineButton("Make the shifts with your fingerprint", {
                    submit(AdminPhone.shiftsArgs(reason)?.let { AdminChange(AdminPhone.shiftsKey(reason), AdminPhone.CREATE_SHIFTS, "Make the standard shifts", it, "Make the day and night shifts. Reason: ${it["reason"]}") }, Presence.reasonProblem(reason))
                })
            }
            return
        }
        is SiteOpen.Site -> if (setup != null && read.problem == null) {
            SitePage(server, sign, now.name, setup.second, held, onBack = { open = null }, onFresh = { open = null; again() })
            return
        }
        null -> Unit
    }
    AdminPage(onLeave, "Site setup") {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the sites.")
            setup == null -> ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = again)
            else -> {
                if (read.problem != null) ActionMessage(StatusKind.NONE, read.problem, "Try again", onAct = again)
                val fresh = read.problem == null
                if (fresh) OutlineButton("Set up a new site", { open = SiteOpen.Site(null) })
                if (fresh) OutlineButton("Make the two standard shifts", { open = SiteOpen.Shifts })
                if (setup.first.isEmpty()) Notice(StatusKind.INFO, "No sites yet.")
                for (row in setup.first) {
                    RowCard(
                        R.drawable.ic_fact_check, row.siteName, row.company ?: "", pill = if (row.enabled) StatusKind.OK to "In use" else StatusKind.NONE to "Switched off",
                        chevron = true, onClick = if (fresh) ({ open = SiteOpen.Site(row.name) }) else null,
                    )
                }
            }
        }
    }
}

/** A site's form: read first when it exists ([name]); saved whole (`save_site` replaces members and assets). */
@Composable
private fun SitePage(server: ServerAdminLists, sign: Sign, name: String?, options: SetupOptions, held: Boolean, onBack: () -> Unit, onFresh: () -> Unit) {
    var version by remember { mutableIntStateOf(0) }
    val read = if (name != null) rememberListed(version) { server.site(name) } else null
    val start = if (name == null) SiteForm() else read?.value
    if (start == null || (read != null && read.problem != null)) {
        AdminPage(onBack, "Site") {
            if (read == null) Status(StatusKind.WAIT, "Reading the site.")
            else ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = { version++ })
        }
        return
    }
    var form by remember(start) { mutableStateOf(start) }
    var reason by remember { mutableStateOf("") }
    var who by remember { mutableStateOf("") }
    var role by remember { mutableStateOf("Supervisor") }
    var asset by remember { mutableStateOf("") }
    val words = options.users.associate { it.name to it.words }
    ChangePage(server, sign, if (name == null) "New site" else form.siteName.ifBlank { "Site" }, held, onBack, onFresh, result = AdminPhone::siteResult) { submit ->
        Field("Site name", form.siteName, { form = form.copy(siteName = it.take(140)) })
        Picks("Company", options.companies, form.company) { form = form.copy(company = it, project = "") }
        Picks("Project", options.projects.filter { it.company == null || it.company == form.company }, form.project, search = true) { form = form.copy(project = it) }
        Picks("Day shift", options.shifts, form.dayShift) { form = form.copy(dayShift = it) }
        Picks("Night shift", options.shifts, form.nightShift) { form = form.copy(nightShift = it) }
        if (options.shifts.isEmpty()) Text("No shifts yet: make the two standard shifts first (Site setup).", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        SectionHeader("Place")
        Field("Latitude (empty: none)", form.latitude, { form = form.copy(latitude = it.take(20)) }, KeyboardType.Decimal)
        Field("Longitude (empty: none)", form.longitude, { form = form.copy(longitude = it.take(20)) }, KeyboardType.Decimal)
        Field("Radius in metres", form.radiusM, { form = form.copy(radiusM = it.take(10)) }, KeyboardType.Decimal)
        Field("Most allowed place error in metres", form.maximumAccuracyM, { form = form.copy(maximumAccuracyM = it.take(10)) }, KeyboardType.Decimal)
        SwitchRow("Engineer checks the marks", "An engineer verifies the team's attendance before the project manager.", form.engineerVerification, { form = form.copy(engineerVerification = it) })
        SwitchRow("Team photo needed", "The supervisor takes a team photo with the marks.", form.teamPhotoRequired, { form = form.copy(teamPhotoRequired = it) })
        SwitchRow("Poor signal site", "The phone's place is often rough here (a tunnel, a basement).", form.poorGpsSite, { form = form.copy(poorGpsSite = it) })
        SectionHeader("People", count = form.members.size.toString())
        for (member in form.members) {
            // Review 2: a switched-off member row stays off and says so.
            RowCard(R.drawable.ic_person, words[member.user] ?: "Name not known", AdminPhone.roleWords(member.teamRole), pill = if (member.enabled) null else StatusKind.NONE to "Switched off")
            SmallAction("Remove from the site", { form = form.copy(members = form.members - member) }, says = "Remove ${words[member.user] ?: "this person"} from the site", danger = true)
        }
        Field("Add a person: search by name", who, { who = it.take(100) })
        if (who.isNotBlank()) {
            val found = options.users.filter { it.words.contains(who.trim(), ignoreCase = true) }.take(8)
            if (found.isEmpty()) Text("Nobody found.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            for ((teamRole, roleWords) in AdminPhone.TEAM_ROLES) Choice(roleWords, role == teamRole, { role = teamRole })
            for (each in found) OutlineButton("Add ${each.words} as ${AdminPhone.roleWords(role)}", {
                form = form.copy(members = form.members.filterNot { it.user == each.name && it.teamRole == role } + SiteMember(each.name, role))
                who = ""
            })
        }
        SectionHeader("Machines", count = form.assets.size.toString())
        val assetWords = options.assets.associate { it.name to it.words }
        for (each in form.assets) {
            RowCard(R.drawable.ic_fact_check, assetWords[each] ?: each, "")
            SmallAction("Remove from the site", { form = form.copy(assets = form.assets - each) }, says = "Remove ${assetWords[each] ?: each} from the site", danger = true)
        }
        Field("Add a machine: search by name", asset, { asset = it.take(100) })
        if (asset.isNotBlank()) {
            val found = options.assets.filter { (it.company == null || it.company == form.company) && it.name !in form.assets && it.words.contains(asset.trim(), ignoreCase = true) }.take(8)
            if (found.isEmpty()) Text("No machine found.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            for (each in found) OutlineButton("Add ${each.words}", { form = form.copy(assets = form.assets + each.name); asset = "" })
        }
        Reason(reason) { reason = it }
        OutlineButton("Save the site with your fingerprint", {
            val args = AdminPhone.siteArgs(form, reason)
            submit(
                args?.let { AdminChange(AdminPhone.siteKey(form, reason), AdminPhone.SAVE_SITE, "Save a site", it, "Save the site ${form.siteName.trim()}: ${form.members.size} people. Reason: ${it["reason"]}") },
                AdminPhone.siteProblem(form, reason),
            )
        })
    }
}

/** One choice of a list, as round marks; long lists with a search line (at most 8 shown). */
@Composable
private fun Picks(title: String, choices: List<SetupChoice>, chosen: String, search: Boolean = false, onPick: (String) -> Unit) {
    SectionHeader(title)
    var typed by remember { mutableStateOf("") }
    val long = search || choices.size > 8
    if (long) Field("Search $title".lowercase().replaceFirstChar { it.uppercase() }, typed, { typed = it.take(100) })
    val shown = if (!long) choices else choices.filter { it.name == chosen || (typed.isNotBlank() && it.words.contains(typed.trim(), ignoreCase = true)) }.take(8)
    if (choices.isEmpty()) Text("None to choose from.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    for (each in shown) Choice(each.words, each.name == chosen, { onPick(each.name) })
}
