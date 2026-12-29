package com.example.erp.app

import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.material3.contentColorFor
import androidx.compose.material3.BadgeDefaults
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.border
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
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.NavigationRailItemDefaults
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteDefaults
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.sp
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.adaptive.currentWindowAdaptiveInfo
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteScaffold
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteScaffoldDefaults
import androidx.compose.material3.adaptive.navigationsuite.NavigationSuiteType
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.coroutines.delay
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.example.erp.app.hybrid.ComputerScreen
import com.example.erp.app.hybrid.HybridRoute
import com.example.erp.app.hybrid.QrScanner
import com.example.erp.core.AccessWatch
import com.example.erp.core.AppSettings
import com.example.erp.core.Approvals
import com.example.erp.core.BatteryStep
import com.example.erp.core.FaceWork
import com.example.erp.core.Part
import com.example.erp.core.Lead
import com.example.erp.core.Palette
import com.example.erp.core.Screen
import com.example.erp.core.TaskBook
import com.example.erp.core.Tasks
import com.example.erp.core.Today
import com.example.erp.core.Trace
import com.example.erp.core.WaitingItem

/**
 * The five places of the app, as the owner decided on 29 November 2026 (docs/p-list/mobile.md, P50): Cockpit (my
 * numbers, the site's day, the dashboards), Tasks, Inbox (approvals and notices), Chat and More (work, mail, HR and
 * the rest). The app opens on Cockpit. A place whose real screen does not exist yet is shown in test builds only,
 * so the real app never offers a place that leads nowhere.
 */
enum class Place(val label: String, val title: String, val icon: Int, val testOnly: Boolean = false, val module: String? = null, val screen: Screen? = null) {
    /**
     * Cockpit: signed in, the server's attendance cards (`ServerCockpitScreen`) and the person's figures (`cockpit_cards`,
     * P150) on one page, every card real and leading to its place or its list in the app (R20); a real build shows it only
     * then. A test build without sign-in shows the stand-in.
     */
    COCKPIT("Cockpit", "Cockpit", R.drawable.ic_cockpit, module = "cockpit", screen = Screen.COCKPIT),

    /** Tasks: the server's (`team_tasks`, Release 1, MD 2 Dec) while someone is signed in; a test build without a server shows the stand-in. */
    TASKS("Tasks", "Tasks", R.drawable.ic_tasks, module = "tasks", screen = Screen.TASKS),

    /**
     * Inbox: what waits for the person's decision, from the server while someone is signed in (Release 1, MD 1 Dec);
     * a test build without a server shows the stand-in.
     */
    INBOX("Inbox", "Inbox", R.drawable.ic_inbox, module = "inbox", screen = Screen.INBOX),

    /**
     * Chat: the library's own while someone is signed in ([FrameState.chat]); a test build without a server shows the
     * stand-in. Test builds and the phone test's release only (P387), there never the stand-in ([shownIn]).
     */
    CHAT("Chat", "Chat", R.drawable.ic_chat, testOnly = true, module = "chat", screen = Screen.CHAT),

    /** Always there, whatever modules are on (A12). */
    MORE("More", "More", R.drawable.ic_more, screen = Screen.MORE),
}

/**
 * Whether this build has the place at all (modules and roles aside). The real Chat also shows without the test builds'
 * stand-ins, in the phone test's release (P387): the activity hands it in only there ([FrameState.chat]).
 */
fun Place.shownIn(state: FrameState) = !testOnly || state.testBuild || (this == Place.CHAT && state.chat != null)

/** The same for what More leads to: the real Mail ([FrameState.mail]), never its stand-in. */
fun Tool.shownIn(state: FrameState) = !testOnly || state.testBuild || (this == Tool.MAIL && state.mail != null)

/**
 * Where a tapped alert leads ([Lead] of its slot): the place and, for a screen behind More, that screen. Mail lives
 * under More (owner, 29 Nov). The frame then opens it, or says why it cannot ([NOT_IN_THIS_VERSION], [NOT_FOR_YOU]).
 */
fun alertPlace(lead: Lead): Pair<Place, Tool?> = when (lead) {
    Lead.INBOX -> Place.INBOX to null
    Lead.CHAT -> Place.CHAT to null
    Lead.TASKS -> Place.TASKS to null
    Lead.MAIL -> Place.MORE to Tool.MAIL
    Lead.MY_ATTENDANCE -> Place.MORE to Tool.ATTENDANCE
    Lead.MY_TEAM, Lead.TEAM_RECORDS -> Place.MORE to Tool.TEAM
    Lead.FACES -> Place.MORE to Tool.FACES
    Lead.PRESENCE -> Place.MORE to Tool.PRESENCE
    Lead.NUMBER -> Place.MORE to Tool.NUMBER
    Lead.EXCEPTIONS -> Place.MORE to Tool.EXCEPTIONS
    Lead.ZONES -> Place.MORE to Tool.ZONES
    Lead.FACE_CHECKS -> Place.MORE to Tool.FACE_CHECKS
    Lead.READ_RECORD -> Place.MORE to Tool.READ_RECORD
}

/**
 * What a tapped alert says when its place is not in this build yet (Chat in a real build, R23): the tap is never dropped
 * without a word, and never pointed to the web (MD, 13 Dec 2026).
 */
const val NOT_IN_THIS_VERSION = "This is not in this version of the app yet. It comes with an app update."

/** What it says when the place is in this build but not for this person (their roles, or a module switched off). */
const val NOT_FOR_YOU = "This is not available for you."

/** Over a stand-in screen while someone is signed in to a real server (walk R3): its numbers are not the server's. */
const val MADE_UP = "Made-up data (test build). Nothing on this screen comes from the company system."

