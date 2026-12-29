package com.example.erp.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.example.erp.core.AdminLists
import com.example.erp.core.AdminPhone
import com.example.erp.core.AdminSetting
import com.example.erp.core.AdminUser
import com.example.erp.core.BlockLine
import com.example.erp.core.ComputerChanges
import com.example.erp.core.Outcome
import com.example.erp.core.PeopleStep
import com.example.erp.core.Presence
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.SettingFilter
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
 * is a signed decision: one fingerprint, a reason, one request ID. After a lost answer the outbox keeps it and tries
 * again (core SignedDecision SD6), but the server takes it only within `decision_signature_seconds`, so the page never
 * promises that it is sent; while the outbox keeps one, its page says so and offers nothing (SD13). No list is kept on
 * the phone; no screenshot (AdminPage), but for the list of Site setup in a test build (TestPage).
 */

internal typealias Sign = (String, (Boolean, String?) -> Unit) -> Unit

/** A change ready to sign: [key] finds its request ID, [args] go without it, [says] is the fingerprint question's line. */
internal class AdminChange(val key: String, val method: String, val label: String, val args: Map<String, String?>, val says: String)

/** The answer of a question already answered (P364: the same request once more; its signature was made with it). */
private val SIGNED: Sign = { _, done -> done(true, null) }

/**
 * One signed change on its own page: [form] draws the fields and calls its argument with the change (or the reason it
 * cannot go yet). The answer in words by [result] and [refusal]; after [AdminPhone.stale] codes only "Read the list again".
 */
