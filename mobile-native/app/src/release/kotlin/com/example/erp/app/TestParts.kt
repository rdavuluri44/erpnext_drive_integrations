package com.example.erp.app

import androidx.compose.runtime.Composable
import com.example.erp.core.AppSettings
import com.example.erp.core.Lead
import com.example.erp.core.Trace
import com.example.erp.core.Tracer
import java.time.LocalDateTime

/**
 * The real build's side of [TestParts] (src/release): no stand-ins, no made-up data, no face trial page. Every place
 * and tool that would draw one is test-build-only, so these are never reached; they draw nothing if they were.
 */
object TestParts {
    /** A real build signs in only with the app's own key (P82): no browser sign-in. */
    const val browserSignIn = false

    /** b102: a real build makes its key only from its own approved sign-up request, never from an administrator's invitation. */
    const val invitations = false

    /** b122: no key check line in a real build. */
    const val keyChecks = false

    val serverSettings: Map<String, Any?> get() = emptyMap()

    @Composable
    fun rememberState(): Any = Unit

    fun counts(now: LocalDateTime, tasksCount: List<String>): Map<Place, Int> = emptyMap()

    fun forgetDrafts() = Unit

    fun sampleTraces(tracer: Tracer): Trace? = null

    @Composable
    fun Today(open: Set<Lead>, onOpen: (Lead) -> Unit, onAccount: () -> Unit, onComputer: (() -> Unit)?, computerNote: String) = Unit

    @Composable
    fun Tasks(sign: (String, (Boolean, String?) -> Unit) -> Unit, onCount: (Int) -> Unit, settings: AppSettings) = Unit

    @Composable
    fun Inbox(sign: (String, (Boolean, String?) -> Unit) -> Unit, jump: InboxJump?, onJumped: () -> Unit, state: Any, remind: () -> Boolean, onCount: (Int) -> Unit, remindHours: Int) = Unit

    @Composable
    fun Chat(open: String?, onOpened: () -> Unit, onCount: (Int) -> Unit, sign: (String, (Boolean, String?) -> Unit) -> Unit, settings: AppSettings) = Unit

    @Composable
    fun Mail(open: String?, onOpened: () -> Unit, onCount: (Int) -> Unit, onLeave: () -> Unit, settings: AppSettings) = Unit

    @Composable
    fun Hr(sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, settings: AppSettings) = Unit

    @Composable
    fun Attendance(sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, settings: AppSettings) = Unit

    @Composable
    fun Team(sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, openFaces: () -> Unit, records: Boolean) = Unit

    @Composable
    fun FacePhone(onBack: () -> Unit) = Unit

    @Composable
    fun Welcome() = Unit

    @Composable
    fun Delegation(state: Any, sign: (String, (Boolean, String?) -> Unit) -> Unit, realInbox: Boolean = false) = Unit

    @Composable
    fun Settings(settings: AppSettings, problems: List<String>, onSettings: (AppSettings) -> Unit) = Unit

    @Composable
    fun FaceTest(onBack: () -> Unit) = Unit

    @Composable
    fun Invite(here: InviteHere?) = Unit

    @Composable
    fun AlertSignals(actions: AlertActions, remind: String, remindHours: Int) = Unit
}