/** A stand-in screen, with [MADE_UP] over it when [on] (someone is signed in, so real screens are beside it). */
@Composable
private fun MadeUp(on: Boolean, content: @Composable () -> Unit) {
    if (!on) return content()
    Column(Modifier.fillMaxSize()) {
        Notice(StatusKind.WARN, MADE_UP, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
        Box(Modifier.weight(1f)) { content() }
    }
}

/**
 * A reading the frame made and keeps for the bar's number, and hands to Cockpit so both say the same: [done] false
 * until its first answer; [value] null: it could not be read (never shown as none).
 */
class Reading<T>(val done: Boolean = false, val value: T? = null)

/**
 * Several readings of one thing (the server's Inbox list: the frame's and the Inbox screen's), each answering when it
 * answers: an answer is used only when no reading that began later has answered already, so an older list never
 * overwrites a newer one; a reading that never answers (its screen went) blocks nothing (review of 460c9ba). Main
 * thread only.
 */
class ReadOrder<T>(
    /** b120: a reading answered without a connection (a kept copy): the bar keeps its last number, drawn "as last read". */
    private val offline: () -> Unit = {},
    private val use: (T?) -> Unit,
) {
    private var started = 0
    private var used = 0

    /** A reading begins: its ticket. */
    fun start(): Int = ++started

    /** A reading's answer; null: not all of it could be read (no number). [noConnection]: [offline] in place of [use]. */
    fun answer(ticket: Int, n: T?, noConnection: Boolean = false) {
        if (ticket <= used) return
        used = ticket
        if (noConnection) offline() else use(n)
    }
}

/**
 * Walk R12 (F2): while the keyboard is open on a phone, the bottom bar goes, so the screen above the keyboard keeps its
 * room (the bar sits under the keyboard and only took room from the messages). A side rail stays. [MapRoom] uses it too.
 */
internal fun barWhileTyping(typing: Boolean, usual: NavigationSuiteType): NavigationSuiteType =
    if (typing && usual in setOf(NavigationSuiteType.NavigationBar, NavigationSuiteType.ShortNavigationBarCompact, NavigationSuiteType.ShortNavigationBarMedium)) NavigationSuiteType.None else usual

/**
 * P298: while the fence is drawn on the map the bottom bar goes too, so the map gets its room (MD, 24 Dec 2026). The page
 * says so with [RoomForTheMap]; however it is left (Back, saved, the walk instead, an alert, signed out), its part
 * leaves the screen with it and the bar is back.
 */
internal object MapRoom {
    var pages by mutableIntStateOf(0)
}

@Composable
internal fun RoomForTheMap() = DisposableEffect(Unit) {
    MapRoom.pages++
    onDispose { MapRoom.pages-- }
}

/** The groups of More (owner, 29 Nov: "More in three groups"; the admin's group AD0, shown only with a row in it). */
enum class Group(val title: String) { WORK("Work"), APP("This phone and the app"), ADMIN("Admin"), TEST("Test builds only") }

/** What "More" leads to. Each opens a finished screen and leads back. */
enum class Tool(val title: String, val text: String, val icon: Int, val group: Group, val testOnly: Boolean = false, val module: String? = null, val needsServer: Boolean = false, val screen: Screen? = null) {
    /** The person's own check-in and check-out: the server's when someone is signed in, else the stand-in (test builds). */
    ATTENDANCE("My attendance", "Check in and out at your site, with the place and, where the site asks, a selfie.", R.drawable.ic_schedule, Group.WORK, module = "hr", needsServer = true, screen = Screen.MY_ATTENDANCE),

    /** Marking the team that has no phones, and sending it for approval: the server's, or the stand-in (test builds). */
    TEAM("My team", "Mark your team's attendance and send it for approval.", R.drawable.ic_groups, Group.WORK, module = "hr", needsServer = true, screen = Screen.MY_TEAM),

    /**
     * Registering the team's faces through the server (rule 5). Listed under More for HR and the admin only, who have
     * no team sheet of their own (walk F1); a supervisor or an engineer opens the same screen from My team.
     */
    FACES("Faces of the team", "Register the faces of the workers, with their consent.", R.drawable.ic_person, Group.WORK, module = "hr", screen = Screen.FACES),

    /** The person's own mail; a test build without a server shows the stand-in. Test builds and the phone test's release only (P387, [shownIn]). */
    MAIL("Mail", "Your mail.", R.drawable.ic_mail, Group.WORK, testOnly = true, module = "mail", screen = Screen.MAIL),

    /** My HR, read only (Release 1): the server's while someone is signed in (`ServerHr`); a test build without sign-in shows the stand-in. */
    HR("HR", "Your leave, attendance by month, holidays, payslips, pay and bank details.", R.drawable.ic_receipt, Group.WORK, module = "hr", screen = Screen.MY_HR),
    /** Piece 2: a site's project manager confirms face registrations and decides team photos; shown only with the server's lists. */
    FACE_CHECKS("Faces to check", "Confirm new faces and check team photos the face match was not sure about.", R.drawable.ic_person, Group.WORK, module = "hr"),

    /** Project files of the person's own sites, through the ERP (Drive door A); only with the server's part, never a stand-in. */
    FILES("Files", "Project files of your sites. Nothing is kept on this phone.", R.drawable.ic_folder, Group.WORK, module = "drive"),
    /** Away-day incidents (P173): HR and the admin decide them on the key phone; shown only with the server's list. */
    PRESENCE("Away-day incidents", "People away who used the app that day: suspend, clear or lift, with a reason.", R.drawable.ic_shield, Group.WORK, module = "hr"),
    /** AD3: rejected days and the server's reviews (core `Access.exceptions`: the admin, HR, a project manager); only with the server's part. */
    /** b91 (3.56 a): only while `bootstrap` `granted` holds an invitation to walk a site (core `Grant.SiteBoundary`). */
    WALK("Walk a site", "Record a site's edge or a new zone by walking or riding along it.", R.drawable.ic_fact_check, Group.WORK),
    /** A3 (core `Access.teams`): ask for a worker's first team or a change of team; only with the server's part. */
    TEAMS("Teams", "Ask for a new worker's first team, or a change of team. The approver decides.", R.drawable.ic_groups, Group.WORK, module = "hr"),
    EXCEPTIONS("Attendance problems", "Rejected days, and workers marked by hand or without a location: say why each happened.", R.drawable.ic_fact_check, Group.WORK, module = "hr"),

    /** R29 (core `Access.hrArea`): HR and the HR Head find a person and read their leave and attendance; only with the server's part. */
    HR_PEOPLE("People in HR", "Find a person: their leave and attendance. HR's approvals are in Inbox.", R.drawable.ic_groups, Group.WORK, module = "hr"),

    /** R22 (core `Access.personalRecords`): the HR Head answers who may read one personal record; only with the server's part. */
    READ_RECORD(com.example.erp.core.PersonalRecords.TITLE, com.example.erp.core.PersonalRecords.ROW, R.drawable.ic_id_document, Group.WORK),

    /** R23 (core `Access.decidesMailboxes`): who opens a mailbox that is not their own; only with the server's part. */
    MAILBOXES(com.example.erp.core.Mailboxes.TITLE, com.example.erp.core.Mailboxes.ROW, R.drawable.ic_mail, Group.WORK),
    ALERTS("Alerts", "Whether alerts reach this phone, and a test.", R.drawable.ic_bell, Group.APP, screen = Screen.ALERTS),

    /** The kill switch (P183): the person's other sign-ins, ended in one signed step; shown only while signed in. */
    SESSIONS("Sign out other devices", "Your other sign-ins: computers, tablets, Apple. End them all; this phone stays.", R.drawable.ic_computer, Group.APP),
    DISPLAY("Display", "The look in use, Outdoor mode and text size.", R.drawable.ic_contrast, Group.APP, screen = Screen.DISPLAY),
    PHONE("This phone", "Fingerprint sensor, secure chip, app version.", R.drawable.ic_phone_lock, Group.APP, screen = Screen.PHONE),
    /** P184: listed only while someone is signed in (the server's part); the person's number is never typed or shown. */
    NUMBER("Verify my number", "Prove that the mobile number on your record is yours, with one text message from this phone.", R.drawable.ic_phone, Group.APP),
    TRACE("Data trace", "Where the data of each action went.", R.drawable.ic_timeline, Group.APP, screen = Screen.TRACE),

    /** S6 (b88): only while the admin has this phone on as a number-check receiver (`granted`) and someone is signed in. */
    RECEIVER(RECEIVER_TITLE, RECEIVER_OFF, R.drawable.ic_phone, Group.APP),

    /** The own QR route (P82): this phone signs the person in on a computer. Only where offered (`HybridRoute.why`). */
    COMPUTER("Sign in on a computer", "Scan the computer's code, then your fingerprint.", R.drawable.ic_key, Group.APP),

    /** The open-source licences and notices of everything in the app, word for word (Apache-2.0 4(d), BSD clause 2). */
    LICENCES("Licences", "The open-source licences of everything in this app.", R.drawable.ic_doc, Group.APP),

    /** Against a stand-in until the server keeps delegations and checks them. Test builds only. */
    DELEGATION("Delegation", "Your approvals to your deputy or a peer while you are on leave. Stand-in. Test builds.", R.drawable.ic_swap, Group.TEST, testOnly = true),

    /** The Welcome screens against a stand-in: the access request has no server part yet, and the sign-in's screens are shown in every state. Test builds only. */
    WELCOME("Welcome preview", "The first-start screens against a stand-in. Test builds.", R.drawable.ic_key, Group.TEST, testOnly = true),

    /** The face trial's own home screen inside this app, to compare the two side by side (MD, 1 Dec 2026). Test builds only. */
    FACE_TEST("Face trial", "The face trial's screen in this app: register, check, results. Test builds.", R.drawable.ic_person, Group.TEST, testOnly = true),

    /** Registering faces kept on this phone only (test mode), for the stand-in's workers (walk F1). Test builds only. */
    FACE_PHONE("Face test (this phone only)", "Register faces on this phone only, without the company system. Test builds.", R.drawable.ic_person, Group.TEST, testOnly = true),

    /** The admin's start page (22 December 2026, core AdminConsole): what waits and every admin job in groups; the admin only, on a server with b113's calls. */
    ADMIN_HOME("All admin jobs", "What needs you, and every admin job in groups. Search for one.", R.drawable.ic_shield, Group.ADMIN),

    /** AD0, AD1: the sign-up requests this person may decide (core `Access.accessRequests`: the admin, a PM, HR; anyone else while `pending` lists one, b104); only with the server's part. */
    ACCESS("Access requests", "Phone sign-ups waiting for your check or approval.", R.drawable.ic_access_key_person, Group.ADMIN),

    /** R24 (core `Access.choosesHeads`): who is HR Head, administrator or head of a department; the owner's (before the handover the first administrator's), only with the server's part. */
    INSTALLED(com.example.erp.core.Installed.TITLE, com.example.erp.core.Installed.ROW, R.drawable.ic_groups, Group.ADMIN),

    /** AD5 (R17): the phones with the face part, Remove and Lift; the admin only, with the server's part. */
    PHONES("Phones", "Phones that hold workers' faces: remove the face part of a lost phone, or lift it.", R.drawable.ic_phone_lock, Group.ADMIN),

    /** AD6 (R17): the number-check receiver phones and their test message; the admin only, with the server's part. */
    RECEIVERS("Number-check receivers", "Phones set up for number checks. In this version you can only switch them off.", R.drawable.ic_phone, Group.ADMIN),

    /** b113 (A1): people, their roles and their accounts; the admin only, on a server with these calls (core AdminPhone). */
    PEOPLE("People", "Give or take a role, switch an account off or on.", R.drawable.ic_person, Group.ADMIN),

    /** b113 (A4): the admin settings, page by page; the admin only, on a server with these calls. */
    ADMIN_SETTINGS("Settings", "The app, face check, sign-up, approval and reminder settings.", R.drawable.ic_display, Group.ADMIN),

    /** P364: the admin's settings change started on a computer, confirmed here; the admin only, on their key phone, on a server with it. Only this row and the admin's start page lead to it: no alert, no link. */
    COMPUTER_CHANGE(com.example.erp.core.ComputerChanges.TITLE, "Scan the computer's code, then your fingerprint.", R.drawable.ic_computer, Group.ADMIN),

    /** b113 (A2): sites, their people and shifts; the admin only, on a server with these calls. */
    SITES("Site setup", "Make or change a site: its project, shifts, people and machines.", R.drawable.ic_groups, Group.ADMIN),

    /** P215 (S8, b86): each site's zones and their settings; the admin and a project manager, with the server's part. */
    ZONES("Site zones", "Where a check-in counts as at the site: zones, their approval and settings.", R.drawable.ic_fact_check, Group.ADMIN),

    /** b102: the sign-in key made from an administrator's single-use invitation, for a test site without a key phone. Test builds only. */
    INVITE("Make my key from an invitation", "Open or paste the invitation link from your administrator. Test builds.", R.drawable.ic_key, Group.TEST, testOnly = true),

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
    /** The settings in use; every change sets `Format`'s date and time formats too (S2: `date_format`, `time_format`). */
    @Volatile
    var now: AppSettings = AppSettings.DEFAULTS
        set(value) {
            field = value
            com.example.erp.core.Format.use(value.dateFormat, value.timeFormat)
        }
    /** P311 (core `SignedDecision` SD14): how long each kind of signed decision is kept; none until a start answer. */
    @Volatile
    var windows: com.example.erp.core.DecisionWindows = com.example.erp.core.DecisionWindows.NONE
        set(value) {
            field = value
            com.example.erp.core.SignedDecision.use(value) // SD21
        }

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
    /** P317: the text size picked on Display; kept on this phone. */
    val textSize: TextSize = TextSize.PHONE,
    val alerts: AlertsView = AlertsView(),
    /** P334: Android's battery question or the maker's card is due, for the signed-in person's first page; null: neither. */
    val battery: BatteryStep? = null,
    /** P382: the app's own page about alerts is due, on the signed-in person's first page. */
    val askAlerts: Boolean = false,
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
    /** What the signed-in person may be shown, from the server's facts about them (core Access); null when nobody is
     *  signed in (a test build then shows everything with its stand-ins). */
    val screens: Set<Screen>? = null,
    /** Inbox against the server, while someone is signed in; null otherwise (a test build then shows the stand-in). */
    val inbox: ServerInbox? = null,
    /** My HR against the server, while someone is signed in; null otherwise (a test build then shows the stand-in). */
    val hr: ServerHr? = null,
    /** Cockpit's figures against the server, while someone is signed in; null otherwise (a test build then shows the stand-in). */
    val cockpit: ServerCockpit? = null,
    /** Presence incidents against the server, for HR and the admin while signed in; null otherwise (never a stand-in). */
    val presence: ServerPresence? = null,
    /** Piece 2: Faces to check against the server, for a site's project manager (core `Access.faceChecks`); null otherwise (never a stand-in). */
    val faceChecks: ServerFaceChecks? = null,
    /** The kill switch (P183) against the server, while someone is signed in; null otherwise (never a stand-in). */
    val sessions: ServerSessions? = null,
    /** The admin (core `Facts.manager`): "Allow a tablet again" on the kill switch's screen. */
    val sessionsAdmin: Boolean = false,
    /** AD0, AD1: the sign-up requests against the server, for anyone signed in (b104; shown by [accessAlways] or while `pending` lists one) (never a stand-in). */
    val accessRequests: ServerSignups? = null,
    /** R16 (b104): Access requests is shown whatever `pending` says (the admin, a PM, HR); false: only while it lists a request. */
    val accessAlways: Boolean = true,
    /** AD5, AD6 (R17): Phones and Number-check receivers against the server, for the admin only; null otherwise (never a stand-in). */
    val adminLists: ServerAdminLists? = null,
    /** b113: the server has the admin's phone calls (core AdminPhone.server): People, Settings and Site setup, with [adminLists]. */
    val adminPhone: Boolean = false,
    /** P364: the server has the changes started on a computer (core ComputerChanges.CONTRACTS). */
    val computerChange: Boolean = false,
    /** The number of the settings this phone works with (`bootstrap` `settings_version`), said above the admin settings; null: none sent. */
    val settingsVersion: Int? = null,
    /** P215 (S8, b86): Site zones against the server, for the admin and a project manager (core `Access.zones`); null otherwise (never a stand-in). */
    val zones: ServerZones? = null,
    /** b91: the site walk against the server while someone is signed in (Site zones for the admin, Walk a site for an invitation); null otherwise. */
    val walk: ServerWalk? = null,
    /** AD3: attendance exceptions against the server, for the admin, HR and a project manager (core `Access.exceptions`); null otherwise (never a stand-in). */
    val exceptions: ServerExceptions? = null,
    /** A3: team requests against the server, for who asks for teams (core `Access.teams`); null otherwise (never a stand-in). */
    val teams: ServerTeams? = null,
    /** R29: HR's area against the server, for HR and the HR Head (core `Access.hrArea`); null otherwise (never a stand-in). */
    val hrPeople: ServerHrPeople? = null,
    /** R22: the questions about one personal record against the server, for who answers them (core `Access.personalRecords`); null otherwise (never a stand-in). */
    val personalRecords: ServerPersonalRecords? = null,
    /** R23: who opens which mailbox against the server, for who decides it (core `Access.decidesMailboxes`); null otherwise (never a stand-in). */
    val mailboxAccess: ServerMailboxes? = null,
    /** R24: the heads and administrators against the server, for who chooses them (core `Access.choosesHeads`); null otherwise (never a stand-in). */
    val installed: ServerInstalled? = null,
    /** Tasks against the server and the signed-in user (never shown), while someone is signed in; null otherwise (a test build then shows the stand-in). */
    val tasks: Pair<ServerTasks, String>? = null,
    /** The mobile number check against the server (P184), while someone is signed in; null otherwise (never a stand-in). */
    val numberCheck: ServerNumberCheck? = null,
    /** S6 (b88): this phone as a number-check receiver, while `granted` holds `number_receiver` and someone is signed in; else null. */
    val receiver: ServerReceiver? = null,
    /** Project files through the ERP (Drive door A), while someone is signed in; null otherwise (never a stand-in). */
    val files: ServerFiles? = null,
    /** HR or the admin (core `Facts`): Faces of the team lists every site's workers, not only their own sites'. */
    val faceEverywhere: Boolean = false,
    /** Face work (core `Access.faceWork`: supervisors, engineers, who registers; never a PM): marking the team by face. */
    val markByFace: Boolean = false,
    /** P142, P143: "A newer version of the app is ready" with the download page's address as text (core SignIn S32). */
    val updateNotice: String? = null,
    /** P384: the app's own update, on Cockpit and This phone; null: nobody is signed in. */
    val update: UpdateDesk? = null,
    /** The signed-in person's name as the server gave it at sign-in, for the letters on Cockpit's account button; null: none is held. */
    val person: String? = null,
    /** This build's sign-in host and key scope (P82; [AppKey.scope]): where "Sign in on a computer" may run. Null: none. */
    val signInScope: com.example.erp.core.KeyScope? = AppKey.scope(),
    /** Chat against the library (P1b), while someone is signed in and only in a build that shows it (P387); null otherwise (a test build then shows the stand-in). */
    val chat: ChatHere? = null,
    /** b74: Mail with the person's own mailboxes, while someone is signed in, in a build that shows it (P387) with the mail values; null: the stand-in (test builds). */
    val mail: MailHere? = null,
    /** b102: This phone holds the sign-in key the login service took (the sign-up's record, as the phone beat reads it). */
    val holdsKey: Boolean = false,
    /** b108: This phone's "Company network" row: its status and line ([PrivateLink.shown]). */
    /** b108, PN24: This phone's "Join" (one fingerprint), while the last join needs a new one; null: not offered. */
    val joinNetwork: (() -> Unit)? = null,
    val companyNetwork: Pair<com.example.erp.core.PrivateNetwork.Status, String> = com.example.erp.core.PrivateNetwork.Status.OFF to com.example.erp.core.PrivateNetwork.OFF_LINE,
    /** b102: More → Test builds only → "Make my key from an invitation"; null: no sign-in service here (a real build: never drawn). */
    val invite: InviteHere? = null,
)

/**
 * Whether My team marks by face on this phone (rule 5): face work by the server's facts, not the Faces screen, which
 * since P159 is only for who registers (second review). A test build without sign-in: yes.
 */
internal fun teamFacesAllowed(state: FrameState): Boolean = state.screens == null || state.markByFace

/** What the activity hands the frame as [FrameState.markByFace]: face work by the signed-in person's facts; nobody: no. */
internal fun markByFace(door: com.example.erp.core.Door?): Boolean = (door as? com.example.erp.core.Door.In)?.facts?.let(com.example.erp.core.Access::faceWork) == true

/** How long the line of an alert stays at the top of the open app. */
private const val LINE_MS = 15_000L

/** How long the frame waits after a change in Inbox before reading its number, so a burst of signals is one reading. */
internal const val INBOX_BURST_MS = 500L

/**
 * The frame around every screen: a bottom bar on a phone, a side rail on a tablet or a phone turned sideways,
 * chosen by the window's width.
 *
 * @param sign asks for the fingerprint to confirm one step. [decide]: the same for a verify, approve or pay (S10),
 *   which also unlocks its signature; required for the decision screens.
 * @param goTo the place an alert asked for; [onWent] is called once it was looked at. [goTool] the screen behind More
 *   it asked for (mail lives under More).
 * @param goItem the one thing (an approval, a chat, a mail) an alert asked for, with [goTo].
 * @param line an alert that arrived while the app is open: its fixed words, shown at the top; [onLine] is told
 *   whether the person opened it or it only went away.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun AppFrame(
    state: FrameState,
    sign: (what: String, done: (Boolean, String?) -> Unit) -> Unit,
    alertActions: AlertActions,
    onAddSample: () -> Unit,
    onAutomaticOutdoor: (Boolean) -> Unit,
    onForcedOutdoor: (Boolean) -> Unit,
    onTextSize: (TextSize) -> Unit = {},
    goTo: Place? = null,
    goTool: Tool? = null,
    onWent: () -> Unit = {},
    goItem: InboxJump? = null,
    line: String? = null,
    onLine: (open: Boolean) -> Unit = {},
    /**
     * Goes up by one each time Inbox may have changed while the app is open: something arrived ([line]'s alert, by
     * each arrival, never by its words), a `remove` took an Inbox alert away (b11), or the app came back to the front.
     * The bar's Inbox number and, with Inbox on screen, its list are read again; so are the person's own tasks, for the
     * bar's Tasks number.
     */
    inboxChanged: Int = 0,
    onSettings: (AppSettings) -> Unit = {},
    /** The server said a setting changed (Faces to check, `approve_off`): the settings are read again. */
    onSettingsStale: () -> Unit = {},
    onSignOut: (() -> Unit)? = null,
    /** The phone's day, asked when a screen opens (b57: never on a timer): when it changed, the tasks are read again so "due today" turns to "overdue". */
    today: () -> LocalDate = LocalDate::now,
    /** S10 (SD4): the decision screens' question: it also unlocks the decision's one signature. Others use [sign]. */
    decide: (what: String, done: (Boolean, String?) -> Unit) -> Unit = sign,
    /** b109: [decide] for the signed steps that are not approvals (sign out other devices, phones, zones, number check). */
    act: (what: String, done: (Boolean, String?) -> Unit) -> Unit = decide,
    /** b97: the app key's questions (the signed check-in, a save kept to send later); null: none here. */
    keys: KeyQuestions? = null,
    /** P396: goes up when [state] follows a changed access (core `AccessWatch`), 0: nothing to say; [onAccessSaid] once it is said. */
    accessChanged: Int = 0,
    onAccessSaid: () -> Unit = {},
) {
    // The server's settings; in a test build the Settings preview may change them on this phone.
    var settings by remember(state.settings) { mutableStateOf(state.settings) }
    val changeSettings: (AppSettings) -> Unit = { settings = it; onSettings(it) }
    // A module the server switched off is not shown (B43); More and its own screens always stay.
    // The person's roles decide too (piece 2): a place or tool whose screen they may not use is not shown.
    val mine = { screen: Screen? -> screen == null || state.screens == null || screen in state.screens }
    // A real build has Inbox, Tasks and Cockpit only with the server's: nobody signed in, nothing to show (never the stand-in).
    val serverOnly = { place: Place -> !state.testBuild && ((place == Place.INBOX && state.inbox == null) || (place == Place.TASKS && state.tasks == null) || (place == Place.COCKPIT && (state.cockpit == null || state.attendance == null))) }
    val places = Place.entries.filter { it.shownIn(state) && !serverOnly(it) && (it.module == null || it.module in settings.modules) && mine(it.screen) }
    // Signing in on a computer: offered only where the route can run here (a phone with Bluetooth advertising, P82).
    val computerWhy = HybridRoute.why(LocalContext.current, state.signInScope)
    val tools = Tool.entries.filter {
        it.shownIn(state) && (it.module == null || it.module in settings.modules) && (!it.needsServer || state.testBuild || state.attendance != null) && mine(it.screen) &&
            (it != Tool.HR || state.testBuild || state.hr != null) && (it != Tool.PRESENCE || state.presence != null) && (it != Tool.FACE_CHECKS || state.faceChecks != null) && (it != Tool.SESSIONS || state.sessions != null) &&
            (it != Tool.READ_RECORD || state.personalRecords?.notThere == false) &&
            (it != Tool.MAILBOXES || state.mailboxAccess?.notThere == false) &&
            (it != Tool.INSTALLED || state.installed?.notThere == false) &&
            (it != Tool.NUMBER || state.numberCheck != null) && (it != Tool.RECEIVER || state.receiver != null) && (it != Tool.FILES || state.files != null) && (it != Tool.COMPUTER || computerWhy == null) && (it != Tool.ACCESS || state.accessRequests != null) &&
            (it !in setOf(Tool.PHONES, Tool.RECEIVERS) || state.adminLists != null) && (it !in setOf(Tool.ADMIN_HOME, Tool.PEOPLE, Tool.ADMIN_SETTINGS, Tool.SITES) || (state.adminLists != null && state.adminPhone)) && (it != Tool.COMPUTER_CHANGE || (state.adminLists != null && state.computerChange && state.holdsKey)) && (it != Tool.ZONES || state.zones != null) && (it != Tool.WALK || state.walk?.grants()?.isNotEmpty() == true) &&
            (it != Tool.EXCEPTIONS || state.exceptions != null) && (it != Tool.TEAMS || state.teams != null) && (it != Tool.HR_PEOPLE || state.hrPeople != null)
    }
    var chosen by rememberSaveable { mutableStateOf(places.first()) }
    var chosenTool by rememberSaveable { mutableStateOf<Tool?>(null) }
    // My team opened on its sent records (a Cockpit card), and where Faces of the team leads back to (My team or More).
    var teamRecords by rememberSaveable { mutableStateOf(false) }
    var facesFrom by rememberSaveable { mutableStateOf<Tool?>(null) }
    // Inbox or Chat opened from a Cockpit card: Back returns to Cockpit (walk R8). A screen behind More opened from a
    // card is drawn over Cockpit itself, so Back and the bar stay on Cockpit.
    var fromCockpit by rememberSaveable { mutableStateOf(false) }
    // A job opened from the admin's start page leads back to it, on the group it was opened from.
    var fromConsole by rememberSaveable { mutableStateOf(false) }
    var consoleGroup by rememberSaveable { mutableStateOf<com.example.erp.core.AdminGroup?>(null) }
    // R20: the Cockpit card whose list is open in the app; null: Cockpit itself.
    var cardList by remember { mutableStateOf<com.example.erp.core.NumberCard?>(null) }
    val place = chosen.takeIf { it in places } ?: places.first()
    val tool = chosenTool?.takeIf { it in tools }
    // The screen on show, by its fixed code name, for a crash report (C11); none once the frame is gone (a lock, sign-out).
    val context = LocalContext.current
    val screenCode = tool?.let { "MORE.${it.name}" } ?: place.name
    DisposableEffect(screenCode) {
        Crashes.at(context, screenCode)
        onDispose { Crashes.at(context, null) }
    }
    fun go(to: Place) { chosen = to }
    // The away-day incident (P173) or attendance exception (AD3) an Inbox row or an alert asked for, or the site of a waiting zone (the admin's start page); forgotten when anything else behind More opens.
    var incident by remember { mutableStateOf<String?>(null) }
    fun open(to: Tool?, records: Boolean = false, from: Tool? = null, about: String? = null) { chosenTool = to; teamRecords = records; facesFrom = from; incident = about; fromConsole = false }
    // SD22: "Open" on a line at the bottom draws its screen anew, also the one that is open already and for the same person as before.
    var openTaps by remember { mutableIntStateOf(0) }
    // A step made in More or in one of its screens; null: back.
    fun openFromMore(to: Tool?, about: String? = null) {
        val job = tool == Tool.ADMIN_HOME && to != null
        if (tool == null) consoleGroup = null
        open(if (to == null && fromConsole) Tool.ADMIN_HOME else to, about = about)
        fromConsole = job
    }
    // Where a Cockpit card may lead: only to a place that is shown (B43).
    val leads = setOfNotNull(
        Lead.INBOX.takeIf { Place.INBOX in places }, Lead.CHAT.takeIf { Place.CHAT in places }, Lead.MAIL.takeIf { Tool.MAIL in tools },
        Lead.MY_ATTENDANCE.takeIf { Tool.ATTENDANCE in tools }, Lead.MY_TEAM.takeIf { Tool.TEAM in tools }, Lead.TEAM_RECORDS.takeIf { Tool.TEAM in tools },
        Lead.FACES.takeIf { Tool.FACES in tools }, Lead.TASKS.takeIf { Place.TASKS in places }, Lead.PRESENCE.takeIf { Tool.PRESENCE in tools }, Lead.NUMBER.takeIf { Tool.NUMBER in tools },
        Lead.EXCEPTIONS.takeIf { Tool.EXCEPTIONS in tools }, Lead.ZONES.takeIf { Tool.ZONES in tools },
        Lead.FACE_CHECKS.takeIf { Tool.FACE_CHECKS in tools }, Lead.READ_RECORD.takeIf { Tool.READ_RECORD in tools },
    )
    // The unread mail is said on More only while Mail is shown.
    val mailCount = { counts: Map<Place, Int> -> if (Tool.MAIL in tools) counts[Place.MORE] ?: 0 else 0 }
    // A tap on an alert asks for a place. Only a place this build shows is opened; the wish is then forgotten.
    // The one thing it asked for belongs to that screen ([screenCode]) and is forgotten when the person leaves it.
    var asked by remember { mutableStateOf<Pair<String, InboxJump>?>(null) }
    val jump = asked?.takeIf { it.first == screenCode }?.second
    LaunchedEffect(screenCode) { if (asked?.first != screenCode) asked = null }
    // P334: an alert led here and the person has not used the bar since: what it opened may be on screen ([jump] is gone by then).
    var led by rememberSaveable { mutableStateOf(false) }
    // A tapped alert whose place cannot be opened here: one line says why ([NOT_FOR_YOU], [NOT_IN_THIS_VERSION]).
    // Each new tap shows it for the full time again.
    var missing by remember { mutableStateOf<String?>(null) }
    var missingTap by remember { mutableIntStateOf(0) }
    val testState = TestParts.rememberState()
    // Someone is signed in to a real server: a stand-in beside the real screens says it is made up (walk R3).
    val madeUp = state.attendance != null || state.inbox != null
    // P396: one line says that the pages follow the person's new access. The page on screen stays as it is, with all that is
    // typed on it; one they may no longer use closes, and a second line says so until it is read. Cockpit reads its cards anew.
    var accessLine by remember { mutableStateOf(false) }
    var pageClosed by remember { mutableStateOf(false) }
    var accessRound by remember { mutableIntStateOf(0) }
    LaunchedEffect(accessChanged) {
        if (accessChanged == 0) return@LaunchedEffect
        val toolGone = chosenTool.let { it != null && it !in tools }
        if (toolGone || chosen !in places) {
            pageClosed = true
            fromCockpit = false
            if (chosen !in places) go(places.first())
            open(null)
        }
        accessLine = true
        accessRound = accessChanged
        onAccessSaid()
    }
    LaunchedEffect(accessRound) {
        if (accessRound == 0) return@LaunchedEffect
        delay(LINE_MS)
        accessLine = false
    }
    // The numbers on the bar. Made up with the stand-ins, so only in test builds: a real build shows none until the
    // servers' own counts exist (never a count of alerts; cleanup list). Review, 30 Nov: More showed a made-up "2".
    val counts = remember {
        val now = LocalDateTime.now()
        if (!state.testBuild) mutableStateMapOf()
        else mutableStateMapOf<Place, Int>().apply { putAll(TestParts.counts(now, settings.tasksCount).filterKeys { (it != Place.INBOX || state.inbox == null) && (it != Place.TASKS || state.tasks == null) }) }
    }
    // Walk R2: with the server's Inbox the number is its list's, read here, again whenever Inbox reads it, and again when
    // Inbox may have changed while the app is open ([inboxChanged]); never the stand-in's. Not all readable: no number.
    // The frame's readings and Inbox's share one order, so an older answer never overwrites a newer one.
    // The list itself is kept and handed to Cockpit: its vault card counts the very list the bar's number is the size of.
    // Kept for one sign-in only: with another server's Inbox (sign-out, another person) the list, its order and the
    // number start empty. (Locked or signed out, the frame itself is not drawn, so nothing kept is on screen.)
    var inboxRead by remember(state.inbox) { mutableStateOf(Reading<List<WaitingItem>>()) }
    // b120: the places whose number is the one last read (no connection now): kept, but drawn as not live (BarIcon).
    val lastRead = remember { mutableStateMapOf<Place, Boolean>() }
    // b120: past the offline hours nothing kept is shown (KeptCopy's own check, every 30 s): those numbers go too.
    val anyLastRead = lastRead.isNotEmpty()
    LaunchedEffect(anyLastRead) {
        while (anyLastRead) {
            if (OfflineReads.hidden()) {
                lastRead.keys.toList().forEach { counts.remove(it) }
                lastRead.clear()
            }
            delay(30_000)
        }
    }
    val inboxOrder = remember(state.inbox) {
        ReadOrder<List<WaitingItem>>(offline = { inboxRead = Reading(true, null); if (Place.INBOX in counts) lastRead[Place.INBOX] = true }) { list ->
            inboxRead = Reading(true, list)
            lastRead.remove(Place.INBOX)
        }
    }
    var firstRead by remember(state.inbox) { mutableStateOf(true) }
    // Inbox was open and is left: its own reading may never answer (a decision, then away at once), so the frame reads again.
    val onInbox = place == Place.INBOX
    var wasOnInbox by remember { mutableStateOf(false) }
    var inboxLeft by remember { mutableIntStateOf(0) }
    LaunchedEffect(onInbox) {
        if (onInbox) wasOnInbox = true
        else if (wasOnInbox) {
            wasOnInbox = false
            inboxLeft++
        }
    }
    // Cockpit's "Try again": Inbox and the tasks are read again.
    var reload by remember { mutableIntStateOf(0) }
    // A person without the place (roles, a module that is off) has no number and no card for it: nothing is read.
    val inboxShown = Place.INBOX in places
    val tasksShown = Place.TASKS in places
    // b58 (core `Lanes` L5): something arrived or the app came back: the background answers just read are not handed out
    // again (the readings below wait INBOX_BURST_MS first).
    LaunchedEffect(inboxChanged) { if (inboxChanged != 0) APP_LANES.tap() }
    LaunchedEffect(state.inbox, inboxChanged, inboxShown, reload, inboxLeft) {
        val server = state.inbox
        if (server == null) {
            if (state.testBuild) TestParts.counts(LocalDateTime.now(), settings.tasksCount)[Place.INBOX]?.let { counts[Place.INBOX] = it }
            else counts.remove(Place.INBOX)
            return@LaunchedEffect
        }
        if (!inboxShown) return@LaunchedEffect
        // A burst of signals (several arrivals or removals at once) is one reading: each new one restarts this wait.
        if (inboxChanged != 0) delay(INBOX_BURST_MS)
        if (firstRead) counts.remove(Place.INBOX)
        firstRead = false
        val ticket = inboxOrder.start()
        // b58: the bar's numbers are background reads (lane 3, core `Lanes`).
        // b120: read as Inbox reads it, so an answer from the kept copy (no connection) keeps the bar's last number,
        // drawn "as last read"; still inside the frame's own time limit, so a reading that never answers ends Cockpit's
        // wait as before (b55). A whole live answer is kept as a copy (OC1), as Inbox's own reading keeps it: the same
        // call, the same user and the same checks of KeptCopies (README, "Offline data").
        val read = OfflineReads.background {
            OfflineReads.within({ KeptRead<Pair<List<WaitingItem>?, Boolean>>(null to true, null) }) {
                kotlinx.coroutines.runBlocking { OfflineReads.read({ (list, failed): Pair<List<WaitingItem>?, Boolean> -> list != null && !failed }) { server.list() } }
            }
        }
        val (items, failed) = read.value
        inboxOrder.answer(ticket, items?.takeIf { !failed && read.asOf == null }, noConnection = read.asOf != null)
    }
    // Test builds: what the Tasks number counts is a setting (B51); the stand-in's number follows a change at once.
    LaunchedEffect(settings.tasksCount) { if (state.testBuild && state.tasks == null) TestParts.counts(LocalDateTime.now(), settings.tasksCount)[Place.TASKS]?.let { counts[Place.TASKS] = it } }
    // With the server's Tasks the bar's number is counted from the person's own tasks (`mine` alone, never the team's
    // board): read once here, again when Tasks was left (a task may have been done there), when something arrived or
    // the app came back ([inboxChanged]), when a screen opens on a new day (the book is counted on the server's day of its
    // reading, so "due today" turns to "overdue" only with a new one) and at "Try again"; not on every return to
    // Cockpit. While Tasks is on screen its own reading says the number. The same reading goes to Cockpit's "Tasks
    // Today": one reading, one number. Kept for one sign-in only, as the Inbox list is.
    var tasksRead by remember(state.tasks) { mutableStateOf(Reading<TaskBook>()) }
    // b120: the last reading came from the kept copy (no connection).
    var tasksOffline by remember(state.tasks) { mutableStateOf(false) }
    val onTasks = place == Place.TASKS
    val countsTasks = state.tasks != null && tasksShown
    // b57: the day is looked at when a screen opens, never on a timer, so no phone reads its tasks at midnight on its
    // own (every open phone at once); an arrival ([inboxChanged]) reads them too.
    var day by remember { mutableStateOf(today()) }
    // The day of the last reading (not a key): a reading for any reason (an arrival after a resume past midnight) counts
    // for the new day, so the next screen opened does not read again.
    val readOn = remember { java.util.concurrent.atomic.AtomicReference(today()) }
    LaunchedEffect(place, tool) { if (countsTasks) today().let { if (it != readOn.get()) day = it } }
    LaunchedEffect(state.tasks, tasksShown, onTasks, inboxChanged, reload, day) {
        if (state.tasks == null && !state.testBuild) counts.remove(Place.TASKS)
        val server = state.tasks?.first?.takeIf { tasksShown && !onTasks } ?: return@LaunchedEffect
        if (inboxChanged != 0) delay(INBOX_BURST_MS)
        readOn.set(today())
        // b120: as Inbox's number: from the kept copy (no connection) the number stays, drawn "as last read"; a whole
        // live answer is kept as a copy (README, "Offline data"). Cockpit gets no book from a copy, as before.
        val read = OfflineReads.background {
            OfflineReads.within({ KeptRead<TaskBook?>(null, null) }) { kotlinx.coroutines.runBlocking { OfflineReads.read({ book: TaskBook? -> book != null }) { server.own() } } }
        }
        tasksOffline = read.asOf != null
        tasksRead = Reading(true, read.value.takeIf { read.asOf == null })
    }
    // b42: a number lost to the connection is read again by itself (not while its own place is open: that place reads).
    // b128: Faces to check read for its counts only (the bar's Inbox number, Cockpit's green card, Inbox's face rows),
    // with the same list Faces to check shows: when Inbox is read, and again when Faces to check is left. Not readable: no
    // count of it, and a face registration's row in the Inbox list is counted as before.
    val facesServer = state.faceChecks?.takeIf { Tool.FACE_CHECKS in tools }
    var facesRead by remember(facesServer) { mutableStateOf(Reading<FaceWork>()) }
    // b120 with b128: the faces last read are kept, without a connection, for the bar's Inbox number only (drawn "as
    // last read"); never shown as live (Inbox, Cockpit), read again by themselves, gone past the offline hours.
    var facesOffline by remember(facesServer) { mutableStateOf(false) }
    LaunchedEffect(facesOffline) {
        while (facesOffline) {
            if (OfflineReads.hidden()) {
                facesRead = Reading(true, null)
                facesOffline = false
            }
            delay(30_000)
        }
    }
    val onFaces = tool == Tool.FACE_CHECKS
    LaunchedEffect(facesServer, onFaces, inboxChanged, reload, inboxLeft) {
        val server = facesServer?.takeIf { !onFaces } ?: return@LaunchedEffect
        if (inboxChanged != 0) delay(INBOX_BURST_MS)
        val read = OfflineReads.background { OfflineReads.within({ null }) { server.read() } }
        val work = (read as? Part.Shown)?.value?.let { FaceWork.of(it.registrations, it.captures, it.me) }
        // b120 with b128: without a connection the faces last read stay, for the Inbox number kept as last read only.
        val noConnection = (read as? Part.Missing)?.why == com.example.erp.core.Why.NO_CONNECTION
        if (work == null && noConnection && facesRead.value != null) facesOffline = true
        else {
            facesRead = Reading(true, work)
            facesOffline = false
        }
    }
    // The bar's Inbox number (b125: the rows the person can act on) with what waits in Faces to check (b128). Not read: no number.
    LaunchedEffect(inboxRead, facesRead, facesOffline) {
        val list = inboxRead.value
        val faces = facesRead.value
        if (list != null) counts[Place.INBOX] = list.count { Today.inboxCounted(it, facesApart = faces != null) } + (faces?.total ?: 0)
        else if (inboxRead.done && lastRead[Place.INBOX] != true) counts.remove(Place.INBOX)
        // A number with faces kept from before the connection went is drawn as last read; live on both sides, it is live.
        if (facesOffline && Place.INBOX in counts) lastRead[Place.INBOX] = true
        else if (list != null && !facesOffline) lastRead.remove(Place.INBOX)
    }
    val inboxLost = state.inbox != null && inboxShown && !onInbox && inboxRead.done && inboxRead.value == null
    val tasksLost = state.tasks != null && tasksShown && !onTasks && tasksRead.done && tasksRead.value == null
    val facesLost = facesServer != null && !onFaces && facesRead.done && (facesRead.value == null || facesOffline)
    AutoRecover(inboxLost || tasksLost || facesLost) { inboxRead = Reading(); tasksRead = Reading(); facesRead = Reading(); facesOffline = false; reload++ }
    // Not readable, or not read yet for this sign-in: no number, never an older one or another person's.

    LaunchedEffect(tasksRead, settings.tasksCount) {
        val book = tasksRead.value
        when {
            book != null -> { counts[Place.TASKS] = Tasks.count(book.lists, book.today, settings.tasksCount); lastRead.remove(Place.TASKS) }
            tasksOffline && Place.TASKS in counts -> lastRead[Place.TASKS] = true
            state.tasks != null -> { counts.remove(Place.TASKS); lastRead.remove(Place.TASKS) }
        }
    }
    // Looking at a place is what its alert asked for: the alert goes. Approvals stay until they are decided.
    LaunchedEffect(place, tool) {
        when {
            place == Place.CHAT -> { alertActions.seen("chat"); alertActions.seen("notice") }
            tool == Tool.MAIL -> alertActions.seen("mail")
            else -> Unit
        }
    }
    LaunchedEffect(missingTap) {
        if (missing != null) {
            delay(LINE_MS)
            missing = null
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
            // b128: an alert about a face waiting opens Faces to check itself, never a row of Inbox.
            val toFaces = Today.alertLead(goItem?.about) == Lead.FACE_CHECKS && Tool.FACE_CHECKS in tools
            if (toFaces) {
                fromCockpit = false
                go(Place.MORE)
                open(Tool.FACE_CHECKS)
                asked = null
            } else if (goTo in places && (goTool == null || goTool in tools)) {
                // An alert moves the frame: Back no longer leads to the Cockpit card it once came from.
                fromCockpit = false
                go(goTo)
                open(goTool)
                asked = goItem?.let { item -> (goTool?.let { "MORE.${it.name}" } ?: goTo.name) to item }
                led = true
            } else {
                // Not in this kind of build at all (Inbox, Chat, Mail in a real build): said so, never the web (MD, 13
                // Dec). Otherwise this person's roles or the modules hide it here.
                val notBuilt = !goTo.shownIn(state) || serverOnly(goTo) || goTool?.shownIn(state) == false
                missing = if (notBuilt) NOT_IN_THIS_VERSION else NOT_FOR_YOU
                missingTap++
            }
            onWent()
        }
    }
    // P334, P382: only over the first page itself, never over a screen opened from it (My attendance) or while an alert leads
    // elsewhere; where Inbox is the first page (no Cockpit, no Tasks), not over what an alert opened in it either.
    val onFirstPage = place == places.first() && tool == null && cardList == null && goTo == null && (place == Place.COCKPIT || !led)
    // P382: alerts first; the battery question comes once this page, and the phone's question behind it, are closed.
    if (state.askAlerts && onFirstPage) return AlertAskPage(alertActions.askAlerts)
    if (state.battery == BatteryStep.ASK && onFirstPage) BatteryQuestion(alertActions)
    // Back from Inbox or Chat opened from a Cockpit card goes back to Cockpit; their own inner views come first.
    BackHandler(enabled = fromCockpit && place != Place.COCKPIT) { fromCockpit = false; go(Place.COCKPIT) }
    val barType = barWhileTyping(WindowInsets.isImeVisible || MapRoom.pages > 0, NavigationSuiteScaffoldDefaults.calculateFromAdaptiveInfo(currentWindowAdaptiveInfo()))
    val barColors = barItemColors()
    NavigationSuiteScaffold(
        layoutType = barType,
        // The bar (and the rail) on its own surface, a step off the page (design stage 2).
        navigationSuiteColors = NavigationSuiteDefaults.colors(navigationBarContainerColor = Look.Nav, navigationRailContainerColor = Look.Nav),
        navigationSuiteItems = {
            for (item in places) {
                item(
                    selected = place == item,
                    // A tap on More always shows More's own list, also when one of its screens is open.
                    onClick = { go(item); open(null); fromCockpit = false; led = false },
                    // The number sits in the icon's slot, at the icon's corner (see [BarIcon]), not in Material's own badge slot.
                    icon = { BarIcon(item, place == item, (if (item == Place.MORE) mailCount(counts) else counts[item])?.takeIf { it > 0 }, asLastRead = lastRead[item] == true) },
                    label = { BarLabel(item.label, place == item) },
                    colors = barColors,
                )
            }
        },
    ) {
        // The line's height, so the screen under it ends above it and it never covers a bottom button (second review).
        var lineHeight by remember { mutableStateOf(0.dp) }
        val density = LocalDensity.current
        // What waits on this phone to be sent, and what the server answered to it (core `Outbox`, I6).
        val outbox = OutboxStore.of(LocalContext.current)
        val unreadable = keptUnreadable(outbox)
        val lineShown = line != null || missing != null || accessLine || pageClosed || outbox.waiting.isNotEmpty() || outbox.told.isNotEmpty() || unreadable || DrawnWaiting.count > 0
        // Without the bar for the map, the phone's own buttons at the bottom keep their room.
        Box(Modifier.statusBarsPadding().then(if (MapRoom.pages > 0 && barType == NavigationSuiteType.None) Modifier.navigationBarsPadding() else Modifier)) {
          Box(Modifier.padding(bottom = if (lineShown) lineHeight else 0.dp)) {
            val more = @Composable { androidx.compose.runtime.key(openTaps) {
                MoreScreen(
                    state, tools, tool, { openFromMore(it) }, alertActions, onAddSample, onAutomaticOutdoor, onForcedOutdoor, onTextSize, sign,
                    testState, unreadMail = mailCount(counts),
                    mail = { leave ->
                        val server = state.mail
                        if (server != null) ServerMailScreen(server, settings, asked = jump?.id, onOpened = { asked = null }, onLeave = leave, maxSide = settings.photoMaxSidePx * 2)
                        else MadeUp(madeUp) { TestParts.Mail(open = jump?.id, onOpened = { asked = null }, onCount = { counts[Place.MORE] = it }, onLeave = leave, settings = settings) }
                    },
                    settings = settings, onSettings = changeSettings, onSignOut = onSignOut, onSettingsStale = onSettingsStale,
                    teamRecords = teamRecords, facesFrom = facesFrom, openFaces = { open(Tool.FACES, from = Tool.TEAM) }, madeUp = madeUp, incident = incident, decide = decide, act = act, keys = keys,
                    toInbox = if (Place.INBOX in places) ({ open(null); go(Place.INBOX) }) else null,
                    adminGroup = consoleGroup, onAdminGroup = { consoleGroup = it }, onAdminJob = { job, about -> openFromMore(job, about) }, refresh = inboxChanged,
                )
            } }
            val onLead = { lead: Lead ->
                when (lead) {
                    Lead.INBOX -> { fromCockpit = true; go(Place.INBOX) }
                    Lead.CHAT -> { fromCockpit = true; go(Place.CHAT) }
                    Lead.MAIL -> open(Tool.MAIL)
                    Lead.MY_ATTENDANCE -> open(Tool.ATTENDANCE)
                    Lead.MY_TEAM -> open(Tool.TEAM)
                    Lead.TEAM_RECORDS -> open(Tool.TEAM, records = true)
                    Lead.FACES -> open(Tool.FACES)
                    Lead.TASKS -> { fromCockpit = true; go(Place.TASKS) }
                    Lead.PRESENCE -> open(Tool.PRESENCE)
                    Lead.NUMBER -> open(Tool.NUMBER)
                    Lead.EXCEPTIONS -> open(Tool.EXCEPTIONS)
                    Lead.ZONES -> open(Tool.ZONES)
                    Lead.FACE_CHECKS -> open(Tool.FACE_CHECKS)
                    Lead.READ_RECORD -> open(Tool.READ_RECORD)
                }
            }
            // Cockpit's account button: More's own list, where signing out and This phone are.
            val toMore = { go(Place.MORE); open(null); fromCockpit = false }
            // Cockpit's QR button: "Sign in on a computer", drawn over Cockpit like a card's screen, where the route is offered.
            val toComputer = if (Tool.COMPUTER in tools) ({ open(Tool.COMPUTER) }) else null
            val computerNote = computerWhy ?: COMPUTER_LATER
            val cannotRing = alertLine(state.alerts)
            val listed = cardList
            when (place) {
                // A screen opened from a card is drawn here, so Back returns to Cockpit and the bar stays on it (walk R8).
                Place.COCKPIT -> when {
                    tool != null -> more()
                    // R20: a card's own list, in the app; Back returns to Cockpit.
                    listed != null && state.cockpit != null -> CardListScreen(state.cockpit, listed, state.inbox?.other, decide, onBack = { cardList = null })
                    // Signed in: the attendance cards from the server, nothing made up (walk R3). The vault card and the
                    // tasks card only for a person who has Inbox and Tasks, from the frame's own readings (the bar's numbers).
                    state.attendance != null -> androidx.compose.runtime.key(accessRound) { ServerCockpitScreen(
                        state.attendance, onOpen = onLead, open = leads, figures = state.cockpit,
                        inbox = inboxRead.takeIf { state.inbox != null && inboxShown }, tasks = tasksRead.takeIf { state.tasks != null && tasksShown }?.let { it to settings.tasksCount },
                        faces = (if (facesOffline) Reading<FaceWork>(true, null) else facesRead).takeIf { facesServer != null },
                        onReload = { inboxRead = Reading(); tasksRead = Reading(); facesRead = Reading(); facesOffline = false; reload++ }, person = state.person, onAccount = toMore,
                        onComputer = toComputer, computerNote = computerNote, onList = { cardList = it }, admin = state.adminLists != null,
                        // ponytail: the card lives in Cockpit's own scroll; with the cockpit module off it is not shown (the Alerts screen has the same steps).
                        // P382: one place for both; without alerts the battery card helps nobody, so it waits (it counts only once answered).
                        // P384: the app's own update stands below either.
                        notice = {
                            if (cannotRing != null) AlertLine(cannotRing, state.alerts, alertActions)
                            else if (state.battery == BatteryStep.CARD) BatteryCard(state.alerts, alertActions)
                            state.update?.let { UpdateNoticeCard(it) }
                        },
                    ) }
                    else -> TestParts.Today(open = leads, onOpen = onLead, onAccount = toMore, onComputer = toComputer, computerNote = computerNote)
                }
                Place.TASKS -> {
                    val server = state.tasks
                    if (server != null) ServerTasksScreen(server.first, server.second, sign, settings, onCount = { counts[Place.TASKS] = it; lastRead.remove(Place.TASKS) }, keys = keys,
                        onCountLost = { asLastRead ->
                            if (!asLastRead) { counts.remove(Place.TASKS); lastRead.remove(Place.TASKS) } else if (Place.TASKS in counts) lastRead[Place.TASKS] = true
                        })
                    else MadeUp(madeUp) { TestParts.Tasks(sign, onCount = { counts[Place.TASKS] = it }, settings = settings) }
                }
                Place.INBOX -> {
                    val server = state.inbox
                    if (server != null) ServerInboxScreen(server, decide, jump = jump, onJumped = { asked = null }, count = inboxOrder, alertMarks = alertActions.waitingMarks, noLongerWaiting = alertActions.noLongerWaiting, refresh = inboxChanged,
                        reminders = alertActions.reminders, onCheckIn = if (Tool.ATTENDANCE in tools) ({ go(Place.MORE); open(Tool.ATTENDANCE) }) else null, onSignOut = onSignOut,
                        onPresence = if (Tool.PRESENCE in tools) ({ name -> fromCockpit = false; go(Place.MORE); open(Tool.PRESENCE, about = name) }) else null,
                        onNumber = if (Tool.NUMBER in tools) ({ fromCockpit = false; go(Place.MORE); open(Tool.NUMBER) }) else null,
                        onException = if (Tool.EXCEPTIONS in tools) ({ name -> fromCockpit = false; go(Place.MORE); open(Tool.EXCEPTIONS, about = name) }) else null,
                        onZones = if (Tool.ZONES in tools) ({ fromCockpit = false; go(Place.MORE); open(Tool.ZONES) }) else null,
                        onFaceChecks = if (Tool.FACE_CHECKS in tools) ({ fromCockpit = false; go(Place.MORE); open(Tool.FACE_CHECKS) }) else null,
                        onRecords = if (Tool.READ_RECORD in tools) ({ fromCockpit = false; go(Place.MORE); open(Tool.READ_RECORD) }) else null,
                        faces = facesRead.value.takeIf { facesServer != null && !facesOffline },
                    )
                    else TestParts.Inbox(sign, jump = jump, onJumped = { asked = null }, state = testState, remind = alertActions.remind, onCount = { counts[Place.INBOX] = it }, remindHours = settings.remindHours)
                }
                Place.CHAT -> {
                    val server = state.chat
                    if (server != null) ServerChatScreen(server, sign, settings, asked = jump?.id, onOpened = { asked = null })
                    else MadeUp(madeUp) { TestParts.Chat(open = jump?.id, onOpened = { asked = null }, onCount = { counts[Place.CHAT] = it }, sign = sign, settings = settings) }
                }
                Place.MORE -> more()
            }
          }
            // Something that waits for the person arrived while they are in the app: one line over the bottom of the
            // screen, so nothing under a finger at the top moves (walk F8), and no page over their work.
            Column(Modifier.align(Alignment.BottomCenter).onSizeChanged { lineHeight = with(density) { it.height.toDp() } }) {
                if (line != null) LineBar(line, "Open", { onLine(true) }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
                if (accessLine) LineBar(AccessWatch.UP_TO_DATE, "OK", { accessLine = false }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
                if (pageClosed) LineBar(AccessWatch.PAGE_CLOSED, "OK", { pageClosed = false }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp))
                missing?.let { words -> LineBar(words, "OK", { missing = null }, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp)) }
                OutboxLines(outbox, unreadable = unreadable, opens = { told ->
                    if (told.method == com.example.erp.core.SheetReview.METHOD) ({ fromCockpit = false; go(Place.INBOX) }).takeIf { Place.INBOX in places }
                    else changeTool(told.method, tools)?.let { to -> { fromCockpit = false; go(Place.MORE); open(to, about = told.about); openTaps++ } }
                })
            }
            // The thin line along the top of the bottom bar.
            if (barType != NavigationSuiteType.None && barType != NavigationSuiteType.NavigationRail) Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(Look.LineWidth).background(Look.Line))
        }
    }
}