@Composable
internal fun ChangePage(
    server: ServerAdminLists, sign: Sign, title: String, held: Boolean, onBack: () -> Unit, onFresh: () -> Unit,
    result: (Map<String, String?>) -> Pair<Boolean, String>,
    refusal: (String?, String) -> String = { code, sentence -> AdminPhone.refusal(code) ?: sentence },
    /** The kept-notice in this page's own words (HR's writes: when it was made offline, core HrWrites HW17); null: SignedDecision.KEPT. */
    keptWords: (() -> String)? = null,
    doneLabel: String = "Back to the list",
    /** The parts of a done answer, each with its own mark (the three steps of a block). */
    parts: (Map<String, String?>) -> List<BlockLine> = { emptyList() },
    /** A change done only in part may be sent again under a new request ID, with the same reason and a new fingerprint. */
    againWhenPartly: Boolean = false,
    /** Says the request ID under the answer, so support can find the change. */
    showId: Boolean = false,
    /** A refusal the caller answers itself (its code and words), leaving this page; false: said here, as usual. */
    onRefused: (code: String?, words: String) -> Boolean = { _, _ -> false },
    /**
     * P364: a change the outbox never keeps. While its answer is not clear (core ComputerChanges.lost) the page says these
     * words and sends the same request again by itself (same ID, same signature, no new question). null: "Try again".
     */
    askAgain: String? = null,
    /** With [askAgain]: its words once [asksItself] is false. */
    askedOut: String = "",
    /** With [askAgain]: false once it no longer asks by itself (the time is over); then "Try again" sends the same request. */
    asksItself: () -> Boolean = { true },
    /** With [askAgain]: true: once the time is over nothing is sent again from here, only "Back to the list", read again. */
    leavesWhenOver: Boolean = false,
    /** The words of a done answer that the server only repeats: an earlier try was carried out. */
    repeated: (Map<String, String?>) -> String = { SAVED_BEFORE },
    /** With [askAgain]: said in place of a refusal that comes after a lost try and does not tell what became of it (core ComputerChanges.unsure); null: the refusal's own words. */
    unsureWords: String? = null,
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
    var partly by remember { mutableStateOf<AdminChange?>(null) }
    var lines by remember { mutableStateOf<List<BlockLine>>(emptyList()) }
    var sentId by remember { mutableStateOf<String?>(null) }
    var timeOver by remember { mutableStateOf(false) }
    var lostOne by remember { mutableStateOf(false) }
    // Said beside a "Partly done" that still stands: a second try the fingerprint did not sign.
    var notSigned by remember { mutableStateOf<String?>(null) }
    val shown = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } }
    val back = { if (!(onWay || AdminListIds.sending)) (if (sent) onFresh() else onBack()) }
    WhenHeldEnds(held && !onWay, onFresh) // not while this page sends: the answer is its own

    fun send(change: AdminChange, question: Sign = sign) {
        if (asking || onWay || AdminListIds.sending) return
        asking = true
        question(change.says) { signed, trouble ->
            if (!shown.get()) return@question
            asking = false
            if (!signed) {
                val words = trouble ?: "Not signed. Nothing was sent."
                if (partly != null) notSigned = words else answer = StatusKind.NONE to words
                return@question
            }
            // From this moment, not from the call's own start: nothing beside this page may leave it either.
            AdminListIds.sending = true
            notSigned = null
            sent = true
            onWay = true
            done = false
            partly = null
            lines = emptyList()
            answer = null
            // The request ID only now (signed): a change never sent leaves none behind. A retry finds the same one.
            val id = AdminListIds.of(change.key)
            sentId = id
            scope.launch {
                try {
                    val (got, code) = withContext(Dispatchers.IO) { server.change(id, change.label, change.method, change.args + ("request_id" to id)) }
                    // SD6: the outbox keeps it with its signature and tries again for a short time, so no Try again here.
                    if (got.kept) {
                        kept = null
                        done = true
                        answer = StatusKind.WAIT to (keptWords?.invoke() ?: got.sentence)
                    } else if (askAgain != null && ComputerChanges.lost(got, code)) {
                        kept = change
                        lostOne = true
                        timeOver = !asksItself()
                        answer = StatusKind.WAIT to if (timeOver) askedOut else askAgain
                    } else when (got.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            AdminListIds.forget(change.key)
                            kept = null
                            done = true
                            val (ok, words) = result(got.fields)
                            lines = parts(got.fields)
                            if (!ok && againWhenPartly) partly = change
                            answer = (if (ok) StatusKind.OK else StatusKind.WARN) to (if (ok && Requests.repeated(got.fields)) repeated(got.fields) else words)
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
                            val words = unsureWords.takeIf { lostOne && ComputerChanges.unsure(got, code) } ?: refusal(code, got.said.takeIf { askAgain != null } ?: got.sentence)
                            if (!onRefused(code, words)) {
                                stale = AdminPhone.stale(code)
                                answer = StatusKind.BAD to words
                            }
                        }
                    }
                } finally {
                    onWay = false
                }
                // Also when the page went before the call began.
            }.invokeOnCompletion { AdminListIds.sending = false }
        }
    }

    AdminPage(back, title) {
        answer?.let { (kind, words) -> Notice(kind, words) }
        notSigned?.let { Notice(StatusKind.NONE, it) }
        for (line in lines) Status(if (line.ok) StatusKind.OK else StatusKind.BAD, line.words, report = true)
        if (showId && done) sentId?.let { SelectionContainer { Text("Request ID: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) } }
        val again = kept
        val rest = partly
        when {
            onWay || AdminListIds.sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> {
                if (rest != null) MainButton("Try again", { send(rest) })
                if (rest != null) OutlineButton(doneLabel, back) else MainButton(doneLabel, back)
            }
            stale -> MainButton("Read the list again", back)
            held -> Notice(StatusKind.WAIT, keptWords?.invoke() ?: SignedDecision.KEPT)
            again != null -> {
                again.args["reason"]?.let { Text("Reason: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                if (askAgain == null) MainButton("Try again", { send(again) })
                else if (timeOver) (if (leavesWhenOver) MainButton("Back to the list", back) else SmallAction("Try again", { send(again, SIGNED) }))
                else {
                    val next: () -> Unit = {
                        if (asksItself()) send(again, SIGNED)
                        else {
                            timeOver = true
                            answer = StatusKind.WAIT to askedOut
                        }
                    }
                    AutoRecover(true, next)
                    QuietRetry { if (leavesWhenOver) next() else send(again, SIGNED) }
                }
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

/** The filters above the people, from what the list already holds: no call of their own. */
private enum class PeopleFilter(val word: String, val takes: (AdminUser) -> Boolean) {
    ON("Access on", { it.enabled }), OFF("Access off", { !it.enabled }), ADMINS("Admins", { it.admin })
}

/** Admin: People (A1). Search a person, give or take a role from the allowed list, switch the account off or on. */
@Composable
fun PeopleScreen(server: ServerAdminLists, sign: Sign, onLeave: () -> Unit, /** SD22: this person's page first. */ open: String? = null) {
    var search by remember { mutableStateOf("") }
    // Searched by the sign-in name, so the person is found however long the list is.
    var asked by remember { mutableStateOf(open.orEmpty()) }
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.users(asked) }
    var opened by remember { mutableStateOf(open) }
    var step by remember { mutableStateOf<PeopleStep?>(null) }
    var filter by remember { mutableStateOf<PeopleFilter?>(null) }
    val again: () -> Unit = { if (open != null && asked == open) asked = search; version++ }
    val users = read?.value
    val person = users?.items?.firstOrNull { it.user == opened }
    if (person != null && read.problem == null) {
        val chosen = step
        if (chosen != null) {
            PeopleChange(server, sign, person, chosen, users.assignable, onBack = { step = null }, onFresh = { step = null; opened = null; again() })
            return
        }
        AdminPage({ opened = null; if (open != null && asked == open) again() }, person.person) {
            val (kind, words) = state(person)
            Status(kind, words)
            Text(line(person), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            val steps = AdminPhone.steps(person, users.assignable)
            if (person.own) LockedLine(AdminPhone.OWN_ACCOUNT)
            val roles = steps.filter { it.role != null }
            if (roles.isNotEmpty()) SectionHeader("Roles")
            else if (!person.own) Text("No role may be given or taken on the phone. The owner decides which roles are on that list.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            for (each in roles) OutlineButton(each.button, { step = each }, danger = each.kind == PeopleStep.Kind.TAKE)
            // The roles they hold that nobody gives or takes here: readable, with the padlock.
            val fixed = person.roles.filterNot { it in users.assignable }
            if (!person.own && fixed.isNotEmpty()) LockedLine("Not changed here: ${fixed.joinToString(", ")}. ${AdminPhone.PROFILE_NOTE}")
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
                if (users.items.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (each in PeopleFilter.entries) ChoiceChip("${each.word} (${users.items.count(each.takes)})", each == filter, { filter = each.takeIf { it != filter } })
                }
                val rows = users.items.filter { filter?.takes?.invoke(it) != false }
                if (rows.isEmpty()) Notice(StatusKind.INFO, "Nobody found.")
                if (users.count >= users.limit && users.limit > 0) Notice(StatusKind.INFO, "Only the first ${users.limit} are shown. Search by name to find someone.")
                for (row in rows) {
                    RowCard(R.drawable.ic_person, row.person, line(row), pill = state(row), chevron = true, onClick = if (read.problem == null) ({ opened = row.user }) else null)
                }
            }
        }
    }
}

private fun blocked(fields: Map<String, String?>) = AdminLists.blockResult(fields["code"], ServerAttendance.nested(fields["steps"]))

/** What cannot be changed here, in full ink with the padlock: never a pale grey button. */
@Composable
private fun LockedLine(text: String) = Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
    Icon(painterResource(R.drawable.ic_lock_owner), contentDescription = null, modifier = Modifier.padding(top = 2.dp).size(20.dp), tint = Look.Muted)
    Text(text, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
}

@Composable
private fun PeopleChange(server: ServerAdminLists, sign: Sign, person: AdminUser, step: PeopleStep, assignable: List<String>, onBack: () -> Unit, onFresh: () -> Unit) {
    var reason by remember { mutableStateOf("") }
    val held = heldDecision(setOf(AdminPhone.ROLE_SET, AdminPhone.USER_ENABLE, AdminLists.BLOCK), person.user, "user")
    val block = step.kind == PeopleStep.Kind.BLOCK
    ChangePage(
        server, sign, "${step.button}: ${person.person}", held, onBack, onFresh,
        // The block's answer step by step, as on Phones (core AdminLists.blockResult): each step with its own mark, and
        // what failed may be tried again (the server answers "nothing to do" for the steps already done).
        result = { fields -> if (block) blocked(fields).let { !it.partly to it.headline(false) } else AdminPhone.peopleResult(step, fields) },
        parts = { fields -> if (block) blocked(fields).lines else emptyList() }, againWhenPartly = block, showId = true,
        keptWords = SignedDecision::noAnswer,
        refusal = { code, sentence -> (if (block) AdminLists.blockRefusal(code) else AdminPhone.refusal(code)) ?: sentence },
    ) { submit ->
        when (step.kind) {
            PeopleStep.Kind.BLOCK -> Notice(StatusKind.WARN, AdminLists.BLOCK_WARNING)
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

/**
 * Admin: Settings (A4, AD15). Every setting under its topic (the server's, else its page), found by words and filters; one
 * setting's own page, then the reason and the fingerprint, then what was saved. The owner's settings open read only.
 *
 * @param settingsVersion the number of the settings this phone works with; null: the server sent none.
 * @param page only this settings page (the approval rules, the face settings), under [title]; null: all of them.
 * @param more what stands under the settings of [page].
 */
@Composable
fun AdminSettingsScreen(
    server: ServerAdminLists, sign: Sign, onLeave: () -> Unit, settingsVersion: Int? = null, page: String? = null, title: String = "Settings",
    /** SD22: this setting first ("page", a line break, "key"). */ open: String? = null,
    more: @Composable ColumnScope.() -> Unit = {},
) {
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.settings() }
    var opened by remember { mutableStateOf(open?.let { it.substringBefore("\n") to it.substringAfter("\n") }) }
    var typed by remember { mutableStateOf("") }
    var filters by remember { mutableStateOf<Set<SettingFilter>>(emptySet()) }
    val again: () -> Unit = { version++ }
    val pages = read?.value?.filter { page == null || it.page == page }
    val items = pages?.flatMap { it.items }.orEmpty()
    val item = items.firstOrNull { it.page to it.key == opened }
    if (item != null && read?.problem == null) {
        SettingPage(server, sign, item, onBack = { opened = null }, onFresh = { opened = null; again() })
        return
    }
    AdminPage(onLeave, title) {
        AdminPhone.versionLine(settingsVersion, page)?.let { words -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(painterResource(R.drawable.ic_rollout_pulse), contentDescription = null, modifier = Modifier.size(20.dp), tint = Look.Accent)
            Text(words, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        } }
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the settings.")
            pages == null -> ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem ?: "", "Try again", onAct = again)
            else -> {
                if (read.problem != null) ActionMessage(StatusKind.NONE, read.problem, "Try again", onAct = again)
                // A short page needs no search.
                if (page == null || items.size > 10) {
                    SearchField(typed, "Search: lock, photo, check-in") { typed = it }
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        for (filter in AdminPhone.filters(items)) {
                            val icon = when (filter) {
                                SettingFilter.CHANGED -> R.drawable.ic_filter_lines
                                SettingFilter.OWNER -> R.drawable.ic_lock_owner
                                SettingFilter.SITE -> R.drawable.ic_site_pin
                            }
                            ChoiceChip("${filter.word} (${items.count(filter.takes)})", filter in filters, { filters = if (filter in filters) filters - filter else filters + filter }, icon = icon)
                        }
                    }
                }
                val found = AdminPhone.found(pages, typed, filters)
                if (items.isEmpty()) Notice(StatusKind.INFO, "No settings to show.")
                else if (found.isEmpty()) Notice(StatusKind.INFO, "No setting found. Try another word, or take a filter away.")
                for ((heading, settings) in found) {
                    // One page on its own already says its name above.
                    if (page == null || found.size > 1) SectionHeader(heading)
                    GroupCard(rows = settings.map { each -> { SettingRow(each, if (read.problem == null) ({ opened = each.page to each.key }) else null) } })
                }
            }
        }
        more()
    }
}

/** One setting in the list: its name, its meaning once the server sends it, what is special about it, and its value now. */
@Composable
private fun SettingRow(item: AdminSetting, onOpen: (() -> Unit)?) {
    val value = AdminPhone.valueWords(item)
    // A long value (a list of roles) or large text: under the name, so neither is squeezed.
    val below = value.length > 12 || LocalDensity.current.fontScale >= 1.3f
    val shown = @Composable { Text(value, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold, color = Look.Ink) }
    Row(
        Modifier.fillMaxWidth().heightIn(min = 68.dp).then(if (onOpen != null) Modifier.clickable(role = Role.Button, onClick = onOpen) else Modifier).padding(horizontal = 14.dp, vertical = 10.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(item.label, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            item.why?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
            if (below) shown()
            SettingTags(item)
        }
        if (!below) shown()
        if (onOpen != null) Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, modifier = Modifier.size(24.dp), tint = Look.Muted)
    }
}

/** "Owner only" with the padlock, "Changed" with the tick; "One site only" once the server says so. Nothing to say: nothing. */
@Composable
private fun SettingTags(item: AdminSetting) {
    val site = SettingFilter.SITE.takes(item)
    if (!item.ownerOnly && !item.changed && !site) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (item.ownerOnly) IconTag(R.drawable.ic_lock_owner, SettingFilter.OWNER.word)
        if (item.changed) IconTag(R.drawable.ic_tick, SettingFilter.CHANGED.word, ink = Look.Accent, ground = Look.Soft)
        if (site) IconTag(R.drawable.ic_site_pin, SettingFilter.SITE.word)
    }
}

/**
 * One setting (AD15b to AD15d): what it is and its value; for who may change it, the new value beside the one now and
 * "Next", which leads to the reason and the fingerprint. The result stays until the admin leaves it.
 */
@Composable
private fun SettingPage(server: ServerAdminLists, sign: Sign, item: AdminSetting, onBack: () -> Unit, onFresh: () -> Unit) {
    var value by remember { mutableStateOf(item.value) }
    var reason by remember { mutableStateOf("") }
    var confirming by remember { mutableStateOf(false) }
    // The server refused the value: said here, beside what was typed, until it is changed.
    var refused by remember { mutableStateOf<String?>(null) }
    // Review 7: held by page and key (two pages may share a key).
    val held = heldWhere(setOf(AdminPhone.SETTING_SET)) { it["page"] == item.page && it["key"] == item.key }
    // Here, not only on the page below: opened while held, that page goes with the hold, and this one still shows the old value.
    WhenHeldEnds(held && !AdminListIds.sending, onFresh)
    if (item.mayChange && (confirming || held)) {
        SettingConfirm(
            server, sign, item, value, reason, { reason = it }, held, onBack = { if (confirming) confirming = false else onBack() }, onFresh,
            onRefused = { code, words -> (code == "setting_invalid").also { if (it) { refused = words; confirming = false } } },
        )
        return
    }
    AdminPage(onBack, item.label, foot = if (item.mayChange) ({ NextBar(AdminPhone.valueProblem(item, value)) { refused = null; confirming = true } }) else null) {
        SettingTags(item)
        if (item.why != null || item.example != null) Panel {
            item.why?.let { Text(it, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold, color = Look.Ink) }
            item.example?.let { Text("Example: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Ink) }
        }
        if (!item.mayChange) {
            Text("Now: ${AdminPhone.valueWords(item)}", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            SettingLimits(item)
            Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), color = Look.Track, contentColor = Look.Muted, border = BorderStroke(Look.LineWidth, Look.Line)) {
                Column(Modifier.padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    LockedLine(AdminPhone.OWNER_ONLY)
                    Text(AdminPhone.OWNER_ONLY_READ, style = MaterialTheme.typography.bodyLarge)
                }
            }
            return@AdminPage
        }
        refused?.let { Notice(StatusKind.BAD, it) }
        SettingLimits(item)
        if (item.ownerOnly) Notice(StatusKind.WARN, "This is a security setting.")
        if (item.choices.isNotEmpty()) {
            for (choice in item.choices) Choice(choice, choice == value.trim(), { value = choice; refused = null })
            if (item.default.isNotEmpty()) Choice("Default (${item.default})", value.isBlank(), { value = ""; refused = null })
        } else {
            if (item.default.isNotEmpty()) Text("Leave it empty to use the default.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            Field(if (item.list) "New value (one per line)" else "New value", value, { value = it.take(2000); refused = null }, lines = item.list)
        }
        NowAndAfter(item, value)
    }
}

@Composable
private fun SettingLimits(item: AdminSetting) {
    item.range?.let { Text("Allowed: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    if (item.default.isNotEmpty()) Text("Default: ${item.default.replace("\n", ", ")}", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
}

@Composable
private fun NowAndAfter(item: AdminSetting, value: String) = NowAndAfter(AdminPhone.valueWords(item), AdminPhone.valueWords(item, value))

/** The value now and the one after it, side by side; one above the other for long values, long words and large text. */
@Composable
internal fun NowAndAfter(now: String, after: String) {
    val box = @Composable { modifier: Modifier, title: String, words: String, next: Boolean ->
        Surface(modifier, shape = RoundedCornerShape(Look.Control), color = if (next) Look.Soft else Look.Track, border = BorderStroke(Look.LineWidth, if (next) Look.Accent else Look.Line)) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(title, style = MaterialTheme.typography.bodyMedium, color = if (next) Look.Accent else Look.Muted)
                MaterialTheme.typography.titleMedium.let { Text(words, style = it, color = if (next) Look.Accent else Look.Ink, autoSize = WholeWords(it.fontSize.value.toInt(), 15, oneLine = false)) }
            }
        }
    }
    if (LocalDensity.current.fontScale >= 1.5f || maxOf(now.length, after.length) > 16 || "$now $after".split(' ').any { it.length > 9 }) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            box(Modifier.fillMaxWidth(), "Now", now, false)
            box(Modifier.fillMaxWidth(), "After", after, true)
        }
    } else {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            box(Modifier.weight(1f), "Now", now, false)
            Icon(painterResource(R.drawable.ic_forward), contentDescription = null, modifier = Modifier.size(20.dp), tint = Look.Muted)
            box(Modifier.weight(1f), "After", after, true)
        }
    }
}

/** The page's one step, fixed at its foot: "Next", or in its place why not yet (a readable line, never a pale button). */
@Composable
private fun NextBar(problem: String?, onNext: () -> Unit) {
    Column(Modifier.fillMaxWidth().background(Look.Surface)) {
        HorizontalDivider(thickness = Look.LineWidth, color = Look.Line)
        Box(Modifier.padding(horizontal = 16.dp, vertical = 12.dp).fillMaxWidth().heightIn(min = Look.Touch), contentAlignment = Alignment.CenterStart) {
            if (problem == null) MainButton("Next", onNext, forward = true)
            else Text(problem, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        }
    }
}

@Composable
private fun SettingConfirm(
    server: ServerAdminLists, sign: Sign, item: AdminSetting, value: String, reason: String, onReason: (String) -> Unit, held: Boolean,
    onBack: () -> Unit, onFresh: () -> Unit, onRefused: (String?, String) -> Boolean,
) {
    ChangePage(
        server, sign, item.label, held, onBack, onFresh, result = { AdminPhone.settingResult(item, value, it, ServerAttendance.nested(it["value"])) },
        refusal = { code, sentence -> AdminPhone.settingRefusal(code, sentence) ?: sentence }, doneLabel = "Back to settings", showId = true, onRefused = onRefused,
        keptWords = SignedDecision::noAnswer,
    ) { submit ->
        NowAndAfter(item, value)
        if (item.ownerOnly) Notice(StatusKind.WARN, "This is a security setting.")
        Reason(reason, onReason)
        MainButton("Change it with your fingerprint", {
            val args = AdminPhone.settingArgs(item, value, reason)
            submit(
                args?.let { AdminChange(AdminPhone.settingKey(item, value, reason), AdminPhone.SETTING_SET, "Change a setting", it, "Change ${AdminPhone.change(item, value)}. Reason: ${it["reason"]}") },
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
fun SiteSetupScreen(server: ServerAdminLists, sign: Sign, onLeave: () -> Unit, /** SD22: this site first (its name on the server). */ first: String? = null) {
    var version by remember { mutableIntStateOf(0) }
    val read = rememberListed(version) { server.siteSetup() }
    var open by remember { mutableStateOf<SiteOpen?>(first?.let { SiteOpen.Site(it) }) }
    val again: () -> Unit = { version++ }
    val setup = read?.value
    // Only the page of the site that waits (a new one: "Set up a new site"), or of the shifts.
    val held = heldWhere(setOf(if (open == SiteOpen.Shifts) AdminPhone.CREATE_SHIFTS else AdminPhone.SAVE_SITE)) { args -> (open as? SiteOpen.Site)?.let { SignedDecision.site(args) == it.name } ?: true }
    when (val now = open) {
        SiteOpen.Shifts -> {
            var reason by remember { mutableStateOf("") }
            ChangePage(server, sign, "The two standard shifts", held, { open = null }, { open = null; again() }, result = AdminPhone::siteResult, keptWords = SignedDecision::noAnswer) { submit ->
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
    AdminPage(onLeave, "Site setup", test = TestPage.SITE_SETUP) {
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
    ChangePage(server, sign, if (name == null) "New site" else form.siteName.ifBlank { "Site" }, held, onBack, onFresh, result = AdminPhone::siteResult, keptWords = SignedDecision::noAnswer) { submit ->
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
