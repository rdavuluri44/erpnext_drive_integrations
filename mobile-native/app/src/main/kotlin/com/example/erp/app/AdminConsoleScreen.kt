package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalOnBackPressedDispatcherOwner
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.movableContentOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.example.erp.core.AdminConsole
import com.example.erp.core.AdminGroup
import com.example.erp.core.AdminJob
import com.example.erp.core.AdminPhone
import com.example.erp.core.AdminQueue
import com.example.erp.core.Approvals
import com.example.erp.core.FacePhoneState
import com.example.erp.core.Exceptions
import com.example.erp.core.Part
import com.example.erp.core.QueueRow
import com.example.erp.core.QueueState
import com.example.erp.core.Queued
import com.example.erp.core.Recovery
import com.example.erp.core.SignupChecks
import com.example.erp.core.Why
import java.time.LocalDateTime
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/*
 * The admin's start page (the designer's AD-Home, 22 December 2026; rules in core AdminConsole): "Needs you" and every
 * admin job in eight groups, on the key phone. It only leads: each job is its own screen as before, and leaving one
 * comes back here. The approval rules, the face settings and "Handing over approvals" are pages of this screen.
 * Nothing is kept on the phone; no screenshot, but for this start page in a test build (TestPage).
 */

/** What waits in a queue, read from the server's own list. */
internal typealias QueueRead = () -> Part<Queued>

private fun <T> Part<List<T>>.queued(by: (List<T>) -> Queued): Part<Queued> = when (this) {
    is Part.Shown -> Part.Shown(by(value))
    is Part.Missing -> this
}

/**
 * The queues of "Needs you" this person has, each with the call its own screen already makes: the access requests to approve now, the
 * attendance problems not done yet that this person may answer (the server's `can_review`), the site zones waiting in
 * Inbox, the phones with the face part removed.
 */
internal fun adminQueues(state: FrameState): Map<AdminQueue, QueueRead> = buildMap {
    state.accessRequests?.let { server -> put(AdminQueue.ACCESS) { server.pending().queued { all -> AdminQueue.ACCESS.of(all, { it.requestedAt }, mine = SignupChecks::toApproveNow) } } }
    if (state.zones != null) state.inbox?.let { server ->
        put(AdminQueue.ZONES) {
            server.waitingPart().queued { all -> AdminQueue.ZONES.of(all, { it.since }, { it.site }) { it.doctype == Approvals.ZONE && Approvals.counted(it) } }
        }
    }
    state.exceptions?.let { server ->
        put(AdminQueue.EXCEPTIONS) {
            // As its own page asks: everything not done, those under review too.
            server.list(Exceptions.filters(null, null, null)).queued { all -> AdminQueue.EXCEPTIONS.of(all, { it.openedAt }, mine = Exceptions::mayReview) }
        }
    }
    state.adminLists?.let { server ->
        put(AdminQueue.REMOVED) {
            val read = server.phones()
            val list = read.value
            if (list == null) Part.Missing(read.why ?: Why.UNREADABLE)
            else Part.Shown(list).queued { all -> AdminQueue.REMOVED.of(all, { it.revokedAt }) { it.state == FacePhoneState.REVOKED } }
        }
    }
}

/** The screen behind More of a job; null: a page of the start page itself ([ownPage]), or not in the app yet. */
private val AdminJob.tool: Tool?
    get() = when (this) {
        AdminJob.PEOPLE -> Tool.PEOPLE
        AdminJob.ACCESS -> Tool.ACCESS
        AdminJob.TEAMS -> Tool.TEAMS
        AdminJob.SITES -> Tool.SITES
        AdminJob.ZONES -> Tool.ZONES
        AdminJob.EXCEPTIONS -> Tool.EXCEPTIONS
        AdminJob.PRESENCE -> Tool.PRESENCE
        AdminJob.FACE_PHONES -> Tool.PHONES
        AdminJob.SESSIONS -> Tool.SESSIONS
        AdminJob.RECEIVERS -> Tool.RECEIVERS
        AdminJob.FACES -> Tool.FACES
        AdminJob.FACE_CHECKS -> Tool.FACE_CHECKS
        AdminJob.SETTINGS -> Tool.ADMIN_SETTINGS
        AdminJob.COMPUTER_CHANGE -> Tool.COMPUTER_CHANGE
        AdminJob.ALERTS -> Tool.ALERTS
        AdminJob.TRACE -> Tool.TRACE
        AdminJob.APPROVAL_RULES, AdminJob.FACE_SETTINGS, AdminJob.DELEGATION -> null
        AdminJob.ROLE_ACCESS, AdminJob.OFFICE_COMPUTERS, AdminJob.NETWORK, AdminJob.ADMIN_ALERTS, AdminJob.PERSON_PHONE, AdminJob.SCREEN_HELP, AdminJob.HISTORY -> null
    }