/** SD22: the screen of a change by [method] that was not made, made without an answer, or could not be checked; null: none offered (a block: a worker without a desk account is not in People). */
internal fun changeTool(method: String?, tools: Collection<Tool>): Tool? = when (method) {
    com.example.erp.core.AdminPhone.ROLE_SET, com.example.erp.core.AdminPhone.USER_ENABLE -> listOf(Tool.PEOPLE)
    com.example.erp.core.AdminLists.LIFT -> listOf(Tool.PHONES)
    com.example.erp.core.AdminPhone.SETTING_SET -> listOf(Tool.ADMIN_SETTINGS)
    com.example.erp.core.AdminPhone.SAVE_SITE, com.example.erp.core.AdminPhone.CREATE_SHIFTS -> listOf(Tool.SITES)
    com.example.erp.core.AdminLists.RECEIVER_ADD, com.example.erp.core.AdminLists.RECEIVER_REMOVE -> listOf(Tool.RECEIVERS)
    com.example.erp.core.Sessions.TABLET_ALLOW -> listOf(Tool.SESSIONS)
    com.example.erp.core.NumberCheck.IN_PERSON -> listOf(Tool.NUMBER)
    else -> emptyList()
}.firstOrNull { it in tools }

/**
 * The bar's text grows with the phone's font size only this far, so the five labels and a number stay on one line.
 * A stated exception to "every text follows the phone's font size": the bar's labels and badge follow the phone's font
 * size up to 1.15 only; the owner, 5 December 2026.
 */
