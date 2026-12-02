package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Badge
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteScaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import java.time.LocalDateTime
import kotlinx.coroutines.delay
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Lead
import com.example.erp.core.Palette
import com.example.erp.core.Trace

/**
 * The five places of the app, as the owner decided on 29 November 2026 (docs/p-list/mobile.md, P50): Cockpit (my
 * numbers, the site's day, the dashboards), Tasks, Inbox (approvals and notices), Chat and More (work, mail, HR and
 * the rest). The app opens on Cockpit. A place whose real screen does not exist yet is shown in test builds only,
 * so the real app never offers a place that leads nowhere.
 */
enum class Place(val label: String, val title: String, val icon: Int, val testOnly: Boolean = false, val module: String? = null) {
    /** Cockpit against a stand-in with made-up days, until sign-in exists. Test builds only. */
    COCKPIT("Cockpit", "Cockpit", R.drawable.ic_cockpit, testOnly = true, module = "cockpit"),

    /** The tasks against a stand-in (the owner's draft #169), until sign-in and the tasks server exist. Test builds only. */
    TASKS("Tasks", "Tasks", R.drawable.ic_tasks, testOnly = true, module = "tasks"),

    /** Inbox against a stand-in with made-up items, until sign-in exists. Test builds only. */
    INBOX("Inbox", "Inbox", R.drawable.ic_inbox, testOnly = true, module = "inbox"),

    /** The chat screens against a stand-in, until the chat server and sign-in exist. Test builds only. */
    CHAT("Chat", "Chat", R.drawable.ic_chat, testOnly = true, module = "chat"),

    /** Always there, whatever modules are on (A12). */
    MORE("More", "More", R.drawable.ic_more),
}

/** The three groups of More (owner, 29 Nov: "More in three groups"). */
enum class Group(val title: String) { WORK("Work"), APP("This phone and the app"), TEST("Test builds only") }

/** What "More" leads to. Each opens a finished screen and leads back. */
enum class Tool(val title: String, val text: String, val icon: Int, val group: Group, val testOnly: Boolean = false, val module: String? = null, val needsServer: Boolean = false) {
    /** The person's own check-in and check-out: the server's when someone is signed in, else the stand-in (test builds). */
    ATTENDANCE("My attendance", "Check in and out at your site, with the place and, where the site asks, a selfie.", R.drawable.ic_person, Group.WORK, module = "hr", needsServer = true),

    /** Marking the team that has no phones, and sending it for approval: the server's, or the stand-in (test builds). */
    TEAM("My team", "Mark your team's attendance and send it for approval.", R.drawable.ic_person, Group.WORK, module = "hr", needsServer = true),

    /** The mail screens against a stand-in, until the mail sign-in exists. Test builds only. */
    MAIL("Mail", "Your mail. Stand-in. Test builds.", R.drawable.ic_mail, Group.WORK, testOnly = true, module = "mail"),

    /** Leave, attendance, payslips and holidays against a stand-in, until sign-in exists. Test builds only. */
    HR("HR", "Leave, your attendance, payslips, holidays. Stand-in. Test builds.", R.drawable.ic_person, Group.WORK, testOnly = true, module = "hr"),
    ALERTS("Alerts", "Whether alerts reach this phone, and a test.", R.drawable.ic_bell, Group.APP),
    DISPLAY("Display", "The look in use and Outdoor mode.", R.drawable.ic_display, Group.APP),
    PHONE("This phone", "Fingerprint sensor, secure chip, app version.", R.drawable.ic_phone, Group.APP),
    TRACE("Data trace", "Where the data of each action went.", R.drawable.ic_trace, Group.APP),

    /** Against a stand-in until the server keeps delegations and checks them. Test builds only. */
    DELEGATION("Delegation", "Your approvals to your deputy or a peer while you are on leave. Stand-in. Test builds.", R.drawable.ic_forward, Group.TEST, testOnly = true),

    /** The Welcome screens against a stand-in: the access request has no server part yet, and the sign-in's screens are shown in every state. Test builds only. */
    WELCOME("Welcome preview", "The first-start screens against a stand-in. Test builds.", R.drawable.ic_key, Group.TEST, testOnly = true),

    /** Every setting, where it came from, and a way to change it for the stand-ins. Test builds only. */
    SETTINGS("Settings preview", "Every setting, its value and where it came from. Change them for the stand-ins. Test builds.", R.drawable.ic_display, Group.TEST, testOnly = true),
}