private val AdminJob.ownPage: Boolean get() = ready && tool == null

private val AdminJob.icon: Int
    get() = when (this) {
        AdminJob.ROLE_ACCESS -> R.drawable.ic_layers_role
        AdminJob.SITES, AdminJob.ZONES -> R.drawable.ic_site_pin
        AdminJob.OFFICE_COMPUTERS -> R.drawable.ic_terminal_thin
        AdminJob.APPROVAL_RULES -> R.drawable.ic_fact_check
        AdminJob.DELEGATION -> R.drawable.ic_delegate_handover
        AdminJob.NETWORK -> R.drawable.ic_network_key
        AdminJob.FACE_SETTINGS -> R.drawable.ic_display
        AdminJob.ADMIN_ALERTS -> R.drawable.ic_shield
        AdminJob.TRACE -> R.drawable.ic_data_trace
        AdminJob.PERSON_PHONE -> R.drawable.ic_phone
        AdminJob.SCREEN_HELP -> R.drawable.ic_screen_share
        AdminJob.HISTORY -> R.drawable.ic_history_undo
        else -> tool?.icon ?: R.drawable.ic_fact_check
    }

private val AdminGroup.icon: Int
    get() = when (this) {
        AdminGroup.PEOPLE -> R.drawable.ic_groups
        AdminGroup.SITES -> R.drawable.ic_site_pin
        AdminGroup.APPROVALS -> R.drawable.ic_fact_check
        AdminGroup.PHONES -> R.drawable.ic_phone_lock
        AdminGroup.FACES -> R.drawable.ic_person
        AdminGroup.SETTINGS -> R.drawable.ic_display
        AdminGroup.SUPPORT -> R.drawable.ic_bell
        AdminGroup.HISTORY -> R.drawable.ic_history_undo
    }

/**
 * @param tools the screens this person has: a job whose screen is not among them is left out.
 * @param group the group open now, kept by the frame so that leaving one of its jobs comes back to it.
 * @param settingsVersion the number of the settings this phone works with; null: the server sent none.
 * @param refresh goes up when something new may wait (an alert, a return to the app), as for Inbox: the lists are read again.
 */