internal const val BAR_FONT_SCALE = 1.15f

/** A part of the bar, with the phone's font size set to [scale] (the bar caps it itself). */
@Composable
private fun BarScale(scale: Float, content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, scale), content = content)
}

private fun Place.filledIcon() = when (this) {
    Place.COCKPIT -> R.drawable.ic_cockpit_filled
    Place.TASKS -> R.drawable.ic_tasks_filled
    Place.INBOX -> R.drawable.ic_inbox_filled
    Place.CHAT -> R.drawable.ic_chat_filled
    Place.MORE -> R.drawable.ic_more
}

/** The selected place: the accent on a pale pill (icon and label); the others muted. The same on the rail. */
@Composable
private fun barItemColors() = NavigationSuiteDefaults.itemColors(
    navigationBarItemColors = NavigationBarItemDefaults.colors(
        selectedIconColor = Look.Accent, selectedTextColor = Look.Accent, indicatorColor = Look.Soft, unselectedIconColor = Look.Muted, unselectedTextColor = Look.Muted,
    ),
    navigationRailItemColors = NavigationRailItemDefaults.colors(
        selectedIconColor = Look.Accent, selectedTextColor = Look.Accent, indicatorColor = Look.Soft, unselectedIconColor = Look.Muted, unselectedTextColor = Look.Muted,
    ),
)

