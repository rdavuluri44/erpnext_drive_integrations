package com.example.erp.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import com.example.erp.core.AppSettings
import com.example.erp.core.Lead
import com.example.erp.core.Point
import com.example.erp.core.Trace
import com.example.erp.core.Tracer
import java.time.LocalDateTime
import java.util.UUID

/**
 * Test builds only (src/debug): the stand-ins with made-up data, the face trial page and the sample traces. A real
 * build has its own TestParts (src/release) that draws and holds nothing, so none of this is inside a release APK
 * (production plan, piece 1). The places and tools that use it are test-build-only as well.
 */
object TestParts {
    /** Test builds keep the sign-in in the phone's browser beside the app's own (P82), for a session made the old way (cleanup list). */
    const val browserSignIn = true

    /** b102: test builds also make the sign-in key from an administrator's first-enrolment invitation (cleanup list). */
    const val invitations = true

    /** b122: a refused enrolment key logs the phone's own check of it (KeyFlow.keyCheck; lengths and true/false only; cleanup list). */
    const val keyChecks = true

    /** The settings a test build starts from when no server sent any. */
    val serverSettings: Map<String, Any?> get() = STAND_IN_SERVER

    /** What the stand-ins share while the app is open (the delegations). */
    @Composable
    fun rememberState(): Any = androidx.compose.runtime.remember { DelegationStandIn() }

    /** The made-up numbers on the bar. */
    fun counts(now: LocalDateTime, tasksCount: List<String>): Map<Place, Int> = mapOf(
        Place.TASKS to standInTasksWaiting(now, tasksCount), Place.INBOX to standInWaiting(now),
        Place.CHAT to standInUnreadChats(now), Place.MORE to standInUnreadMails(now),
    )

    fun forgetDrafts() {
        forgetHrDraft()
        forgetTaskDraft()
        forgetStandInAttendanceDrafts()
    }

    fun sampleTraces(tracer: Tracer): Trace? = madeUpTraces(tracer)

    @Composable
    fun Today(open: Set<Lead>, onOpen: (Lead) -> Unit, onAccount: () -> Unit, onComputer: (() -> Unit)?, computerNote: String) =
        TodayPreviewScreen(open = open, onOpen = onOpen, onAccount = onAccount, onComputer = onComputer, computerNote = computerNote)

    @Composable
    fun Tasks(sign: (String, (Boolean, String?) -> Unit) -> Unit, onCount: (Int) -> Unit, settings: AppSettings) =
        TasksPreviewScreen(sign, onCount = onCount, settings = settings)

    @Composable
    fun Inbox(sign: (String, (Boolean, String?) -> Unit) -> Unit, jump: InboxJump?, onJumped: () -> Unit, state: Any, remind: () -> Boolean, onCount: (Int) -> Unit, remindHours: Int) =
        InboxPreviewScreen(sign, jump = jump, onJumped = onJumped, standIn = state as DelegationStandIn, remind = remind, onCount = onCount, remindHours = remindHours)

    @Composable
    fun Chat(open: String?, onOpened: () -> Unit, onCount: (Int) -> Unit, sign: (String, (Boolean, String?) -> Unit) -> Unit, settings: AppSettings) =
        ChatPreviewScreen(open = open, onOpened = onOpened, onCount = onCount, sign = sign, settings = settings)

    @Composable
    fun Mail(open: String?, onOpened: () -> Unit, onCount: (Int) -> Unit, onLeave: () -> Unit, settings: AppSettings) =
        MailPreviewScreen(open = open, onOpened = onOpened, onCount = onCount, onLeave = onLeave, settings = settings)

    @Composable
    fun Hr(sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, settings: AppSettings) =
        HrPreviewScreen(sign, onLeave = onLeave, settings = settings)

    @Composable
    fun Attendance(sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, settings: AppSettings) =
        AttendancePreviewScreen(sign, onLeave = onLeave, settings = settings, camera = true)

    @Composable
    fun Team(sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, openFaces: () -> Unit, records: Boolean) =
        TeamPreviewScreen(sign, onLeave = onLeave, camera = true, openFaces = openFaces, records = records)

    /** The face registration kept on this phone only (test mode), for the stand-in's workers: More, "Face test (this phone only)" (walk F1). */
    @Composable
    fun FacePhone(onBack: () -> Unit) = StandInFaceTest(onBack)

    @Composable
    fun Welcome() = WelcomePreviewScreen()

    @Composable
    fun Delegation(state: Any, sign: (String, (Boolean, String?) -> Unit) -> Unit, realInbox: Boolean = false) = DelegationPreviewScreen(state as DelegationStandIn, sign, realInbox = realInbox)

    @Composable
    fun Settings(settings: AppSettings, problems: List<String>, onSettings: (AppSettings) -> Unit) = SettingsPreviewScreen(settings, problems, onSettings)