/**
 * The settings in use outside the screens (the fingerprint lock, the reminder alarm), which run without the frame.
 * Set by the activity from what the frame uses.
 * ponytail: in memory, so a fresh process (an alarm while the app is closed) has the defaults; store the server's
 * copy with the bootstrap once it exists.
 */
object SettingsInUse {
    @Volatile
    var now: AppSettings = AppSettings.DEFAULTS
    private var started = false

    /** Once per process: the server's settings. A recreated screen keeps what a test build changed. */
    @Synchronized
    fun start(settings: AppSettings) {
        if (!started) now = settings
        started = true
    }
}

/** What the frame shows, handed in from outside, so the whole frame can be drawn in a test without a phone's sensors. */
class FrameState(
    val palette: Palette,
    val testBuild: Boolean,
    val traces: List<Trace>,
    val phone: PhoneCheck,
    val model: String,
    val version: String,
    val hasLightSensor: Boolean,
    val automaticOutdoor: Boolean,
    val forcedOutdoor: Boolean,
    val lux: Float?,
    /** Test builds: what the test note in the safe says, or null when the safe is empty. */
    val safeNote: String? = null,
    val alerts: AlertsView = AlertsView(),
    /** The server's settings (`bootstrap.settings`); the defaults until it sends them. */
    val settings: AppSettings = AppSettings.DEFAULTS,
    /** What the server sent wrongly (each replaced by its default); shown in test builds. */
    val settingProblems: List<String> = emptyList(),
    /** Who is signed in and to which server (its name only), for This phone; null when nobody is (a test build's stand-in). */
    val signedIn: String? = null,
    /** Attendance against the server, while someone is signed in; null otherwise (a test build then shows the stand-in). */
    val attendance: ServerAttendance? = null,
    /** The server is one this app was not built against (its `contract` is unknown to the app). */
    val newerServer: Boolean = false,
)

/** How long the line of an alert stays at the top of the open app. */
private const val LINE_MS = 15_000L

/**
 * The frame around every screen: a bottom bar on a phone, a side rail on a tablet or a phone turned sideways,
 * chosen by the window's width.
 *
 * @param sign asks for the fingerprint to sign one decision. Required: no screen may decide anything without it.
 * @param goTo the place an alert asked for; [onWent] is called once it was looked at. [goTool] the screen behind More
 *   it asked for (mail lives under More).
 * @param goItem the one thing (an approval, a chat, a mail) an alert asked for, with [goTo].
 * @param line an alert that arrived while the app is open: its fixed words, shown at the top; [onLine] is told
 *   whether the person opened it or it only went away.
 */