/**
 * A place's icon in the bar: filled when selected, outlined otherwise. Its number ([count]) is a round badge whose
 * centre sits on the icon's top edge, beginning 8 dp inside the icon's right side, so it touches only the icon's
 * corner whatever its width ("99+") and the font size. The number is spoken with its place ("Inbox: 7").
 */
@Composable
private fun BarIcon(item: Place, selected: Boolean, count: Int?, asLastRead: Boolean = false) {
    Box {
        Icon(painterResource(if (selected) item.filledIcon() else item.icon), contentDescription = null, modifier = Modifier.testTag("bar-icon-${item.name}"))
        if (count != null) {
            BarScale(minOf(LocalDensity.current.fontScale, BAR_FONT_SCALE)) {
                // b120: a number as last read (no connection) is never drawn as live: outlined, not filled, in the bar's
                // own colour with muted figures (LookTest: muted on the bar 7:1, the line on the bar 3:1), and said so.
                val lastLook = if (asLastRead) Modifier.border(Look.LineWidth, Look.Line, CircleShape) else Modifier
                Badge(
                    Modifier.align(Alignment.TopEnd)
                        .layout { measurable, _ ->
                            val badge = measurable.measure(Constraints())
                            layout(0, 0) { badge.place(-8.dp.roundToPx(), -badge.height / 2) }
                        }
                        .then(lastLook)
                        .semantics { contentDescription = "${item.label}: $count" + if (asLastRead) ", as last read" else "" },
                    containerColor = if (asLastRead) Look.Nav else BadgeDefaults.containerColor,
                    contentColor = if (asLastRead) Look.Muted else contentColorFor(BadgeDefaults.containerColor),
                ) { Text(if (count > 99) "99+" else "$count") }
            }
        }
    }
}