@Composable
internal fun AdminConsoleScreen(
    tools: List<Tool>, queues: Map<AdminQueue, QueueRead>, server: ServerAdminLists, sign: (String, (Boolean, String?) -> Unit) -> Unit,
    settingsVersion: Int?, group: AdminGroup?, onGroup: (AdminGroup?) -> Unit, onTool: (Tool, String?) -> Unit, onLeave: () -> Unit,
    refresh: Int = 0,
) {
    KeepOffScreenshots(TestPage.ADMIN_CONSOLE) // its own pages (approval rules, face settings) keep themselves off
    var page by rememberSaveable { mutableStateOf<AdminJob?>(null) }
    // "Handing over approvals" opened from the approval rules leads back to them.
    var fromRules by rememberSaveable { mutableStateOf(false) }
    var typed by rememberSaveable { mutableStateOf("") }
    var searching by rememberSaveable { mutableStateOf(false) }
    val mine = queues.filterKeys { it.job.tool in tools }
    var version by remember { mutableIntStateOf(0) }
    val reads = remember { mutableStateMapOf<AdminQueue, Part<Queued>>() }
    LaunchedEffect(version, mine.keys) {
        reads.clear()
        coroutineScope {
            for ((queue, read) in mine) launch { reads[queue] = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { read() } }
        }
    }
    val again: () -> Unit = { version++ }
    val initial = remember { refresh }
    LaunchedEffect(refresh) {
        if (refresh != initial) {
            delay(INBOX_BURST_MS)
            again()
        }
    }
    // b42: what a later try may read (no connection, a busy or failing server) is read again by itself; nobody has to tap.
    AutoRecover(reads.size == mine.size && reads.values.any { it is Part.Missing && Recovery.auto(it.why) }, again)

    fun jobs(of: AdminGroup) = of.jobs.filter { !it.ready || it.ownPage || it.tool in tools }
    // On a large screen a signed change may be on its way beside the list: nothing here leaves it until its answer. Only
    // with a page of this screen open: a change sent elsewhere (People, left by the app's bar) holds nothing here.
    fun held() = page != null && AdminListIds.sending
    fun openJob(job: AdminJob, about: String? = null) {
        if (held()) return
        val tool = job.tool
        fromRules = false
        if (tool != null) onTool(tool, about) else page = job
    }
    fun openGroup(of: AdminGroup) {
        if (held()) return
        // A group of one job leads straight to it.
        val only = jobs(of).singleOrNull()?.takeIf { it.ready }
        page = null
        if (only != null) openJob(only) else onGroup(of)
    }

    val wide = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.width.toDp() } >= 840.dp
    // One step back: the page, then (on a phone) the group, then the screen itself.
    val back: () -> Unit = {
        // Read when Back is pressed, not when the screen was drawn.
        if (!held()) when {
            page != null -> { page = AdminJob.APPROVAL_RULES.takeIf { fromRules }; fromRules = false }
            group != null && !wide -> onGroup(null)
            else -> onLeave()
        }
    }
    BackHandler(onBack = back)
    val backs = LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher
    val field = remember { FocusRequester() }
    var inField by remember { mutableStateOf(false) }
    val home = @Composable {
        ConsoleColumn(wide) {
            TopBar(onBack = { if (!held()) onLeave() })
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(AdminConsole.TITLE, Modifier.weight(1f), style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                if (!wide) IconButton({ searching = !searching; typed = "" }, Modifier.size(48.dp)) {
                    Icon(painterResource(R.drawable.ic_search_glass), contentDescription = if (searching) "Close the search" else "Search", tint = Look.Ink)
                }
            }
            if (wide || searching) SearchField(typed, "Search the admin jobs", Modifier.focusRequester(field).onFocusChanged { inField = it.hasFocus }) { typed = it }
            if (typed.isNotBlank()) {
                val found = AdminConsole.search(typed).filter { !it.ready || it.ownPage || it.tool in tools }
                if (found.isEmpty()) Notice(StatusKind.INFO, AdminConsole.NO_JOB) else GroupCard(rows = found.map { job -> { JobRow(job) { openJob(job) } } })
            } else {
                NeedsYou(AdminConsole.needsYou(mine.keys, reads, LocalDateTime.now()), again) { openJob(it.queue.job, it.site) }
                SectionHeader(AdminConsole.ALL_JOBS)
                GroupCard(rows = AdminGroup.entries.filter { jobs(it).isNotEmpty() }.map { each ->
                    {
                        if (jobs(each).none { it.ready }) GroupRow(each.icon, each.title, each.text, pill = StatusKind.WAIT to AdminConsole.NOT_YET, onClick = null)
                        else GroupRow(each.icon, each.title, each.text, count = AdminConsole.waitingIn(each, mine.keys, reads), selected = wide && each == group) { openGroup(each) }
                    }
                })
            }
        }
    }
    // One page for both widths: turning the phone keeps what was typed, a change on its way and its answer.
    val signNow by rememberUpdatedState(sign)
    val backNow by rememberUpdatedState(back)
    val toolsNow by rememberUpdatedState(tools)
    val versionNow by rememberUpdatedState(settingsVersion)
    val openJobNow by rememberUpdatedState({ job: AdminJob -> openJob(job) })
    val own: (@Composable () -> Unit)? = remember(page, server) {
        val signed: (String, (Boolean, String?) -> Unit) -> Unit = { what, done -> signNow(what, done) }
        when (page) {
            AdminJob.APPROVAL_RULES -> movableContentOf {
                ApprovalRules(server, signed, versionNow, toolsNow, { backNow() }) { job ->
                    openJobNow(job)
                    fromRules = page == AdminJob.DELEGATION
                }
            }
            AdminJob.FACE_SETTINGS -> movableContentOf { AdminSettingsScreen(server, signed, { backNow() }, versionNow, page = AdminPhone.FACE, title = AdminJob.FACE_SETTINGS.title) }
            AdminJob.DELEGATION -> movableContentOf { DelegationPage { backNow() } }
            else -> null
        }
    }
    // What is open now: a page of its own, or a group's jobs; null: nothing yet.
    val opened: (@Composable () -> Unit)? = own ?: if (group == null) null else ({
        ConsoleColumn(wide) {
            if (!wide) TopBar(onBack = back)
            Text(group.title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            GroupCard(rows = jobs(group).map { job -> { JobRow(job) { openJob(job) } } })
        }
    })
    if (wide) {
        // The keyboard of a tablet or a folded-out phone: "/" to the search, Up, Down and Enter as the phone moves the
        // focus, Esc as the phone's own Back (so the page open at the right answers first).
        val root = remember { FocusRequester() }
        LaunchedEffect(Unit) { root.requestFocus() }
        Row(
            Modifier.fillMaxSize().onPreviewKeyEvent { event ->
                when {
                    event.type != KeyEventType.KeyDown -> false
                    event.key == Key.Slash && !inField && page == null -> { field.requestFocus(); true }
                    event.key == Key.Escape -> { if (typed.isNotEmpty()) typed = "" else backs?.onBackPressed(); true }
                    else -> false
                }
            }.focusRequester(root).focusable(),
        ) {
            Box(Modifier.weight(0.4f).fillMaxHeight()) { home() }
            VerticalDivider(color = Look.Line, thickness = Look.LineWidth)
            Box(Modifier.weight(0.6f).fillMaxHeight(), contentAlignment = if (opened == null) Alignment.Center else Alignment.TopStart) {
                if (opened != null) opened()
                else Panel(Modifier.widthIn(max = 420.dp).padding(20.dp)) {
                    IconTile(R.drawable.ic_shield)
                    Text(AdminConsole.PICK, style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                }
            }
        }
    } else if (opened != null) opened() else home()
}

/** One scrolling column of the start page, as wide as a page of the app. */
@Composable
private fun ConsoleColumn(wide: Boolean, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(if (wide) 20.dp else Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

/** A search line with its glass: the start page's and the settings'. */
@Composable
internal fun SearchField(value: String, label: String, modifier: Modifier = Modifier, onChange: (String) -> Unit) {
    OutlinedTextField(
        value, { onChange(it.take(100)) }, modifier.fillMaxWidth(), label = { Text(label) }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge,
        leadingIcon = { Icon(painterResource(R.drawable.ic_search_glass), contentDescription = null, tint = Look.Muted) }, shape = RoundedCornerShape(14.dp),
    )
}

/** What waits, the oldest first; then what could not be read; then the empty ones, each said (a count of nothing is information too). */
@Composable
private fun NeedsYou(rows: List<QueueRow>, again: () -> Unit, onOpen: (QueueRow) -> Unit) {
    if (rows.isEmpty()) return
    SectionHeader(AdminConsole.NEEDS_YOU)
    if (AdminConsole.nothing(rows)) Notice(StatusKind.OK, AdminConsole.NOTHING)
    GroupCard(rows = rows.map { row ->
        {
            val pill = when (row.state) {
                QueueState.WAITING -> StatusKind.WARN to row.words
                QueueState.UNREADABLE -> StatusKind.BAD to row.words
                QueueState.READING -> StatusKind.WAIT to row.words
                QueueState.NONE -> null
            }
            GroupRow(row.queue.job.icon, row.queue.title, if (pill == null) row.words else "", pill = pill, report = true) { onOpen(row) }
        }
    })
    ReadAgain(AdminConsole.NOT_COUNTED, again)
}

/** One job; one the app does not have yet says so and leads nowhere. */
@Composable
private fun JobRow(job: AdminJob, onOpen: () -> Unit) {
    val pill = when {
        !job.ready -> StatusKind.WAIT to AdminConsole.NOT_YET
        job == AdminJob.DELEGATION -> StatusKind.WAIT to AdminConsole.COMING
        else -> null
    }
    GroupRow(job.icon, job.title, job.text, pill = pill, onClick = onOpen.takeIf { job.ready })
}

/** AD19: who approves what (the settings page "approvals"), the two rules fixed in the company system, and what belongs to them. */
@Composable
private fun ApprovalRules(
    server: ServerAdminLists, sign: (String, (Boolean, String?) -> Unit) -> Unit, settingsVersion: Int?, tools: List<Tool>,
    onBack: () -> Unit, onJob: (AdminJob) -> Unit,
) = AdminSettingsScreen(server, sign, onBack, settingsVersion, page = AdminPhone.APPROVALS, title = AdminJob.APPROVAL_RULES.title) {
    SectionHeader("Always the same")
    GroupCard(rows = AdminConsole.FIXED_RULES.map { (what, who) -> { GroupRow(R.drawable.ic_lock_owner, what, who, onClick = null) } })
    SectionHeader("Also about approvals")
    GroupCard(rows = AdminGroup.APPROVALS.jobs.filter { it.tool in tools || it == AdminJob.DELEGATION }.map { job -> { JobRow(job) { onJob(job) } } })
}

/** AD25: not ready yet, and said so; nothing to tap. */
@Composable
private fun DelegationPage(onBack: () -> Unit) = AdminPage(onBack, AdminJob.DELEGATION.title) {
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), color = Look.Track, contentColor = Look.Muted, border = BorderStroke(Look.LineWidth, Look.Line)) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Icon(painterResource(R.drawable.ic_delegate_handover), contentDescription = null, modifier = Modifier.size(28.dp), tint = Look.Muted)
            Pill(StatusKind.WAIT, AdminConsole.COMING)
            Text(AdminConsole.DELEGATION, style = MaterialTheme.typography.bodyLarge)
            for (line in AdminConsole.DELEGATION_LATER) Text("- $line", style = MaterialTheme.typography.bodyLarge)
        }
    }
}