@Composable
fun AppFrame(
    state: FrameState,
    sign: (what: String, done: (Boolean, String?) -> Unit) -> Unit,
    alertActions: AlertActions,
    onAddSample: () -> Unit,
    onAutomaticOutdoor: (Boolean) -> Unit,
    onForcedOutdoor: (Boolean) -> Unit,
    onSafeNote: (() -> Unit)? = null,
    onTryConnection: (() -> Unit)? = null,
    goTo: Place? = null,
    goTool: Tool? = null,
    onWent: () -> Unit = {},
    goItem: InboxJump? = null,
    line: String? = null,
    onLine: (open: Boolean) -> Unit = {},
    onSettings: (AppSettings) -> Unit = {},
    onSignOut: (() -> Unit)? = null,
) {
    // The server's settings; in a test build the Settings preview may change them on this phone.
    var settings by remember(state.settings) { mutableStateOf(state.settings) }
    val changeSettings: (AppSettings) -> Unit = { settings = it; onSettings(it) }
    // A module the server switched off is not shown (B43); More and its own screens always stay.
    val places = Place.entries.filter { (!it.testOnly || state.testBuild) && (it.module == null || it.module in settings.modules) }
    val tools = Tool.entries.filter {
        (!it.testOnly || state.testBuild) && (it.module == null || it.module in settings.modules) && (!it.needsServer || state.testBuild || state.attendance != null)
    }
    var chosen by rememberSaveable { mutableStateOf(places.first()) }
    var chosenTool by rememberSaveable { mutableStateOf<Tool?>(null) }
    val place = chosen.takeIf { it in places } ?: places.first()
    val tool = chosenTool?.takeIf { it in tools }
    fun go(to: Place) { chosen = to }
    fun open(to: Tool?) { chosenTool = to }
    // Where a Cockpit card may lead: only to a place that is shown (B43).
    val leads = setOfNotNull(Lead.INBOX.takeIf { Place.INBOX in places }, Lead.CHAT.takeIf { Place.CHAT in places }, Lead.MAIL.takeIf { Tool.MAIL in tools })
    // The unread mail is said on More only while Mail is shown.
    val mailCount = { counts: Map<Place, Int> -> if (Tool.MAIL in tools) counts[Place.MORE] ?: 0 else 0 }
    // A tap on an alert asks for a place. Only a place this build shows is opened; the wish is then forgotten.
    var jump by remember { mutableStateOf<InboxJump?>(null) }
    val delegationStandIn = remember { DelegationStandIn() }
    // The numbers on the bar. Made up with the stand-ins, so only in test builds: a real build shows none until the
    // servers' own counts exist (never a count of alerts; cleanup list). Review, 30 Nov: More showed a made-up "2".
    val counts = remember {
        val now = LocalDateTime.now()
        if (!state.testBuild) mutableStateMapOf()
        else mutableStateMapOf(Place.TASKS to standInTasksWaiting(now, settings.tasksCount), Place.INBOX to standInWaiting(now), Place.CHAT to standInUnreadChats(now), Place.MORE to standInUnreadMails(now))
    }
    // Test builds: what the Tasks number counts is a setting (B51); the stand-in's number follows a change at once.
    LaunchedEffect(settings.tasksCount) { if (state.testBuild) counts[Place.TASKS] = standInTasksWaiting(LocalDateTime.now(), settings.tasksCount) }
    // Looking at a place is what its alert asked for: the alert goes. Approvals stay until they are decided.
    LaunchedEffect(place, tool) {
        when {
            place == Place.CHAT -> { alertActions.seen("chat"); alertActions.seen("notice") }
            place == Place.MORE && tool == Tool.MAIL -> alertActions.seen("mail")
            else -> Unit
        }
    }
    LaunchedEffect(line) {
        if (line != null) {
            delay(LINE_MS)
            onLine(false)
        }
    }
    LaunchedEffect(goTo, goTool, goItem) {
        if (goTo != null) {
            if (goTo in places && (goTool == null || goTool in tools)) {
                go(goTo)
                open(goTool)
                jump = goItem
            }
            onWent()
        }
    }
    NavigationSuiteScaffold(
        navigationSuiteItems = {
            for (item in places) {
                item(
                    selected = place == item,
                    // A tap on More always shows More's own list, also when one of its screens is open.
                    onClick = { go(item); open(null) },
                    icon = { Icon(painterResource(item.icon), contentDescription = null) },
                    label = { Text(item.label) },
                    // The number is spoken with its place ("Inbox: 7"), not as a bare figure.
                    badge = { (if (item == Place.MORE) mailCount(counts) else counts[item])?.takeIf { it > 0 }?.let { n -> Badge(Modifier.semantics { contentDescription = "${item.label}: $n" }) { Text(if (n > 99) "99+" else "$n") } } },
                )
            }
        },
    ) {
        Column(Modifier.statusBarsPadding()) {
            // Something that waits for the person arrived while they are in the app: one line, no page over their work.
            if (line != null) LineBar(line, "Open", { onLine(true) }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
            when (place) {
                Place.COCKPIT -> TodayPreviewScreen(open = leads, onOpen = {
                    when (it) {
                        Lead.INBOX -> go(Place.INBOX)
                        Lead.CHAT -> go(Place.CHAT)
                        Lead.MAIL -> { go(Place.MORE); open(Tool.MAIL) }
                    }
                })
                Place.TASKS -> TasksPreviewScreen(sign, onCount = { counts[Place.TASKS] = it }, settings = settings)
                Place.INBOX -> InboxPreviewScreen(sign, jump = jump, onJumped = { jump = null }, standIn = delegationStandIn, remind = alertActions.remind, onCount = { counts[Place.INBOX] = it }, remindHours = settings.remindHours)
                Place.CHAT -> ChatPreviewScreen(open = jump?.id, onOpened = { jump = null }, onCount = { counts[Place.CHAT] = it }, sign = sign, settings = settings)
                Place.MORE -> MoreScreen(
                    state, tools, tool, ::open, alertActions, onAddSample, onAutomaticOutdoor, onForcedOutdoor, onSafeNote, onTryConnection, sign,
                    delegationStandIn, unreadMail = mailCount(counts),
                    mail = { leave -> MailPreviewScreen(open = jump?.id, onOpened = { jump = null }, onCount = { counts[Place.MORE] = it }, onLeave = leave, settings = settings) },
                    settings = settings, onSettings = changeSettings, onSignOut = onSignOut,
                )
            }
        }
    }
}

@Composable
private fun MoreScreen(
    state: FrameState,
    shown: List<Tool>,
    tool: Tool?,
    onTool: (Tool?) -> Unit,
    alertActions: AlertActions,
    onAddSample: () -> Unit,
    onAutomaticOutdoor: (Boolean) -> Unit,
    onForcedOutdoor: (Boolean) -> Unit,
    onSafeNote: (() -> Unit)?,
    onTryConnection: (() -> Unit)?,
    sign: (what: String, done: (Boolean, String?) -> Unit) -> Unit,
    delegationStandIn: DelegationStandIn,
    unreadMail: Int,
    mail: @Composable (leave: () -> Unit) -> Unit,
    settings: AppSettings,
    onSettings: (AppSettings) -> Unit,
    onSignOut: (() -> Unit)?,
) {
    if (tool == null) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("More", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                for (group in Group.entries) {
                    val items = shown.filter { it.group == group }
                    if (items.isEmpty()) continue
                    Eyebrow(group.title)
                    for (item in items) {
                        // More shows the unread mail (owner, 29 Nov), as words, never as a bare number.
                        val text = if (item == Tool.MAIL && unreadMail > 0) "$unreadMail unread. ${item.text}" else item.text
                        RowCard(item.icon, item.title, text, onClick = { onTool(item) })
                    }
                }
            }
        }
        return
    }
    BackHandler { onTool(null) }
    // Mail and HR bring their own way back on each of their views; the others get the one bar.
    if (tool == Tool.MAIL) {
        mail { onTool(null) }
        return
    }
    if (tool == Tool.HR) {
        HrPreviewScreen(sign, onLeave = { onTool(null) }, settings = settings)
        return
    }
    if (tool == Tool.ATTENDANCE) {
        val server = state.attendance
        if (server != null) ServerAttendanceScreen(server, sign, onLeave = { onTool(null) }, settings = settings)
        else AttendancePreviewScreen(sign, onLeave = { onTool(null) }, settings = settings)
        return
    }
    if (tool == Tool.TEAM) {
        val server = state.attendance
        if (server != null) ServerTeamScreen(server, sign, onLeave = { onTool(null) }) else TeamPreviewScreen(sign, onLeave = { onTool(null) })
        return
    }
    Column(Modifier.fillMaxSize()) {
        TopBar(Modifier.padding(horizontal = 8.dp), onBack = { onTool(null) })
        Box(Modifier.weight(1f)) {
            when (tool) {
                Tool.MAIL -> Unit // drawn above
                Tool.HR, Tool.ATTENDANCE, Tool.TEAM -> Unit // drawn above
                Tool.TRACE -> TraceScreen(state.traces, showValues = state.testBuild, onAddSample = if (state.testBuild) onAddSample else null, onTryConnection = if (state.testBuild) onTryConnection else null)
                Tool.PHONE -> PhoneScreen(state.phone, state.model, state.version, state.safeNote, if (state.testBuild) onSafeNote else null, state.signedIn, state.newerServer, onSignOut)
                Tool.WELCOME -> WelcomePreviewScreen()
                Tool.DELEGATION -> DelegationPreviewScreen(delegationStandIn, sign)
                Tool.ALERTS -> AlertsScreen(state.alerts, state.testBuild, alertActions, settings.remindHours)
                Tool.SETTINGS -> SettingsPreviewScreen(settings, state.settingProblems, onSettings)
                Tool.DISPLAY -> DisplayScreen(
                    state.palette,
                    hasLightSensor = state.hasLightSensor,
                    automatic = state.automaticOutdoor,
                    forced = state.forcedOutdoor,
                    lux = if (state.testBuild) state.lux else null,
                    onAutomatic = onAutomaticOutdoor,
                    onForced = onForcedOutdoor,
                )
            }
        }
    }
}