/**
 * A place's name in the bar: always one line, bold when selected. It follows the phone's font size up to
 * [BAR_FONT_SCALE] where the bar has the room, and on a narrow bar shrinks to fit, never below 15 at the usual font
 * size; only then is it cut.
 */
@Composable
private fun BarLabel(label: String, selected: Boolean) {
    val grow = minOf(LocalDensity.current.fontScale, BAR_FONT_SCALE)
    BarScale(1f) {
        val style = MaterialTheme.typography.labelMedium
        Text(
            label, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis, fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
            style = style, autoSize = TextAutoSize.StepBased(minFontSize = 15.sp, maxFontSize = maxOf(15f, style.fontSize.value * grow).sp, stepSize = 0.5.sp),
        )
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
    onTextSize: (TextSize) -> Unit,
    sign: (what: String, done: (Boolean, String?) -> Unit) -> Unit,
    testState: Any,
    unreadMail: Int,
    mail: @Composable (leave: () -> Unit) -> Unit,
    settings: AppSettings,
    onSettings: (AppSettings) -> Unit,
    onSignOut: (() -> Unit)?,
    onSettingsStale: () -> Unit = {},
    teamRecords: Boolean = false,
    facesFrom: Tool? = null,
    openFaces: () -> Unit = {},
    /** Someone is signed in: the stand-in screens say they are made up (walk R3). */
    madeUp: Boolean = false,
    incident: String? = null,
    decide: (what: String, done: (Boolean, String?) -> Unit) -> Unit = sign,
    /** b109: [decide] for the signed steps that are not approvals (sign out other devices, phones, zones, number check). */
    act: (what: String, done: (Boolean, String?) -> Unit) -> Unit = decide,
    /** b97: the app key's questions (the signed check-in, a save kept to send later); null: none here. */
    keys: KeyQuestions? = null,
    /** R29: HR's area leads to Inbox, where HR's approvals are; null where this person has no Inbox. */
    toInbox: (() -> Unit)? = null,
    /** The group open on the admin's start page, kept by the frame while one of its jobs is open. */
    adminGroup: com.example.erp.core.AdminGroup? = null,
    onAdminGroup: (com.example.erp.core.AdminGroup?) -> Unit = {},
    /** A job opened from the admin's start page, and the one thing it is about (the site of the oldest waiting zone); null: its list. */
    onAdminJob: (Tool, String?) -> Unit = { job, _ -> onTool(job) },
    /** Goes up when something new may wait ([AppFrame]'s `inboxChanged`): the admin's start page reads its lists again. */
    refresh: Int = 0,
) {
    // AD0: how many requests wait, read from the server's own list each time More is shown; unreadable: no count. R16
    // (b104): the same one read decides whether someone outside the admin, a PM and HR (a line manager) sees the row.
    val accessItems = if (tool == null && Tool.ACCESS in shown) state.accessRequests?.let { server ->
        androidx.compose.runtime.produceState<Int?>(null, server) {
            value = (kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { server.pending() } as? com.example.erp.core.Part.Shown)?.value?.size
        }.value
    } else null
    val accessCount = accessItems?.let(com.example.erp.core.SignupChecks::waitingWords)
    val accessShown = state.accessAlways || (accessItems ?: 0) > 0
    if (tool == null) CockpitType {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("More", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                PhoneReports.ReportingNote()
                for (group in Group.entries) {
                    // Faces of the team is listed for HR and the admin only; others reach it from My team (walk F1).
                    val items = shown.filter { it.group == group && (it != Tool.FACES || state.faceEverywhere) && (it != Tool.ACCESS || accessShown) }
                    if (items.isEmpty()) continue
                    // The delta of 5 Dec: one card per group, its rows divided by a hairline; headings in words, never in capitals.
                    Text(group.title, Modifier.padding(top = 8.dp).semantics { heading() }, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold, color = Look.Ink)
                    GroupCard(rows = items.map { item ->
                        {
                            // More shows the unread mail (owner, 29 Nov), as words, never as a bare number.
                            val text = if (item == Tool.MAIL && unreadMail > 0) "$unreadMail unread. ${item.text}" else item.text
                            GroupRow(item.icon, item.title, text, count = if (item == Tool.ACCESS) accessCount else null) { onTool(item) }
                        }
                    })
                }
            }
        }
    }
    if (tool == null) return
    BackHandler { onTool(if (tool == Tool.FACES) facesFrom else null) }
    // Mail and HR bring their own way back on each of their views; the others get the one bar.
    if (tool == Tool.MAIL) {
        mail { onTool(null) }
        return
    }
    if (tool == Tool.HR) {
        val server = state.hr
        if (server != null) ServerHrScreen(server, onLeave = { onTool(null) }, settings = settings, sign = sign)
        else MadeUp(madeUp) { TestParts.Hr(sign, onLeave = { onTool(null) }, settings = settings) }
        return
    }
    if (tool == Tool.PRESENCE) {
        state.presence?.let { PresenceScreen(it, decide, onLeave = { onTool(null) }, open = incident) }
        return
    }
    if (tool == Tool.FACE_CHECKS) {
        state.faceChecks?.let { FaceChecksScreen(it, decide, onLeave = { onTool(null) }, approveOnPhone = settings.faceApproveOnPhone, onSwitchedOff = onSettingsStale) }
        return
    }
    if (tool == Tool.SESSIONS) {
        state.sessions?.let { SessionsScreen(it, act, admin = state.sessionsAdmin, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.ADMIN_HOME) {
        state.adminLists?.let { AdminConsoleScreen(shown, adminQueues(state), it, act, state.settingsVersion, adminGroup, onAdminGroup, onAdminJob, onLeave = { onTool(null) }, refresh = refresh) }
        return
    }
    if (tool == Tool.ACCESS) {
        state.accessRequests?.let { AccessRequestsScreen(it, decide, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.PHONES) {
        state.adminLists?.let { PhonesScreen(it, act, onLeave = { onTool(null) }, open = incident) }
        return
    }
    if (tool == Tool.RECEIVERS) {
        state.adminLists?.let { ReceiversScreen(it, act, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.PEOPLE) {
        state.adminLists?.let { PeopleScreen(it, act, onLeave = { onTool(null) }, open = incident) }
        return
    }
    if (tool == Tool.ADMIN_SETTINGS) {
        state.adminLists?.let { AdminSettingsScreen(it, act, onLeave = { onTool(null) }, settingsVersion = state.settingsVersion, open = incident) }
        return
    }
    if (tool == Tool.COMPUTER_CHANGE) {
        state.adminLists?.let { server ->
            ComputerChangeScreen(server, act, onLeave = { onTool(null) }, onSessions = if (Tool.SESSIONS in shown) ({ onTool(Tool.SESSIONS) }) else null) { onRead ->
                QrScanner(onRead, takes = { com.example.erp.core.ComputerChanges.id(it) != null }, notTaken = com.example.erp.core.ComputerChanges.NOT_A_CHANGE)
            }
        }
        return
    }
    if (tool == Tool.SITES) {
        state.adminLists?.let { SiteSetupScreen(it, act, onLeave = { onTool(null) }, first = incident) }
        return
    }
    if (tool == Tool.ZONES) {
        state.zones?.let { ZonesScreen(it, rememberPhoneSenses().place, act, onLeave = { onTool(null) }, walk = state.walk, open = incident) }
        return
    }
    if (tool == Tool.WALK) {
        state.walk?.let { WalkInvitesScreen(it, rememberPhoneSenses().place, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.TEAMS) {
        state.teams?.let { TeamsScreen(it, sign, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.EXCEPTIONS) {
        state.exceptions?.let { ExceptionsScreen(it, decide, onLeave = { onTool(null) }, open = incident) }
        return
    }
    if (tool == Tool.HR_PEOPLE) {
        state.hrPeople?.let { HrPeopleScreen(it, onLeave = { onTool(null) }, onInbox = toInbox, onExceptions = if (Tool.EXCEPTIONS in shown) ({ onTool(Tool.EXCEPTIONS) }) else null, sign = act) }
        return
    }
    if (tool == Tool.READ_RECORD) {
        state.personalRecords?.let { PersonalRecordsScreen(it, act, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.MAILBOXES) {
        state.mailboxAccess?.let { MailboxesScreen(it, act, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.INSTALLED) {
        state.installed?.let { InstalledScreen(it, act, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.NUMBER) {
        state.numberCheck?.let { NumberCheckScreen(it, act, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.RECEIVER) {
        state.receiver?.let { ReceiverScreen(it, onLeave = { onTool(null) }) }
        return
    }
    if (tool == Tool.FILES) {
        state.files?.let { FilesScreen(it, onLeave = { onTool(null) }, maxSide = settings.photoMaxSidePx * 2) }
        return
    }
    if (tool == Tool.ATTENDANCE) {
        val server = state.attendance
        // b120: a phone without the sign-in key is led to This phone (its key row and Sign out).
        if (server != null) ServerAttendanceScreen(server, sign, onLeave = { onTool(null) }, settings = settings, keys = keys, onPhone = { onTool(Tool.PHONE) }.takeIf { Tool.PHONE in shown })
        else TestParts.Attendance(sign, onLeave = { onTool(null) }, settings = settings)
        return
    }
    if (tool == Tool.FACE_TEST) {
        TestParts.FaceTest(onBack = { onTool(null) })
        return
    }
    if (tool == Tool.TEAM) {
        val server = state.attendance
        // Face marking only for whom the roles allow it, with the face files (rule 5; a test build without sign-in: all).
        val faces = rememberTeamFaces(teamFacesAllowed(state))
        if (server != null) ServerTeamScreen(server, sign, onLeave = { onTool(null) }, faces, openFaces, teamRecords) else TestParts.Team(sign, onLeave = { onTool(null) }, openFaces, teamRecords)
        return
    }
    if (tool == Tool.FACES) {
        FacesScreen(state.attendance, state.faceEverywhere, onLeave = { onTool(facesFrom) })
        return
    }
    if (tool == Tool.FACE_PHONE) {
        TestParts.FacePhone(onBack = { onTool(null) })
        return
    }
    Column(Modifier.fillMaxSize()) {
        TopBar(Modifier.padding(horizontal = 8.dp), onBack = { onTool(null) })
        Box(Modifier.weight(1f)) {
            when (tool) {
                Tool.MAIL -> Unit // drawn above
                Tool.READ_RECORD -> Unit // drawn above
                Tool.MAILBOXES -> Unit // drawn above
                Tool.INSTALLED -> Unit // drawn above
                Tool.HR, Tool.PRESENCE, Tool.FACE_CHECKS, Tool.SESSIONS, Tool.NUMBER, Tool.RECEIVER, Tool.FILES, Tool.ADMIN_HOME, Tool.ACCESS, Tool.PHONES, Tool.RECEIVERS, Tool.PEOPLE, Tool.ADMIN_SETTINGS, Tool.COMPUTER_CHANGE, Tool.SITES, Tool.ZONES, Tool.WALK, Tool.EXCEPTIONS, Tool.HR_PEOPLE, Tool.TEAMS, Tool.ATTENDANCE, Tool.TEAM, Tool.FACES, Tool.FACE_TEST, Tool.FACE_PHONE -> Unit // drawn above
                Tool.TRACE -> TraceScreen(state.traces, showValues = state.testBuild, onAddSample = if (state.testBuild) onAddSample else null)
                Tool.PHONE -> PhoneScreen(state.phone, state.model, state.version, state.signedIn, state.newerServer, onSignOut, state.updateNotice, if (state.markByFace) ({ com.example.erp.face.FaceWorkCard() }) else null, holdsKey = state.holdsKey, companyNetwork = state.companyNetwork, join = state.joinNetwork, background = { BackgroundRunning(state.alerts, alertActions) }, fence = { com.example.erp.app.fence.FenceCard() }, update = state.update)
                Tool.LICENCES -> LicencesScreen()
                Tool.COMPUTER -> ComputerScreen(state.signInScope)
                Tool.WELCOME -> TestParts.Welcome()
                // "It is in Inbox" only while Inbox is the stand-in that has it (walk R14).
                Tool.DELEGATION -> MadeUp(madeUp) { TestParts.Delegation(testState, sign, realInbox = state.inbox != null) }
                Tool.ALERTS -> AlertsScreen(state.alerts, state.testBuild, alertActions, settings.remindHours)
                Tool.SETTINGS -> TestParts.Settings(settings, state.settingProblems, onSettings)
                Tool.INVITE -> TestParts.Invite(state.invite)
                Tool.DISPLAY -> DisplayScreen(
                    state.palette,
                    hasLightSensor = state.hasLightSensor,
                    automatic = state.automaticOutdoor,
                    forced = state.forcedOutdoor,
                    lux = if (state.testBuild) state.lux else null,
                    onAutomatic = onAutomaticOutdoor,
                    onForced = onForcedOutdoor,
                    textSize = state.textSize,
                    onTextSize = onTextSize,
                )
            }
        }
    }
}