    @Composable
    fun FaceTest(onBack: () -> Unit) = com.example.erp.face.FaceTestPage(onBack = onBack)

    /** b102: More → Test builds only → "Make my key from an invitation"; null: nothing to make a key with (screen tests). */
    @Composable
    fun Invite(here: InviteHere?) = InvitedKeyScreen(here)

    /** The test signals on the Alerts screen (they name things of the made-up Inbox). */
    @Composable
    fun AlertSignals(actions: AlertActions, remind: String, remindHours: Int) {
        Eyebrow("Test signals (test builds)")
        Text("Each arrives after about $TEST_WAIT_SECONDS seconds (the phone may take up to a minute), also when the app is closed.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        Text("While the app is open and unlocked, an approval shows a line at the top instead of the full page, and chat and mail make no banner. Leave the app or lock the phone to see the alert itself.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        Text("In test builds \"$remind\" comes back after ${if (remindHours == 1) "1 minute" else "$remindHours minutes"}. The two approvals below name things of the made-up Inbox, so Approve and Reject on the alert open them.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        // The owner's shapes of 28 November 2026: a kind, the server's mark, and a short code for the sort of thing.
        fun approval(about: String, mark: String) = mapOf("v" to "2", "kind" to "approval", "needs" to "decide", "mark" to mark, "about" to about)
        fun remove(mark: String) = mapOf("v" to "2", "kind" to "remove", "mark" to mark)
        OutlineButton("Signal: an approval", { actions.signal(approval("payment", STAND_IN_PAYMENT)) })
        OutlineButton("Signal: a second approval", { actions.signal(approval("leave", STAND_IN_LEAVE)) })
        OutlineButton("Signal: reminder, 3 waiting, 8 hours", { actions.signal(mapOf("kind" to "reminder", "count" to "3", "oldest_hours" to "8")) })
        OutlineButton("Signal: the second approval was decided", { actions.signal(remove(STAND_IN_LEAVE)) })
        OutlineButton("Signal: the first approval was decided", { actions.signal(remove(STAND_IN_PAYMENT)) })
        OutlineButton("Signal: rejected", { actions.signal(mapOf("v" to "2", "kind" to "returned", "needs" to "decide", "mark" to "000000000000000000000000000000c3")) })
        OutlineButton("Signal: a task given to me", { actions.signal(mapOf("v" to "2", "kind" to "given", "needs" to "work", "sound" to "normal", "mark" to "000000000000000000000000000000e5", "about" to "task")) })
        OutlineButton("Signal: the task was done", { actions.signal(remove("000000000000000000000000000000e5")) })
        OutlineButton("Signal: a chat message to me", { actions.signal(mapOf("kind" to "message", "room" to "direct-Project manager")) })
        OutlineButton("Signal: a message in a team room", { actions.signal(mapOf("kind" to "message", "room" to "site-a-engineers", "prio" to "normal")) })
        OutlineButton("Signal: the chats were read elsewhere", { actions.signal(mapOf("kind" to "read", "what" to "chat")) })
        OutlineButton("Signal: mail", { actions.signal(mapOf("kind" to "mail", "mail" to "t4")) })
        OutlineButton("Signal: the mail was read elsewhere", { actions.signal(mapOf("kind" to "read", "what" to "mail")) })
        OutlineButton("Signal: with a name and an amount in it", { actions.signal(mapOf("v" to "2", "kind" to "approval", "mark" to "000000000000000000000000000000d4", "about" to "Pay A. Example 1,50,000.00", "title" to "Pay A. Example 1,50,000.00", "body" to "Pay A. Example 1,50,000.00")) })
        OutlineButton("Remove every alert now", actions.removeAll, danger = true)
    }
}

/** One failed and one complete made-up trace. Used by the test-build button and by the screen tests. */
internal fun madeUpTraces(tracer: Tracer): Trace? {
    val bad = UUID.randomUUID().toString()
    tracer.start(bad, "Sample: check-out refused")
    listOf(Point.SCREEN, Point.PHONE_STORE, Point.GATEWAY).forEach { tracer.mark(bad, it, true) }
    tracer.mark(bad, Point.NETWORK, true, tookMs = 420)
    tracer.mark(bad, Point.SERVER, false, "refused by a rule of the company system (417)", detail = "sample values: distance_m=180, radius_m=100")
    val good = UUID.randomUUID().toString()
    tracer.start(good, "Sample: check-in saved")
    listOf(Point.SCREEN, Point.PHONE_STORE, Point.NETWORK, Point.GATEWAY, Point.SERVER).forEach { tracer.mark(good, it, true) }
    return tracer.mark(good, Point.READ_BACK, true, "matches")
}
