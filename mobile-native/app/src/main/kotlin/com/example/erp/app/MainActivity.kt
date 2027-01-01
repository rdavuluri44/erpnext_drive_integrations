package com.example.erp.app

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.graphics.Color as AndroidColor
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.view.WindowManager
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.core.app.ActivityCompat
import androidx.core.content.edit
import androidx.core.net.toUri
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.example.erp.core.Spread
import com.example.erp.core.Access
import com.example.erp.core.ChatConnect
import com.example.erp.core.ChatGate
import com.example.erp.core.MailGate
import com.example.erp.core.AlertAction
import com.example.erp.core.Door
import com.example.erp.core.Grant
import com.example.erp.core.KeyLoss
import com.example.erp.core.KeyState
import com.example.erp.core.LockRules
import com.example.erp.core.Maker
import com.example.erp.core.OutdoorSwitch
import com.example.erp.core.Palettes
import com.example.erp.core.SignIn
import com.example.erp.core.Slot
import com.example.erp.core.StartAgain
import com.example.erp.core.StartTimer
import com.example.erp.core.StartWait
import com.example.erp.core.Trace
import com.example.erp.core.Tracer
import com.example.erp.core.Welcome
import com.example.erp.core.signedOut
import java.time.LocalDateTime
import kotlin.concurrent.thread
import kotlinx.coroutines.launch

/** b77: a decision's fingerprint question failed to open (it threw before it answered); nothing was signed or sent. */
internal const val FINGERPRINT_NOT_OPENED = "The fingerprint question did not open. Nothing was sent. Try again."

/**
 * b77: one fingerprint question, answered exactly once. [open] starts it, hands its answer to the callback and gives
 * back how to close it. Only the first answer reaches [done]. A throw before any answer means the question did not
 * open: [done] gets [notOpened] and a later answer is dropped; a throw after the answer, or while [erasing] says the
 * lock is erasing its key, is passed on unchanged. Gives back how to close the question: [done] then gets [closed]
 * at once (so nothing stays waiting even if the phone never answers), and the phone's later answer is dropped.
 */
internal fun <T> askOnce(open: ((T) -> Unit) -> () -> Unit, notOpened: T, closed: T, erasing: () -> Boolean, done: (T) -> Unit): () -> Unit {
    val answered = java.util.concurrent.atomic.AtomicBoolean(false)
    val close = try {
        open { result -> if (answered.compareAndSet(false, true)) done(result) }
    } catch (e: RuntimeException) {
        if (erasing() || !answered.compareAndSet(false, true)) throw e
        done(notOpened)
        return {}
    }
    return {
        if (answered.compareAndSet(false, true)) {
            runCatching(close) // the phone's question may already be gone
            done(closed)
        }
    }
}

/**
 * b77: how to close the decision question that is open now (a no-op when none is). A page that asked and goes away
 * calls [close], so the app's "a question is open" never stays set for the rest of its life. Main thread only.
 */
internal object FingerprintQuestion {
    var close: () -> Unit = {}

    /** For a page's DisposableEffect: [mine] is whether that page's own question is the open one. */
    fun left(mine: Boolean) {
        if (mine) close()
    }
}

/** What the lock screen shows: read from the phone each time the app comes into sight and after every touch. */
private class LockView(val key: KeyState, val loss: KeyLoss?, val misses: Int, val phone: PhoneCheck, val trouble: String? = null, val oldKey: Boolean = false, val silent: Boolean = false, val offered: Boolean = false)

// FragmentActivity: the fingerprint question of the AndroidX library needs it.
class MainActivity : FragmentActivity() {
    /** Who is signed in, for the whole app: a sign-in in the browser outlives this screen. */
    private val account by lazy { Account.of(this) }

    /** b34: the screens' reads, with the copies kept for reading offline (core OfflineCopies; only inside OfflineReads.read). */
    private val copies by lazy { KeptCopies.of(this, account) }
    private val keptReader by lazy { copies.around(account.reader) }

    /** Attendance through the signed-in connection; offered only while someone is signed in. */
    private val serverAttendance by lazy { ServerAttendance(keptReader, account.transport, account.tracer, withdrawFace = { faceOrder(applicationContext) }, kept = account::keptStart, picture = account::picture) }

    /** Inbox through the signed-in connection; offered only while someone is signed in. */
    // R11: an approval's attachments come through the same file lane as Drive's.
    private val serverInbox by lazy {
        ServerInbox(keptReader, account.transport, account.tracer, { method, args, part, size, progress, seen -> account.fetch(method, args, part, size, progress, seen = seen) }, picture = account::picture, contract = { (account.door as? Door.In)?.contract }) { (account.door as? Door.In)?.person?.user }
    }

    /** My HR (leave asked and cancelled online, R1) and Cockpit's figures through the signed-in connection; offered only while someone is signed in. */
    private val serverHr by lazy {
        ServerHr(
            keptReader, account.transport, account.tracer, outbox, lateDays = { SettingsInUse.now.lateSaveMaxDays },
            loadDraft = { Safe(this).read(ServerHr.DRAFT) },
            saveDraft = { text -> if (text == null) true.also { Safe(this).remove(ServerHr.DRAFT) } else account.whileIn { Safe(this).put(ServerHr.DRAFT, text) } },
        )
    }
    private val serverPresence by lazy { ServerPresence(account.reader, account.transport, account.tracer) }
    private val serverExceptions by lazy { ServerExceptions(account.reader, account.transport, account.tracer, picture = account::picture,
        cancelledDays = { com.example.erp.core.ApprovedDays.server((account.door as? Door.In)?.contract) }) }
    // A3, TR7: a team request without an answer is kept in the outbox (C58) and sent by itself.
    private val serverTeams by lazy { ServerTeams(account.reader, account.transport, account.tracer, keep = { outbox.keep(it) }, me = { outbox.user() }, keptId = { outbox.idOf(it) }) }
    private val serverFaceChecks by lazy { ServerFaceChecks(account.reader, account.transport, account.tracer, picture = account::picture) }
    /** The kill switch (P183) through the signed-in connection; offered only while someone is signed in. */
    private val serverSessions by lazy { ServerSessions(keptReader, account.transport, account.tracer) }
    /** The mobile number check (P184): the messaging app opens with the text ready; the app never sends an SMS itself. */
    private val serverNumberCheck by lazy { ServerNumberCheck(account.reader, account.transport, account.tracer, openSms = ::openSms) }
    /** S6 (b88): the receiver key, its signed check-ins and hand-overs, one for the whole app. */
    private val serverReceiver by lazy { ServerReceiver.of(this) }
    /** AD5, AD6: the admin's Phones and Number-check receivers; the test message opens the messaging app like the number check. */
    private val serverZones by lazy { ServerZones(account.reader, account.transport, account.tracer, isAdmin = { (account.door as? Door.In)?.facts?.manager == true }) }
    /** b91: the site walk; the one walk kept sealed in the safe, signed by the app key (one fingerprint, BOUNDARY). */
    private val serverWalk by lazy {
        ServerWalk(
            account.reader, account.transport, account.tracer, user = { (account.door as? Door.In)?.person?.user },
            grants = { account.granted.filterIsInstance<Grant.SiteBoundary>() },
            load = { Safe(this).read(ServerWalk.KEPT) },
            save = { text ->
                if (text == null) true.also { Safe(this).remove(ServerWalk.KEPT) } else account.whileIn { Safe(this).put(ServerWalk.KEPT, text) }
            },
            sign = { activity, signed, done ->
                if (activity == null) done(KeyOutcome.Trouble("This screen cannot ask for the fingerprint."))
                // b97: through the one guard, as every other question (one at a time, answered once).
                else keySigned(SIGN_WALK, null, AppKey.Purpose.BOUNDARY, signed, plainIfNoKey = false) { o, r -> done(keyOutcome(o, r)) }
            },
            // b144: the fence drawn on the map, signed by the same key with its own question.
            signDrawn = { activity, signed, done ->
                if (activity == null) done(KeyOutcome.Trouble("This screen cannot ask for the fingerprint."))
                else keySigned(SIGN_DRAWN, null, AppKey.Purpose.DRAWN_ZONE, signed, plainIfNoKey = false) { o, r -> done(keyOutcome(o, r)) }
            },
            // #225: one fingerprint for a new zone and its approval; the question shows all that is approved.
            signApproval = { activity, drawn, what, signed, done ->
                if (activity == null) done(KeyOutcome.Trouble("This screen cannot ask for the fingerprint."))
                else keySigned(SIGN_APPROVE, what, if (drawn) AppKey.Purpose.DRAWN_ZONE_APPROVE else AppKey.Purpose.BOUNDARY_APPROVE, signed, plainIfNoKey = false) { o, r -> done(keyOutcome(o, r)) }
            },
            clockOffsetS = { outbox.clockOffsetS },
            loadDrawn = { Safe(this).get(ServerWalk.DRAWN) },
            saveDrawn = { text ->
                if (text == null) true.also { Safe(this).remove(ServerWalk.DRAWN) } else account.whileIn { Safe(this).put(ServerWalk.DRAWN, text) }
            },
            drawnStored = { Safe(this).sealed(ServerWalk.DRAWN) != null },
            sessionOpen = { Session.isOpen },
            siteMaps = ServerSiteMaps(account.reader, { m, a, part, size -> account.fetch(m, a, part, size, {}) }, ServerSiteMaps.dir(this), { use -> Session.withKey { use(it) } }),
            // P298: one pass's sender stays with the sign-in it began under; the kept fences are under the wipe's own lock.
            drawnWriter = { account.signedInAs()?.let { (made, _) -> account.transportFor(made) } },
            drawnLock = account,
        )
    }
    private val serverAdminLists by lazy { ServerAdminLists(account.reader, account.transport, account.tracer, openSms = ::openSms, user = { (account.door as? Door.In)?.person?.user }) }
    /**
     * Chat (P1b): the library's client and its sign-in round, on the chat server built in. [chatVersion] moves when a
     * chat sign-in's return was used, so the Chat place starts chat again.
     */
    private val chatLink by lazy {
        ChatLink(
            this, ChatAttempt.CONFIG,
            // P392: whose chat it is, the sign-in's number and the chat name: a sign-in begun for one person is never finished for another.
            who = { account.signedInAs()?.let { (made, _) -> chatName()?.let { ChatWho(made, it) } } },
            connect = { MatrixChat(it) },
            round = { dir, key, roots -> MatrixSignIn(dir, key, BuildConfig.CHAT_SERVER, roots, ChatAttempt.CONFIG, "https://" + BuildConfig.APP_LINK_HOST) },
        )
    }
    private var chatVersion by mutableIntStateOf(0)

    /**
     * The person's chat name (C5): the start answer's `chat_name` (S3, CH-T2). A server without it gives none, so chat
     * stays shut, in a test build too: no made-up name signs in to a real chat server.
     */
    private fun chatName(): String? = ChatConnect.chatName(account.keptStart())

    private val serverCockpit by lazy { ServerCockpit(keptReader) }
    /** R29: HR's area, read live as the person (never kept). */
    private val serverHrPeople by lazy { ServerHrPeople(account.reader, serverAdminLists, writesOn = { com.example.erp.core.HrWrites.server((account.door as? Door.In)?.contract) }, markOn = { com.example.erp.core.HrWrites.mayMark(SettingsInUse.now) },
        hrHead = { (account.door as? Door.In)?.facts?.hrHead == true }, requestsOn = { com.example.erp.core.HrRequests.server((account.door as? Door.In)?.contract) }, me = { (account.door as? Door.In)?.person?.user },
        newFacesOn = { com.example.erp.core.NewFaces.server((account.door as? Door.In)?.contract) },
        cancelDayOn = { com.example.erp.core.ApprovedDays.server((account.door as? Door.In)?.contract) }, sites = { serverTeams.sites() }) }
    /** Tasks through the signed-in connection; offered only while someone is signed in. */
    private val serverTasks by lazy { ServerTasks(keptReader, account.transport, account.tracer, outbox, lateDays = { SettingsInUse.now.lateSaveMaxDays }) }
    /** Project files through the signed-in connection (Drive door A); offered only while someone is signed in. */
    private val serverFiles by lazy {
        ServerFiles(account.reader, account.transport, account.tracer, { method, args, part, size, progress, seen -> account.fetch(method, args, part, size, progress, seen = seen) }, DriveOpen.root(applicationContext), roomIn(applicationContext))
    }

    /** b61: mail, its own sign-in and its kept recent mail (core `Jmap`). */
    private val mail by lazy { MailLink.of(this) }

    /** b74: moves when a mail sign-in's return was used and when a mail alert arrives in the open app: Mail reads again. */
    private var mailVersion by mutableIntStateOf(0)
    private val inAppMail: () -> Unit = { runOnUiThread { mailVersion++ } }

    /** The outbox (core `Outbox`): what waits on this phone is sent at unlock, at every return and when a network comes. */
    private val outbox by lazy { OutboxStore.of(this) }

    /**
     * I6: sends what waits, by itself, under the sign-in open now; nothing while locked (a locked safe is unreadable), nor
     * while a sign-out's wipe is due (P331: after one that failed, an unlock would send under the sign-in it ends).
     */
    private fun sendWaiting(wait: Boolean = false) {
        if (!Session.isOpen || account.signOutDue) return
        val made = account.signInNumber
        // b110: a leave request sealed before an app stop joins the outbox first (MD 9 Dec: sent by itself).
        work { serverHr.adoptUnsent(); outbox.flush(account.transportFor(made), account.readerFor(made), tracer, wait = wait) }
    }

    /**
     * A network came (also at once when one is there): what waits goes, after the 2 s a returned network must stay
     * (Recovery R1) plus 0 to 60 s at random (b56, core `Spread` S3b), so the phones of one site do not all send in the
     * same second. Past the offline hours too (rule 7: sent, not shown). The unlock and the return to the front still
     * send at once.
     */
    private val network = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            later.removeCallbacks(sendLater)
            later.postDelayed(sendLater, com.example.erp.core.Recovery.SETTLE_MS + Spread.SHARED.firstSend())
        }
    }
    private val later = android.os.Handler(android.os.Looper.getMainLooper())
    private val sendLater = Runnable {
        sendWaiting()
        work { ChatStore.registerAgain() } // C21: only while chat runs, and only when its last try failed
    }

    /**
     * S7 (BG-S9): Google's content-free `send_wake` ([AlertCenter.sendWake]): what waits goes as at a network's return,
     * after 0 to 60 s at random (b56, `Spread` S3b), so the phones of one site do not all send in the same second. A send
     * already waiting is kept ([WakeSend]), so wakes in a row never put it off.
     */
    private val wakeSend = WakeSend({ run, ms -> later.postDelayed(run, ms) }, { later.removeCallbacks(it) }, { Spread.SHARED.firstSend() }) { sendWaiting() }
    private val sendWake: () -> Unit = { later.post { wakeSend.ask() } }

    /** b56 review S1: the outbox's own later send (a hold's end, an own check-in's last call, OB12). */
    private val sendHeld = Runnable {
        heldAt = Long.MAX_VALUE
        sendWaiting(wait = true)
    }

    /** When the posted [sendHeld] runs (uptime); the sooner of two asks wins. */
    private var heldAt = Long.MAX_VALUE
    private val sendInHook: (Long) -> Unit = { ms ->
        later.post {
            val at = android.os.SystemClock.uptimeMillis() + ms
            if (at < heldAt) {
                heldAt = at
                later.removeCallbacks(sendHeld)
                later.postAtTime(sendHeld, at)
            }
        }
    }
    private val tracer by lazy { account.tracer }

    /** The P82 sign-up, the app's key and its own sign-in, while nobody is signed in. */
    private val desk by lazy { SignupDesk.of(this, account) }
    // b109: documents are signed only with the key the sign-up names as this person's enrolled one.
    private val appKey by lazy { AppKey(this) { SignupStore.enrolledKey(this) } }

    /** The fingerprint and the app's sign-in key for the sign-up, on this screen. */
    private val keys = object : KeyAsk {
        override fun confirm(what: String, done: (Boolean, String?) -> Unit) = withLockKey(SignupDesk.notMade(CONFIRM_AND_SEND)) { problem -> if (problem != null) done(false, problem) else sign(what, done) }

        override fun make(request: com.example.erp.core.CreateRequest, userName: String, done: (KeyOutcome<com.example.erp.core.Created>) -> Unit) =
            withLockKey(SignupDesk.NOT_MADE) { problem ->
                if (problem != null) done(KeyOutcome.Trouble(problem))
                // The question names the account, so a key for someone else is never made unseen.
                else appKey.makeCredential(this@MainActivity, request, title = "Make your key for $userName", done = done)
            }

        override fun sign(request: com.example.erp.core.GetRequest, done: (KeyOutcome<com.example.erp.core.Asserted>) -> Unit) =
            appKey.getAssertion(this@MainActivity, request, route = AppKey.Route.OWN, done = done) // P173: the app's own sign-in, an odd counter

        override fun confirmed(credentialId: ByteArray) = appKey.confirmed(credentialId)

        override fun discard(credentialId: ByteArray) = appKey.discard(credentialId)

        override fun giveUp(credentialId: ByteArray) = appKey.giveUp(credentialId)
    }

    /** P392: mail's and chat's sign-ins after the ERP's, and at a tap on their own button. */
    private val oneSignIn by lazy { OneSignIn.of(this, account) }

    /**
     * P392: one signature of the app's own sign-in for a tapped round, through the guard of every question of the app; the
     * question's [title] names the service.
     */
    private fun asserts(title: String, request: com.example.erp.core.GetRequest, done: (KeyOutcome<com.example.erp.core.Asserted>) -> Unit) {
        var outcome: KeyOutcome<com.example.erp.core.Asserted>? = null
        guarded({ answer ->
            var close: () -> Unit = {}
            appKey.getAssertion(request, { t, signature, answered, onMatch -> close = lock.sign(this, t, signature, answered, onMatch) }, title, AppKey.Route.OWN) { o ->
                outcome = o
                answer(
                    when (o) {
                        is KeyOutcome.Done -> LockResult.Confirmed
                        is KeyOutcome.Trouble -> LockResult.Trouble(o.sentence)
                        KeyOutcome.Gone -> LockResult.Erased
                        else -> LockResult.Cancelled
                    },
                )
            }
            return@guarded { close() }
        }) { result -> done(outcome?.takeIf { it !is KeyOutcome.Done || result is LockResult.Confirmed } ?: KeyOutcome.Cancelled) }
    }

    /**
     * P392: the start answer came. After a sign-in just made, mail and then chat sign in with it, each only where its own
     * gate asks for a sign-in; a phone already signed in has no such cookies, so nothing happens ([OneSignIn.afterStart]).
     */
    private fun signInToTheRest() = oneSignIn.afterStart(
        listOf(
            OneSignIn.Round(
                OneSignIn.Service.MAIL,
                due = { !mail.signingIn && mailGate() in listOf(MailGate.SIGN_IN, MailGate.ENDED) },
            ) { walk, done -> mail.signIn(walk) { runOnUiThread { mailVersion++ }; done() } },
            OneSignIn.Round(
                OneSignIn.Service.CHAT,
                // With a session kept, chat is not even started here: it runs or stays as it is.
                due = { !chatLink.signingIn && ChatStore.SESSION !in Safe(this).names() && startChat() in listOf(ChatGate.SIGN_IN, ChatGate.ENDED) },
            ) { walk, done -> chatLink.signIn(SystemClock::elapsedRealtime, walk) { runOnUiThread { chatVersion++ }; done() } },
        ),
    )

    private fun startChat(): ChatGate = chatLink.start(SettingsInUse.now.modules, chatName(), Session.isOpen, account.copiesHidden())

    private fun mailGate(): MailGate = mail.gate(SettingsInUse.now.modules, (account.door as? Door.In)?.facts?.mailbox == true, Session.isOpen, account.copiesHidden())

    /**
     * The sign-up's fingerprint questions need the lock's key (the sign-in key's misses count in its row): made here
     * first when the phone has none, and the app is then open. [next] gets null, or why it was not made ([notMade]: the person closed the question).
     */
    private fun withLockKey(notMade: String, next: (String?) -> Unit) {
        if (signingOut) return // as [readLock], for a sign-up link tapped meanwhile; no answer: its words would stay on the sign-up's page
        val open = Session.isOpen
        if (lock.state() == KeyState.PRESENT) {
            if (!open || !lockedByALook()) return next(null)
            next(AppKey.CHIP)
            return readLock() // the lock page says why; last, so a key it finds ends that sentence again
        }
        if (asking) return next("Another fingerprint question is open. Try again.")
        asking = true
        Session.askOnArrival = false
        lock.make(this) { result ->
            asking = false
            made(result, notMade, next)
        }
    }

    /** The end of [withLockKey]'s question; the key just made may already not be found. */
    private fun made(result: LockResult, notMade: String, next: (String?) -> Unit) {
        if (result is LockResult.Opened) Session.open(result.dataKey)
        readLock()
        next(if (result !is LockResult.Opened) (result as? LockResult.Trouble)?.sentence ?: notMade else if (lockedByALook()) AppKey.CHIP else null)
    }

    /** Below Android 12 only: the app is locked; asked after a look in an open app, that look did it ([PhoneLock.look]). */
    private fun lockedByALook() = Build.VERSION.SDK_INT < Build.VERSION_CODES.S && !Session.isOpen
    private var door by mutableStateOf<Door>(Door.Out())

    /** P331: the reports' notice stands before the app's screens until this person's OK ([Account.reportsNoticeDue]). */
    private var noticeDue by mutableStateOf(false)

    /**
     * The one stand-in left at the door: a test build without a server has nobody to sign in, so a phone without
     * a key goes to "Make your key" as if someone had (cleanup list). Never in a real build, which signs in or
     * says that it cannot. The access request of the Welcome screens has no server part yet and is in the preview only.
     */
    private val standIn by lazy { BuildConfig.DEBUG && !account.config.ready }
    private val outdoorSwitch = OutdoorSwitch()
    private val lock by lazy { PhoneLock(this) }
    private var lockView by mutableStateOf<LockView?>(null)
    /** A fingerprint question is open; the pages follow a changed access only after it (P396, [OPEN_WORK]). */
    private var asking = false
        set(value) {
            if (value != field) if (value) OPEN_WORK.begin() else OPEN_WORK.end()
            field = value
        }
    private var traces by mutableStateOf(emptyList<Trace>())

    /** b42: the connection watch, and what a recovery pass does outside the screens: a stuck start is asked again. */
    private val watch by lazy { ConnectionWatch(this) { Session.isOpen } }
    private val onPass: () -> Unit = {
        if ((account.door as? Door.Stuck)?.retry == true && Session.isOpen) starting { account.retry() }
        followAccess()
        askStart(pass = true)
    }

    private val accessToken = Any()
    private val accessLater = Runnable { followAccess() }
    private val onAccessOwed: () -> Unit = { runOnUiThread { followAccess() } }

    /**
     * P396 (core `AccessWatch`): what this person may do changed (the alert, or another number with an answer): the start
     * answer is read again and the pages follow it. Only in the open app in front (a closed one reads it at its next
     * opening), and first what is open is finished ([OPEN_WORK]). Without an answer it stays owed and goes at the passes.
     */
    private fun followAccess() {
        mainHandler.removeCallbacks(accessLater)
        if (!account.accessOwed || !Session.isOpen || account.door !is Door.In || !lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) return
        if (Recover.online == false) return // its return is a pass
        if (OPEN_WORK.busy) {
            mainHandler.postDelayed(accessLater, HOLD_LOOK_MS)
            return
        }
        val goes = starting {
            account.start(byItself = true)
            runOnUiThread { Recover.mark(accessToken, account.accessOwed && Session.isOpen) }
        }
        if (!goes) mainHandler.postDelayed(accessLater, HOLD_LOOK_MS) // another start is on its way: asked before the change, or after it
    }

    /** P396: what the frame says ([AppFrame] `accessChanged`): goes up with every changed access; 0 once it was said. */
    private var accessRounds = 0
    private var accessChanged by mutableIntStateOf(0)

    /** P396: a start answer with a changed access waits here until what is open is finished. */
    private var accessWaits = false

    /** P396: the start answer whose change was said last, by identity (as [startSeen]): [door] keeps the earlier one of two that look the same. */
    private var accessSaid: Door.In? = null
    private val doorLater = Runnable { followDoor() }

    /** The screen follows [Account.door], at once; only a changed access waits for what is open ([OPEN_WORK]). */
    private fun followDoor() {
        mainHandler.removeCallbacks(doorLater)
        val next = account.door as? Door.In
        val shown = door as? Door.In
        val stays = next != null && next.person.user == shown?.person?.user
        accessWaits = next != null && ((stays && accessWaits) || (next !== accessSaid && next.accessChanged))
        if (stays && accessWaits && OPEN_WORK.busy) {
            mainHandler.postDelayed(doorLater, HOLD_LOOK_MS)
            return
        }
        door = account.door
        if (!accessWaits) return
        accessWaits = false
        accessSaid = next
        // What was just read was read with the earlier access: nothing of it is handed out again (core `Lanes` L5).
        APP_LANES.tap()
        inboxChanged++
        accessChanged = ++accessRounds
    }

    /**
     * The open app asks for the start answer by itself (core `StartAgain`; the owner and the MD, 24 December 2026): when the
     * signal is back, at half of the offline hours, and past them at the recovery's passes. Every unlock and every return
     * to the front is a pass, so the next look is always planned from here; nothing is planned once the app left the front.
     */
    private val startAgainRule = StartAgain()
    private val askLater: Runnable = Runnable { askStart(pass = false) }

    private fun askStart(pass: Boolean) {
        mainHandler.removeCallbacks(askLater)
        if (!Session.isOpen || account.door !is Door.In || !lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) return
        // The network is known to be lost (Recovery R7): nothing is asked, so nothing counts as a failed try either. Its return is a pass.
        if (Recover.online == false) return
        val now = SystemClock.elapsedRealtime()
        val hidden = account.copiesHidden()
        val wait = startAgainRule.waitMs(now, account.answeredAt(), account.offlineMs, hidden, Recover.returnedAt, pass)
        if (wait > 0) {
            mainHandler.postDelayed(askLater, wait + Spread.SHARED.first())
            return
        }
        val goes = starting {
            account.start(byItself = true)
            runOnUiThread {
                // Hidden and not any more: Chat and Mail look at once, not at their next minute.
                if (hidden && !account.copiesHidden()) {
                    chatVersion++
                    mailVersion++
                }
                askStart(pass = false)
            }
        }
        if (goes) startAgainRule.asked(now, hidden) else mainHandler.postDelayed(askLater, StartAgain.REST_MS) // else another start is on its way
    }

    /** The person's own question (an unlock, settings read again): never lost to one on its way, it goes as soon as that ended. */
    private fun startNow() {
        starting(must = true) { account.start() }
    }

    /** P298 (M1): signed fences drawn on the map go by themselves at every pass, whichever screen is open. */
    private val drawnToken = Any()
    private val drawnPass: () -> Unit = {
        if (Session.isOpen && account.door is Door.In) Thread {
            val left = serverWalk.sendDrawn()
            runOnUiThread { Recover.mark(drawnToken, left) }
        }.start()
    }

    /** b42: one start of the sign-in at a time: a pass or a "Try again" never starts a second one beside the unlock's. */
    private val starting by lazy { OneAtATime(::work) }

    /**
     * b133 (core `StartWait`): the gate after a long time closed. A quick stuck start (past the offline hours, no answer,
     * a 5xx) is tried again by itself after 2, 4, 8, 15, 30 s, then every 30 s while this screen is in front; the Welcome
     * screen reads the count and the line. The recovery passes ([onPass]) and "Try again" still try too; [starting]
     * keeps it to one. What is planned, cancelled and run is decided in core `StartTimer` (SW10).
     */
    private val startWait = StartWait(Spread.SHARED)
    private var startWaitFailed by mutableIntStateOf(0)
    private val mainHandler = Handler(Looper.getMainLooper())
    private val startAgain: Runnable = Runnable { if (startTimer.due(account.door)) starting { account.retry() } }
    private val startTimer = StartTimer(startWait, { mainHandler.postDelayed(startAgain, it) }, { mainHandler.removeCallbacks(startAgain) }, { Session.isOpen })

    /** The door that caused a change moved the gate: on the main thread. */
    private fun planStartAgain(door: Door) {
        startTimer.moved(door)
        startWaitFailed = startWait.failed
    }

    /** The last start answer the outbox saw (OB10). */
    private var startSeen: Door.In? = null

    /** The sign-in moved on, on whichever thread: the screen follows. */
    private val onAccount: () -> Unit = {
        // P308: the door that caused this change, so two changes read late never count one try twice.
        val changed = account.door
        runOnUiThread {
            followDoor()
            updates.news = account.update
            // A tap waiting for the unlock goes with its person: signed out, or someone else. Not by the door alone: it is
            // Out also in a just started app that still waits for the same person's fingerprint.
            if (account.user != wishOf) wentThere()
            noticeDue = account.reportsNoticeDue()
            Recover.mark(onPass, (account.door as? Door.Stuck)?.retry == true)
            planStartAgain(changed)
            // Round 8: a new start answer sends the network rule's heartbeat; signed out, it stops (`PhoneBeat`).
            PhoneBeat.of(this).follow(account.door)
            // OB10 (b56): a new start answer sends what was refused without a lasting code again, once.
            // Review S1: sent at once, after any run on its way (the unlock's send may still run).
            (account.door as? Door.In)?.takeIf { it !== startSeen }?.let {
                startSeen = it
                mainHandler.post(askLater) // the hours count from this answer; after an unlock's own question went
                followPrivateNetwork() // b94: the start answer carries the setting; first, so its hold rule is kept before anything goes
                outbox.unpark()
                sendWaiting(wait = true)
                if (BuildConfig.CHAT_AND_MAIL) {
                    signInToTheRest()
                    // The chat name was taken away while chat ran ([Account.start] took chat off this phone): its page says so now.
                    if (chatName() == null && chatLink.gate == ChatGate.RUN) chatVersion++
                }
            }
            traces = tracer.all()
            if (!asking) readLock()
            alerts = alerts.copy(registered = registered())
        }
    }

    /** Whether the server took this phone for the signed-in person's alerts; null when nobody is signed in. */
    private fun registered(): Boolean? = if (account.door is Door.In) account.alertsRegistered else null

    override fun onDestroy() {
        if (sentOn) return super.onDestroy()
        // The account outlives this screen; it must not hold on to it. (A newer screen may have taken over already.)
        if (account.onChange === onAccount) account.onChange = {}
        if (account.onSendsWaiting === inAppGone) account.onSendsWaiting = {}
        if (account.onAccessOwed === onAccessOwed) account.onAccessOwed = {}
        asking = false // P396: a question that goes with this screen no longer holds anything back
        mainHandler.removeCallbacks(doorLater)
        if (PrivateLink.changed === onNetwork) PrivateLink.changed = {}
        getSystemService(ConnectivityManager::class.java)?.unregisterNetworkCallback(network)
        if (AlertCenter.sendWake === sendWake) AlertCenter.sendWake = null
        wakeSend.cancel()
        later.removeCallbacks(sendLater)
        later.removeCallbacks(sendHeld)
        heldAt = Long.MAX_VALUE
        // Only this activity's own hook: an older instance ending late must not clear a newer one's.
        if (outbox.sendIn === sendInHook) outbox.sendIn = {}
        super.onDestroy()
    }

    /** Sign-in work talks to the server, so it runs off the main thread; the screen follows through [Account.onChange]. */
    /**
     * b94: the private network follows the setting and the open app ([PrivateLink]). Off (the default, B71) and never
     * on in this process: nothing at all happens, not even a thread.
     */
    private fun followPrivateNetwork() {
        val settings = SettingsInUse.now
        val on = settings.privateNetwork
        if (!on && PrivateLink.line == null) return
        val host = java.net.URI(account.config.server).host ?: return
        val made = account.signInNumber
        work {
            // b108: the pins only as the company system sent them (PN13, PN14).
            PrivateLink.follow(applicationContext, on, account.signedIn, host, com.example.erp.core.PrivateNetwork.pins(settings)) {
                // PN24: a join is a signed decision; only right after the person's fingerprint for it ([joinNetwork]),
                // with a new request ID each time; otherwise nothing is sent and This phone offers "Join".
                com.example.erp.core.PrivateNetwork.joinOrAsk(DECISIONS.armedFor()) {
                    val id = java.util.UUID.randomUUID().toString()
                    account.transportFor(made).call(com.example.erp.core.PrivateNetwork.JOIN_CALL, com.example.erp.core.PrivateNetwork.joinArgs(id), id)
                }
            }
            // Joined: what was held meanwhile goes now, by itself (no tap).
            if (PrivateLink.status == com.example.erp.core.PrivateNetwork.Status.ON) runOnUiThread { sendWaiting() }
        }
    }

    /** PN24: This phone's "Join": one fingerprint for the join ([decide]), then the join right after. */
    private fun joinNetwork() = act(com.example.erp.core.PrivateNetwork.JOIN_WHAT) { ok, why ->
        // b109: a step that is not an approval; without the person's key the question does not open and nothing is sent.
        if (ok) followPrivateNetwork() else why?.let(PrivateLink::tell)
    }

    private fun work(block: () -> Unit) {
        thread { block() }
    }

    /** Test builds only (TestParts.browserSignIn): the phone's own browser opens the server's sign-in page. Never a page inside the app. */
    private fun signIn() {
        val address = account.begin() ?: return
        try {
            startActivity(Intent(Intent.ACTION_VIEW, address.toUri()).addCategory(Intent.CATEGORY_BROWSABLE))
        } catch (e: ActivityNotFoundException) {
            account.notStarted()
        }
    }

    /**
     * P184: the phone's messaging app with [to] and [text] filled in (`ACTION_SENDTO`, `smsto:`; no SMS permission, the
     * person presses Send there). False: no app on this phone takes it.
     */
    private fun openSms(to: String, text: String): Boolean = try {
        startActivity(Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", to, null)).putExtra("sms_body", text))
        true
    } catch (e: ActivityNotFoundException) {
        false
    }

    /** P331: while a sign-out runs only [SigningOut] is shown, so no new work is begun and lost; the same in every screen of this process. */
    private val signingOut get() = account.signingOut

    /**
     * The phone is wiped, off the main thread (P331: phone reports that wait are tried once first, at most 5 s); the
     * server is told afterwards, when it can be reached. However it ends, the screen then in use reads the lock again
     * ([onAccount]).
     */
    private fun signOut() {
        if (!account.beginSignOut()) return
        val tellMail = mail.beforeSignOut() // read before the wipe; runs after it
        work {
            val tellServer = try {
                account.signOut()
            } finally { // however it ends
                account.signOutEnded()
            }
            tellServer()
            tellMail()
        }
    }

    /**
     * A page in the phone's browser, only where the person asked for one (a link in a mail); never a sign-in (P392) nor
     * the way to do something the app does not do (MD, 13 Dec 2026). [address]: one page of the
     * server; without one, its home page.
     * False: no browser on this phone takes it, or the one that would is not allowed to be started, so the caller says
     * so; nothing else is caught, so a real fault still shows.
     */
    private fun openWeb(address: String? = null): Boolean = try {
        startActivity(Intent(Intent.ACTION_VIEW, (address ?: account.config.server).toUri()).addCategory(Intent.CATEGORY_BROWSABLE))
        true
    } catch (e: ActivityNotFoundException) {
        false
    } catch (e: SecurityException) {
        false
    }

    private var alerts by mutableStateOf(AlertsView())

    /** b108: This phone's "Company network" row ([PrivateLink.shown]), read again at every change. */
    private var companyNetwork by mutableStateOf(PrivateLink.shown())
    private var networkAsks by mutableStateOf(false)
    private val onNetwork: () -> Unit = { runOnUiThread { companyNetwork = PrivateLink.shown(); networkAsks = PrivateLink.asks } }
    private var goTo by mutableStateOf<Place?>(null)
    private var goTool by mutableStateOf<Tool?>(null)
    private var goItem by mutableStateOf<InboxJump?>(null)

    /** Whose phone it was when an alert was tapped ([Account.user]; null: nobody's): the wish is never followed for another. */
    private var wishOf: String? = null

    private fun wentThere() {
        goTo = null
        goTool = null
        goItem = null
    }

    /** An alert that arrived while the app is open and unlocked: shown as a line at the top. */
    private var line by mutableStateOf<AlertAction.Show?>(null)

    /** Up by one at each arrival while the app is open and when it comes back to the front: the frame reads Inbox's number again. */
    private var inboxChanged by mutableIntStateOf(0)

    /** What AlertCenter tells the open app: an arrival (its line) and, quietly, a `remove` of an Inbox alert (b11). */
    private val inApp: (AlertAction.Show) -> Unit = { alert -> runOnUiThread { line = alert; inboxChanged++ } }
    private val inAppGone: () -> Unit = { runOnUiThread { inboxChanged++ } }
    /** P382: the app's own page about alerts and the phone's question, each by itself once per install. */
    private val alertAsk by lazy { AlertAsk(this) }

    /** P334: Android's battery question and the maker's card, each once per install. */
    private val battery by lazy { BatteryAsk(this) }

    /** P384: the update's card and page. */
    private val updates by lazy {
        val waiting = UnsentWork(::unsentNow, { runOnUiThread { sendWaiting(); drawnPass() } }, { outbox.sending }, { Session.isOpen })
        UpdateDesk(this, { pages -> AlertCenter.openFirst(pages, ::startActivity) }, ask = ::askUpdate) { offer, mobileData, anyway -> account.updateApp(offer, waiting, mobileData, anyway) }
    }

    /** P384 (U40); another start on its way: as no answer, the person taps again. */
    private fun askUpdate(then: (Boolean) -> Unit) {
        val goes = starting {
            var fresh = false
            try {
                fresh = account.askUpdate()
            } finally {
                runOnUiThread { updates.news = account.update; then(fresh) }
            }
        }
        if (!goes) then(false)
    }

    /** P384: how much waits to be sent ([unsentForUpdate]), and what was last seen of it while the app was open. */
    @Volatile private var unsentSeen = 0
    private fun unsentNow(): Int = unsentForUpdate(this, outbox, unsentSeen).also { if (Session.isOpen) unsentSeen = it }

    /**
     * P384, in front: an update the person began goes on; the page "Update the app" asks the company system again
     * ([again]: also when it asked a moment ago). A locked app asks nothing: its sign-in cannot be read.
     */
    private fun updatesInFront(again: Boolean) {
        updates.goOn()
        if (again && door is Door.Update && !AppUpdate.busy && Session.isOpen && Recover.online != false) starting { account.start(byItself = true) }
    }

    private fun readAlerts() {
        val blocked = AlertCenter.blocked(this)
        val connected = AlertCenter.connect(this)
        alerts = alerts.copy(
            blocked = blocked?.first, fix = alertAsk.fix(blocked?.second), fullPage = AlertCenter.fullPageAllowed(this), onTop = AlertCenter.onTop(this), connected = connected,
            registered = registered(), maker = Maker.of(Build.MANUFACTURER, Build.BRAND), batteryFree = AlertCenter.batteryFree(this),
            allowed = AlertCenter.allowed(this), approvalsSilent = AlertCenter.approvalsSilent(this),
        )
        // The delivery address goes to the server for the signed-in person (the account says when). Test builds
        // also show it on the Alerts screen, for one test signal from the owner.
        if (connected && alerts.address == null) AlertCenter.address { address ->
            // None: Google gave this phone no address (no Google Play services, or it failed); the screen says so.
            alerts = alerts.copy(address = address, noAddress = address == null)
            if (address != null) work { account.alertsAt(address) }
        }
    }

    /** "Try again" on the Alerts screen: Google is asked again when it gave no address; the server is told again. */
    private fun registerAgain() {
        alerts = alerts.copy(noPage = null, noAddress = false)
        val address = alerts.address
        if (address == null) readAlerts() else work { account.alertsAt(address) }
    }

    /**
     * Some phones lack one of the detailed settings pages; the app's own alert settings are always there. When none
     * opens, the screen says so under [part], the part whose button it was.
     */
    private fun openSetting(page: Intent, part: Fix) {
        val appSetting = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
        opened(listOf(page, appSetting), part)
    }

    /** The first page that opens; none: the screen's note under [part]. Any later button clears an earlier note. */
    private fun opened(pages: List<Intent>, part: Fix): Boolean {
        val opened = AlertCenter.openFirst(pages, ::startActivity)
        alerts = alerts.copy(noPage = if (opened) null else part)
        return opened
    }

    /**
     * The phone's own question, asked the older way. Since fragment 1.8.9 (1 Dec 2026) the newer way would work too; this
     * one is kept because it works and is tested. Only Android 13 and newer have it ([AlertCenter.blocked] says so).
     */
    private fun askPhoneForAlerts() {
        if (Build.VERSION.SDK_INT >= 33) ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), ASK_ALERTS)
    }

    private fun fixAlerts(fix: Fix) {
        alerts = alerts.copy(noPage = null)
        val appSetting = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
        when {
            // The phone shows its own question once or twice; after that only its settings can switch alerts on (P382: [AlertAsk.fix]).
            fix == Fix.ALLOW -> alertAsk.button(::askPhoneForAlerts)
            fix == Fix.BATTERY -> opened(batteryPages(packageName), Fix.BATTERY)
            fix == Fix.ON_TOP -> openSetting(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, "package:$packageName".toUri()), fix)
            fix == Fix.FULL_PAGE -> if (Build.VERSION.SDK_INT >= 34) openSetting(Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, "package:$packageName".toUri()), fix)
            fix == Fix.KIND_SETTING -> openSetting(
                Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName).putExtra(Settings.EXTRA_CHANNEL_ID, AlertKind.APPROVALS.id), fix,
            )
            else -> opened(listOf(appSetting), fix)
        }
    }

    /** An alert was tapped: remember where it leads. The fingerprint is asked first, as on every opening. */
    private fun opened(intent: Intent?) {
        // Reopened from the list of recent apps: the old alert's wish was followed once already.
        if (intent == null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        if (intent.action == Intent.ACTION_VIEW) {
            // A link opened the app: the return from the sign-in in the browser, or something posing as it. The
            // rules decide whether it is believed; nothing in it is used before that.
            // An invitation link (P82, L9) goes to the sign-up only; everything else is a sign-in's return or nothing.
            // Chat's and mail's own returns never come this way: the app reads them itself and no link opens it for them (P392).
            intent.dataString?.let { link ->
                when {
                    !desk.link(link, keys) -> work { account.returned(link) }
                    // b102 (test builds): an invitation link with no own request opens its test page (b121: signed out
                    // too, in place of the Welcome screens).
                    // Signed out, the page stands in for Welcome itself (core `inviteInstead`): no jump is left behind.
                    desk.offered != null && account.user != null -> {
                        goTo = Place.MORE
                        goTool = Tool.INVITE
                        goItem = null
                        wishOf = account.user
                    }
                }
            }
            return
        }
        // The place of the alert's slot, only with this app's own word; the frame opens it, or says why it cannot.
        AlertCenter.placeAsked(this, intent)?.let { lead ->
            val (place, tool) = alertPlace(lead)
            wishOf = account.user
            goTo = place
            goTool = tool
            // The one thing to open, or none: never an earlier tap's, still waiting for the unlock. It only chooses the
            // screen; the lock and the signing stay as they are.
            goItem = AlertCenter.asked(this, intent)
        }
    }

    @Deprecated("The platform's older way of answering a permission question; see fixAlerts.")
    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        @Suppress("DEPRECATION")
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != ASK_ALERTS) return
        alertAsk.back()
        readAlerts()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        opened(intent)
    }

    /** Below Android 12: a look had to wait for an open question (the app came back with it, [onStart]); made at its end ([guarded]). */
    private var lookOwed = false

    /** The background sending's look locked the app ([PhoneLock.look]). */
    private val lockedUnseen: () -> Unit = { runOnUiThread { desk.lockLost(); if (asking) lookOwed = true else readLock() } }

    /**
     * Not during a sign-out: its wipe runs off the main thread and takes the lock's key before the lock's file, which
     * read in between looks like a key the phone removed ("a new fingerprint"). It is read when the wipe is done
     * ([onAccount]). For the same reason [touch] asks nothing meanwhile.
     */
    private fun readLock(trouble: String? = null) {
        if (signingOut) return
        lookOwed = false
        // A new screen knows of no look yet: the sentence may be of an earlier one.
        val silentBefore = lock.silent
        val wasSilent = silentBefore || (lockView?.silent ?: (Build.VERSION.SDK_INT < Build.VERSION_CODES.S))
        val key = lock.state() // first: it may erase, and says whether the key store answers ([PhoneLock.silent])
        lockView = LockView(key, lock.loss, lock.misses, checkPhone(this), trouble, lock.lostEnrolled, lock.silent, lock.offered)
        // The key was found after a silence (below Android 12): the sign-up's copy of the lock's sentence is over too.
        // Not beside "Ask for a new key": there it is about the sign-in key.
        if (wasSilent && !lock.silent && desk.trouble == AppKey.CHIP && !desk.newKey) desk.trouble = null
        // RK24: a lock key the phone erased itself takes the re-key's cue and photos with it, before any tap.
        if (lockView?.key == KeyState.LOST) desk.lockLost()
        // So does a look that locked the app, this one or the one just before it: the camera never stays over the lock page.
        // Never for a lock whose key is found: nothing is wrong there.
        if (key == KeyState.PRESENT && (silentBefore || lock.silent) && lockedByALook()) desk.lockLost()
    }

    private fun touch(ask: (FragmentActivity, (LockResult) -> Unit) -> Unit) {
        if (asking || signingOut) return
        asking = true
        Session.askOnArrival = false
        ask(this) { result ->
            asking = false
            if (result is LockResult.Opened) {
                Session.open(result.dataKey)
                Recover.arrived()
                followPrivateNetwork() // b94: the node's sealed state can be read again
                // What a sign-in left in memory goes into the safe now; then the server is asked again who this is.
                // Review S1: with a sign-in to finish, what waits goes after its start answer (onAccount), not before it.
                if (account.opened()) startNow() else sendWaiting()
            }
            readLock((result as? LockResult.Trouble)?.sentence)
        }
    }

    /** One confirmation with the fingerprint (the lock's question): the question shows what is confirmed. Signs no decision. */
    private fun sign(what: String, done: (Boolean, String?) -> Unit) = ask(what, decision = false, done)

    /** S10 (SD4): one verify, approve or pay, from a decision screen only: its one question also unlocks its signature. */
    private fun decide(what: String, done: (Boolean, String?) -> Unit) = ask(what, decision = true, done)

    /** b109: the same signed question for a step that is not an approval; only its no-key sentence differs ([NO_KEY_ACTION]). */
    private fun act(what: String, done: (Boolean, String?) -> Unit) = ask(what, decision = true, done, noKey = NO_KEY_ACTION)

    /** One question at a time: nothing is confirmed while another question is open. */
    private fun ask(what: String, decision: Boolean, done: (Boolean, String?) -> Unit, noKey: String = NO_KEY_DECISION) =
        guarded({ answer -> if (decision) decisionQuestion(what, answer, noKey) else lock.confirm(this, what, answer) }) { result ->
            // A miss does not end the phone's question; the person closes it. They are still told how many tries are left.
            done(result is LockResult.Confirmed, (result as? LockResult.Trouble)?.sentence ?: missWords())
        }

    private fun missWords(): String? = LockRules.missWords(lock.misses, SettingsInUse.now.lockMisses)

    /** Every question of the app goes through here: one at a time, answered once, closed when its page goes. */
    private fun guarded(open: (answer: (LockResult) -> Unit) -> () -> Unit, done: (LockResult) -> Unit) {
        // Another question is open: this one is answered at once, so no screen waits for ever with its button switched off.
        if (asking) { done(LockResult.Trouble("Another fingerprint question is open. Try again.")); return }
        asking = true
        DECISIONS.disarm() // S10: a signature unlocked for an earlier question never signs this one
        // b77 (askOnce): one answer per question; one that fails to open frees the app and tells the page, and one the
        // page left is closed by it (FingerprintQuestion). A throw while the lock erases its key is passed on as before.
        val close = askOnce(open = open, notOpened = LockResult.Trouble(FINGERPRINT_NOT_OPENED), closed = LockResult.Cancelled, erasing = { lock.erasing }) { result ->
            FingerprintQuestion.close = {}
            // A match first reaches its page while the app is still open, so what the page keeps at once is kept; then the look
            // that waited is made and may lock the app. No other question opens in between: this one still counts as open.
            // A page must start its send through its own scope, so that it begins after the look and never half-way into a lock:
            // that is why docs/decisions.md may say "neither sent nor kept" of what goes over the network.
            if (result is LockResult.Confirmed && (lookOwed || lockedByALook())) {
                try {
                    done(result)
                } finally {
                    asking = false
                    readLock()
                }
                return@askOnce
            }
            asking = false
            // The misses allowed (a setting, 3 to 10) erase the key here too; the app is then locked and shows why.
            // A look that found no key locked the app ([PhoneLock.look]): the lock page says why.
            if (result is LockResult.Erased || lookOwed || lockedByALook()) readLock()
            done(result)
        }
        if (asking) FingerprintQuestion.close = close
    }

    /**
     * b97: one question in which the app key signs [document] under [purpose] ([askSigned]), through the same guard as
     * every other question. [plainIfNoKey]: where the key cannot sign before asking, the lock's plain question instead.
     */
    private fun keySigned(title: String, what: String?, purpose: AppKey.Purpose, document: String, plainIfNoKey: Boolean, done: (KeyOutcome<ByteArray>?, LockResult) -> Unit) {
        var outcome: KeyOutcome<ByteArray>? = null
        guarded({ answer ->
            askSigned(
                { ask, signed -> appKey.sign(purpose, document, ask, title, signed) },
                { t, signature, answered, onMatch -> lock.sign(this, t, signature, answered, onMatch, what = what) },
                if (plainIfNoKey) { answered -> lock.confirm(this, what ?: title, answered) } else null,
                { outcome = it }, answer,
            )
        }) { result -> done(outcome, result) }
    }

    /** b97: the app key's questions for the screens (the signed check-in; a save kept to send later). */
    private val keyQuestions = KeyQuestions(
        checkIn = { signed, done -> keySigned(SIGN_CHECK_IN, null, AppKey.Purpose.CHECK_IN, signed, plainIfNoKey = false) { o, r -> done(keyOutcome(o, r)) } },
        late = { what, late, document, done ->
            keySigned(PhoneLock.CONFIRM, what, AppKey.Purpose.of(late), document, plainIfNoKey = true) { o, r -> done(lateAnswer(o, r, ::missWords)) }
        },
    )

    /** S10 (SD4, [askDecision]): the decision's one question is the app key's; without an enrolled app key, refused at the phone (b109). */
    private fun decisionQuestion(what: String, answer: (LockResult) -> Unit, noKey: String): () -> Unit = askDecision(
        what, { ask, done -> appKey.arm(ask, PhoneLock.CONFIRM, done) },
        { title, signature, done, onMatch -> lock.sign(this, title, signature, done, onMatch, what = what) },
        DECISIONS, answer, noKey,
    )

    override fun onStart() {
        super.onStart()
        Session.back()
        Recover.listen(onPass)
        Recover.listen(drawnPass)
        // b133: a quick stuck start left from before is tried again now that the screen is in front (StartTimer).
        startTimer.front()
        outbox.sendIn = sendInHook
        // b90 (Opus): a kept hand mark counts for K15 when the outbox has it saved, whichever screen is open.
        outbox.saved = phoneHandMarks(applicationContext)
        watch.start()
        AlertCenter.inApp = inApp
        AlertCenter.inAppGone = inAppGone
        AlertCenter.inAppMail = inAppMail
        PhoneLock.lockedUnseen = lockedUnseen
        DecisionReminder.back(this) // b137: the waiting-to-send entry goes; the app sends at its unlock
        // Back from the phone's settings the screen lock may be gone: this look locks an open app then ([PhoneLock.look]).
        if (!asking) readLock() else if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) lookOwed = true
        // P323: the storage refused the wipe's note (full, say), so only this run knows of the wipe: tried again each time
        // the app comes back to the front, off the main thread; [Account] says how it went.
        if (Account.noteStuck) work { if (!account.wipeHolds()) runOnUiThread { if (!asking) readLock() } }
        readAlerts()
    }

    override fun onResume() {
        super.onResume()
        Session.front() // first: what follows asks whether the app is open
        battery.back()
        // P135 P4: the phone's faces are hidden and locked (never deleted) after `wipe_after_days` without an answer,
        // whoever is signed in or not, locked or open (it needs no key and no signal); at every resume, so the time seen
        // is kept often (B1).
        com.example.erp.face.PhoneFaces.checkAge(this)
        // P349: the person's own face is deleted past its days; the same look, on every door. A wipe still due deletes it all.
        if (!Account.wipeDue(this)) com.example.erp.face.OwnFaceKeep.check(this)
        // Back in front with the app still open: what waits may have changed meanwhile, and what waits here may go now.
        account.accessFront() // P396: the reading that follows asks whether what the person may do changed
        if (Session.isOpen) inboxChanged++
        Recover.arrived()
        followPrivateNetwork() // first: its hold rule is kept before anything goes (PN20)
        if (Session.isOpen) sendWaiting()
        PhoneBeat.of(this).run()
        updatesInFront(again = true)
        // RK5: a re-key's cue that ended while the phone slept closes now.
        desk.checkCue()
        // The daily path: arrive, touch the sensor. After the person closed the question it waits for a tap.
        if (!Session.isOpen && Session.askOnArrival && lockView?.key == KeyState.PRESENT && door !is Door.Update) touch(lock::open)
    }

    override fun onStop() {
        super.onStop()
        // Only this activity's own hooks: an older instance stopping late must not clear a newer one's (as onAccount).
        if (AlertCenter.inApp === inApp) AlertCenter.inApp = null
        if (AlertCenter.inAppGone === inAppGone) AlertCenter.inAppGone = null
        if (AlertCenter.inAppMail === inAppMail) AlertCenter.inAppMail = null
        if (PhoneLock.lockedUnseen === lockedUnseen) PhoneLock.lockedUnseen = null
        line = null
        watch.stop()
        startTimer.stop()
        Recover.unlisten(onPass)
        mainHandler.removeCallbacks(askLater)
        mainHandler.removeCallbacks(accessLater)
        Recover.mark(accessToken, false)
        Recover.mark(onPass, false)
        Recover.unlisten(drawnPass)
        Recover.mark(drawnToken, false)
        // A re-key's camera and photos never wait in the background.
        desk.left()
        if (updates.news?.offer != null) unsentNow() // P384: seen while it can still be read; without a release to offer nobody asks
        DecisionReminder.left(this) // b137: approvals still waiting to send: one plain entry (no details)
        Session.left()
        Speed.flush() // P336
    }

    /** P323: this screen only sent the person on to [EraseActivity]; nothing of it was set up. */
    private var sentOn = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // P323: before anything asks for the account, which a wipe that hangs still holds.
        if (Account.eraseOffered(this)) {
            sentOn = true
            startActivity(Intent(this, EraseActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP))
            finish()
            return
        }
        enableEdgeToEdge()
        // No screenshots, and a blank card in the app switcher: the app will show personal data.
        // Test builds allow screenshots while the app is being built and tested on made-up data (the developer's
        // decision of 28 November 2026). A build for people always blocks them.
        if (!BuildConfig.DEBUG) window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        val testBuild = BuildConfig.DEBUG
        // The server's settings arrive with its start answer after sign-in. Until then: the defaults (a test build:
        // a stand-in server's, cleanup list), with the lock numbers this phone kept from the last answer wherever
        // those are stricter, so the door is never looser than the server asked.
        SettingsInUse.start(account.doorSettings())
        account.onChange = onAccount
        account.onSendsWaiting = inAppGone // P353: alerts wait for this phone: Inbox is read again
        account.onAccessOwed = onAccessOwed
        PrivateLink.changed = onNetwork
        PrivateLink.load(applicationContext)
        PrivateLink.signedIn = { account.signedIn }
        companyNetwork = PrivateLink.shown()
        door = account.door
        accessSaid = door as? Door.In
        updates.news = account.update
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                var minutes = 0
                while (true) {
                    kotlinx.coroutines.delay(60_000)
                    updatesInFront(again = ++minutes % 5 == 0)
                }
            }
        }
        noticeDue = account.reportsNoticeDue()
        planStartAgain(door) // P308: a stuck start from before this screen is tried at its front (StartTimer)
        getSystemService(ConnectivityManager::class.java)?.registerDefaultNetworkCallback(network)
        AlertCenter.sendWake = sendWake
        val settings = displaySettings(this)
        val sensors = getSystemService(Context.SENSOR_SERVICE) as SensorManager
        val lightSensor: Sensor? = sensors.getDefaultSensor(Sensor.TYPE_LIGHT)
        if (savedInstanceState == null) opened(intent)
        // DF14, DF15: a project file opened from Drive goes whenever the app is locked, also while it is out of sight
        // (the timer of B44), and at every start, which begins locked.
        lifecycleScope.launch { DriveOpen.sweepAtLock(applicationContext) }
        // b109: a confirmed sign-in key record the sign-up names neither as enrolled nor as the key being made (left
        // over from "Ask for a new key" under older builds) is given up, so no computer sign-in can use it.
        if (savedInstanceState == null) appKey.keepOnly(SignupStore.keysToKeep(this))

        setContent {
            ResendLost(outbox, ::sendWaiting)
            var automatic by remember { mutableStateOf(settings.getBoolean("outdoor-automatic", true)) }
            var forced by remember { mutableStateOf(settings.getBoolean("outdoor-forced", false)) }
            var textSize by remember { mutableStateOf(keptTextSize(this@MainActivity)) }
            var bright by remember { mutableStateOf(false) }
            var lux by remember { mutableStateOf<Float?>(null) }

            // The light sensor is listened to only while the automatic switch is on and the app is on screen.
            DisposableEffect(automatic, lightSensor) {
                val listener = object : SensorEventListener {
                    override fun onSensorChanged(event: SensorEvent) {
                        lux = event.values[0]
                        bright = outdoorSwitch.reading(event.values[0])
                    }

                    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit
                }
                if (automatic && lightSensor != null) sensors.registerListener(listener, lightSensor, SensorManager.SENSOR_DELAY_NORMAL)
                onDispose { sensors.unregisterListener(listener) }
            }

            val outdoor = forced || (automatic && bright)
            val palette = Palettes.pick(phoneIsDark = isSystemInDarkTheme(), outdoor = outdoor)
            // Status and navigation bar icons must stay readable on the look in use, also when Outdoor overrides night mode.
            SideEffect {
                val style = if (palette == Palettes.DARK) SystemBarStyle.dark(AndroidColor.TRANSPARENT)
                else SystemBarStyle.light(AndroidColor.TRANSPARENT, AndroidColor.TRANSPARENT)
                enableEdgeToEdge(statusBarStyle = style, navigationBarStyle = style)
            }

            ErpTheme(palette, textSize) {
                val view = lockView
                val now = door
                // One rule decides what is in front of the app's own screens: the door, the sign-in, "update the app".
                val signedOutFront = view?.let { SignIn.screen(it.key, it.loss, Session.isOpen, now, account.waiting, standIn) }
                val front = signedOutFront?.let {
                    // Signed out in a build that can sign up (P82): the sign-up's screens decide (core `signedOut`).
                    if (it is Welcome.NeedsSignIn && desk.ready) signedOut(it, desk.hasKey, desk.record, desk.enrolling, desk.form, desk.words, desk.rekeyForm) else it
                }
                // b121, test builds only (TestParts.invitations): an invitation link while signed out opens its "Make my
                // key" page in place of the Welcome screens (never in place of Unlock, a lost key or "update the app").
                val inviteFront = com.example.erp.core.inviteInstead(signedOutFront, TestParts.invitations, desk.ready, desk.offered != null, desk.enrolling, desk.hasKey)
                // Back leaves the invitation page for the Welcome screens: the link is dropped (never used).
                androidx.activity.compose.BackHandler(enabled = inviteFront) { desk.dropOffered() }
                if (signingOut) {
                    Box(Modifier.fillMaxSize().background(Look.Ground).safeDrawingPadding()) { SigningOut() }
                } else if (!Session.isOpen) {
                    if (view != null && front != null) Box(Modifier.fillMaxSize().background(Look.Ground).safeDrawingPadding()) {
                        if (inviteFront) TestParts.Invite(InviteHere(desk, keys)) else LockScreen(view, front)
                    }
                } else if (view != null && front != null) {
                    // Open, but nobody is signed in (or the app is too old): no screen of the app is shown.
                    Box(Modifier.fillMaxSize().background(Look.Ground).safeDrawingPadding()) {
                        if (inviteFront) TestParts.Invite(InviteHere(desk, keys)) else LockScreen(view, front)
                    }
                } else if (view != null && noticeDue) {
                    Box(Modifier.fillMaxSize().background(Look.Ground).safeDrawingPadding()) {
                        // Any build that is not a production release says "-test" after its version (build.gradle.kts).
                        ReportsNotice("-test" in BuildConfig.VERSION_NAME, Account.reportsContact) {
                            account.reportsNoticeRead()
                            noticeDue = false
                        }
                    }
                } else if (view != null) AppFrame(
                    FrameState(
                        palette, testBuild, traces, view.phone, "${Build.MANUFACTURER} ${Build.MODEL}", BuildConfig.VERSION_NAME,
                        hasLightSensor = lightSensor != null, automaticOutdoor = automatic, forcedOutdoor = forced, lux = lux, textSize = textSize,
                        alerts = alerts,
                        battery = if (now is Door.In && !alertAsk.inFront) battery.step(alerts) else null,
                        askAlerts = now is Door.In && alertAsk.pageDue(alerts),
                        settings = SettingsInUse.now,
                        settingProblems = (now as? Door.In)?.problems.orEmpty(),
                        // "Name (Supervisor)" (P142): never the user ID, which is a mail address (handbook 7).
                        signedIn = (now as? Door.In)?.let { "${it.person.label}, on ${account.config.host}" },
                        updateNotice = (now as? Door.In)?.let { SignIn.updateNotice(BuildConfig.VERSION_NAME, it.person, account.config.server) },
                        update = if (now is Door.In) updates else null,
                        // What this person may be shown (piece 2): the server's facts, the face files, the modules.
                        screens = (now as? Door.In)?.let { Access.screens(it.facts, com.example.erp.face.FaceKit.available(this), SettingsInUse.now.modules.toSet()) },
                        attendance = if (now is Door.In) serverAttendance else null,
                        inbox = if (now is Door.In) serverInbox else null,
                        hr = if (now is Door.In) serverHr else null,
                        cockpit = if (now is Door.In) serverCockpit else null,
                        // P173: HR and the admin decide away-day incidents; the server refuses anyone else.
                        presence = if ((now as? Door.In)?.facts?.let { it.hr || it.manager } == true) serverPresence else null,
                        // Piece 2: only a site's project manager confirms faces and decides team photos (R17); the server decides each item.
                        faceChecks = if (Access.faceChecks((now as? Door.In)?.facts)) serverFaceChecks else null,
                        tasks = (now as? Door.In)?.let { serverTasks to it.person.user },
                        sessions = if (now is Door.In) serverSessions else null,
                        // P183: `tablet_allow` is the admin's; the start answer has no flag of its own for it, so the admin fact decides (the server refuses anyone else).
                        sessionsAdmin = (now as? Door.In)?.facts?.manager == true,
                        // AD0 (R16): the admin, a project manager and HR always; anyone else signed in (a line manager told of a new
                        // phone, b104) only while `pending` lists them a request, read when More is shown. The server decides each item.
                        accessRequests = if ((now as? Door.In)?.facts != null) serverInbox.signups else null,
                        accessAlways = Access.accessRequests((now as? Door.In)?.facts),
                        // AD3: the admin, HR and a project manager (R18); the server decides who reviews each one.
                        exceptions = if (Access.exceptions((now as? Door.In)?.facts)) serverExceptions else null,
                        // A3 (R20): who asks for team setups and changes; the server decides each request.
                        teams = if (Access.teams((now as? Door.In)?.facts)) serverTeams else null,
                        // R29: HR and the HR Head; ERPNext's permissions decide every row read.
                        hrPeople = if (Access.hrArea((now as? Door.In)?.facts)) serverHrPeople else null,
                        numberCheck = if (now is Door.In) serverNumberCheck else null,
                        // S6 (b88): shown while the admin has this phone on as a receiver; the server decides each call.
                        receiver = if (now is Door.In && ReceiverInbox.on) serverReceiver else null,
                        files = if (now is Door.In) serverFiles else null,
                        // AD5, AD6 (R17): the admin only; the server refuses anyone else and anything but the key phone.
                        adminLists = if (Access.adminLists((now as? Door.In)?.facts)) serverAdminLists else null,
                        // b113: People, Settings and Site setup only where the start answer's contract has their calls.
                        adminPhone = com.example.erp.core.AdminPhone.server((now as? Door.In)?.contract),
                        // P364: the row to confirm a computer's change, where the server has it (the frame asks for the key too).
                        computerChange = com.example.erp.core.ComputerChanges.server((now as? Door.In)?.contract),
                        settingsVersion = (now as? Door.In)?.person?.settingsVersion,
                        // P215 (S8, b86): the admin and a project manager; the admin sees every site and the settings.
                        zones = if (Access.zones((now as? Door.In)?.facts)) serverZones else null,
                        walk = if (now is Door.In) serverWalk else null,
                        faceEverywhere = (now as? Door.In)?.facts?.let { it.hr || it.manager } == true,
                        markByFace = markByFace(now),
                        newerServer = (now as? Door.In)?.newerServer == true,
                        // The name the server gave at sign-in, for the letters on Cockpit's account button (never the user ID).
                        person = (now as? Door.In)?.person?.shownName,
                        signinUser = (now as? Door.In)?.person?.signinUser,
                        // P387: Chat and Mail only in test builds and the phone test's release; a production release has neither.
                        chat = if (now is Door.In && BuildConfig.CHAT_AND_MAIL) {
                            ChatHere(chatLink, chatVersion, start = ::startChat, walk = oneSignIn.tapped(OneSignIn.Service.CHAT) { request, done -> asserts(SIGN_IN_TO_CHAT, request, done) }, hiddenIn = account::copiesHiddenInMs)
                        } else null,
                        // b74: the real Mail only in a build with the mail values; the gate decides everything else each time.
                        mail = if (now is Door.In && BuildConfig.CHAT_AND_MAIL && mail.config.ready) {
                            MailHere(mail, mailVersion, gate = ::mailGate, mailboxes = now.facts?.mailboxes.orEmpty(), open = { openWeb(it) }, walk = oneSignIn.tapped(OneSignIn.Service.MAIL) { request, done -> asserts(SIGN_IN_TO_MAIL, request, done) }, hiddenIn = account::copiesHiddenInMs)
                        } else null,
                        holdsKey = desk.hasKey,
                        companyNetwork = companyNetwork,
                        joinNetwork = if (networkAsks && now is Door.In) ({ joinNetwork() }) else null,
                        // b102: test builds only (the tool is test-only; a real build's TestParts draws nothing).
                        invite = if (testBuild && desk.ready) InviteHere(desk, keys) else null,
                    ),
                    sign = ::sign,
                    decide = ::decide,
                    act = ::act,
                    keys = keyQuestions,
                    alertActions = AlertActions(
                        fix = ::fixAlerts,
                        openKind = { kind ->
                            alerts = alerts.copy(noPage = null)
                            openSetting(Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName).putExtra(Settings.EXTRA_CHANNEL_ID, kind.id), Fix.KIND_SETTING)
                        },
                        // A test arrives after a short wait and through the phone's alarm service, so the phone can be
                        // locked or the app closed first, as with a real signal.
                        signal = { data -> alerts = alerts.copy(noPage = null); AlertCenter.schedule(applicationContext, data, TEST_WAIT_SECONDS) },
                        registerAgain = ::registerAgain,
                        reread = ::readAlerts,
                        askBattery = { battery.ask { opened(batteryQuestion(packageName), Fix.BATTERY) } },
                        batteryCard = { page -> battery.card(!page || opened(batteryPages(packageName), Fix.BATTERY)) },
                        askAlerts = { allow -> alertAsk.page(allow, ::askPhoneForAlerts) },
                        removeAll = { AlertCenter.clear(this) },
                        remind = { AlertCenter.remindLater(applicationContext, Slot.DECIDE, asked = true) },
                        seen = { what -> AlertCenter.receive(applicationContext, mapOf("kind" to "read", "what" to what), tell = false) },
                        waitingMarks = { AlertCenter.waitingMarks(applicationContext) },
                        noLongerWaiting = { known -> AlertCenter.noLongerWaiting(applicationContext, known) },
                        reminders = Reminders(
                            read = { AlertCenter.snoozed(applicationContext) },
                            // Past the most kept one by one: the list's reminder, as from the ring page.
                            add = if (AlertCenter.remindOffered()) ({ mark, about -> AlertCenter.remindLater(applicationContext, Slot.DECIDE, asked = true, item = mark, about = about) }) else null,
                            drop = { mark -> AlertCenter.unsnooze(applicationContext, mark) },
                            notListed = { before, listed -> AlertCenter.keepSnoozedOnly(applicationContext, before, listed) },
                        ),
                    ),
                    goTo = goTo,
                    goTool = goTool,
                    goItem = goItem,
                    onWent = ::wentThere,
                    line = line?.words,
                    inboxChanged = inboxChanged,
                    onLine = { open ->
                        val alert = line
                        line = null
                        if (open && alert != null) {
                            wishOf = account.user
                            goTo = Place.INBOX
                            goItem = alert.item?.let { InboxJump(it, about = alert.about) }
                        }
                    },
                    onAddSample = { addSample(); traces = tracer.all() },
                    onAutomaticOutdoor = { automatic = it; settings.edit { putBoolean("outdoor-automatic", it) } },
                    onForcedOutdoor = { forced = it; settings.edit { putBoolean("outdoor-forced", it) } },
                    onTextSize = { textSize = it; settings.edit { putString(TEXT_SIZE_KEY, it.name) } },
                    onSettings = { SettingsInUse.now = it },
                    // Q8 (`approve_off`): the start answer read again, as when the app comes to the front.
                    onSettingsStale = ::startNow,
                    onSignOut = if (now is Door.In) ::signOut else null,
                    accessChanged = accessChanged,
                    onAccessSaid = { accessChanged = 0 },
                )
            }
        }
    }

    /**
     * What is in front of the app's own screens. Which screen that is was decided by the rule [SignIn.screen], from
     * this phone's key and from where the sign-in stands; this only draws it and wires its buttons.
     */
    @androidx.compose.runtime.Composable
    private fun LockScreen(view: LockView, front: Welcome) {
        val senses = rememberPhoneSenses()
        WelcomeScreen(
            front,
            WelcomeFacts(
                account = account.shownAs.orEmpty(),
                user = account.user.orEmpty(),
                now = LocalDateTime.now(),
                triesLeft = if (view.misses > 0) LockRules.triesLeft(view.misses, SettingsInUse.now.lockMisses) else null,
                keyProblem = if (view.phone.usable) null else "its fingerprint sensor is not ready. Save your fingerprint in the phone's Settings, then come back.",
                // P323: after a sign-out the person lands on "Request access", which draws only this: the sign-out's own
                // sentence. "Not finished" on whichever page is in front (a key that could not be cleared), always as the door
                // says it now: the desk's copy of it stays from its last try, also once the wipe has finished.
                // A key store without an answer is the lock page's matter only: with the app open nobody waits for its key.
                // And below Android 12 the lock page takes that sentence from its own look only, never the sign-up's copy of it.
                trouble = (view.trouble ?: AppKey.CHIP.takeIf { view.silent && !Session.isOpen } ?: desk.trouble?.takeIf { it != Account.SIGNOUT_UNFINISHED && !(it == AppKey.CHIP && front == Welcome.Unlock && lockedByALook()) }
                    ?: (door as? Door.Out)?.why?.takeIf { front == Welcome.RequestAccess || it == Account.SIGNOUT_UNFINISHED })
                    ?.let { if (it == Account.SIGNOUT_UNFINISHED && Account.storageFull) Account.SIGNOUT_STORAGE_FULL else it },
                busy = desk.busyWords,
                canSignIn = account.config.ready && desk.ready,
                server = account.config.host,
                appName = com.example.erp.core.AppName.shown(BuildConfig.APP_NAME),
                keyFor = if (front == Welcome.MakeAppKey) desk.enrolName else desk.name,
                problems = desk.problems,
                erases = desk.erases,
                pollMs = desk.pollMs,
                standIn = standIn,
                newKey = desk.newKey,
                oldKey = view.oldKey,
                offered = view.offered,
                checking = account.user != null && PhoneLock.hasKey(this),
                gate = if (front == Welcome.Working || (front is Welcome.Stuck && front.retry)) GateView(startWaitFailed, Recover.online, (door as? Door.Stuck)?.noAnswer == true) else null,
                faceLocked = desk.faceLocked,
                photosWaiting = desk.photosWaiting,
                tryKey = desk.tryKey,
                update = updates,
            ),
            WelcomeActions(
                requestAccess = { desk.startOver(keys) },
                send = { form -> desk.send(form, keys) },
                closeForm = { desk.form = false; desk.rekeyForm = null; desk.trouble = null },
                takePhoto = { done -> senses.photo.take(selfie = true, done) },
                checkAgain = { desk.poll(keys) },
                startAgain = { desk.startOver(keys) },
                requestAgain = { lock.forgetLoss(); desk.keyLost(); readLock() },
                makeKey = { touch(lock::make) },
                makeAppKey = { desk.makeAgain(keys) },
                unlock = { touch(lock::open) },
                signIn = { desk.signIn(keys) },
                // Test builds only (TestParts): the phone's browser, for a session made the old way.
                signInBrowser = if (TestParts.browserSignIn && account.config.ready) ::signIn else null,
                tryAgain = { starting { account.retry() } },
                signOut = ::signOut,
                // P172: from "Your key is gone" the lost key is forgotten first, as for "Ask for a new key".
                rekey = { reason ->
                    if (view.loss != null) {
                        lock.forgetLoss()
                        desk.keyLost()
                    }
                    desk.startOver(keys, Welcome.ReKey(reason))
                    readLock()
                },
                sendRekey = { form -> desk.rekey(form, keys) },
                faceCheck = desk::faceCheck,
                sendPhotosAgain = desk::sendFace,
                // Not beside an open question or a sign-out, as [touch].
                setUpAgain = {
                    if (!asking && !signingOut) {
                        lock.setUpAgain()
                        readLock()
                    }
                },
            ),
        )
        senses.Camera()
        // The re-key's camera while its cue lives (P172); the photos go to the server at once, never to a file.
        desk.cue?.let { PairCamera(it.cue, onPair = desk::face, onBack = desk::closeCamera) }
    }

    /** Test builds only: one failed and one complete trace, so the screen can be checked without a server. */
    private fun addSample(): Trace? = TestParts.sampleTraces(tracer)
}

private const val ASK_ALERTS = 7

/** P396: how often the app looks whether what is open is finished. */
private const val HOLD_LOOK_MS = 1_000L

/**
 * The closest pages to a closed app's battery and autostart switches, in order (b11): the app's own page (Battery,
 * and Autostart on Xiaomi), the battery optimisation list, Settings. Android's own battery question is asked once by
 * itself (P334, [batteryQuestion]), never by the buttons that open these pages.
 */
internal fun batteryPages(packageName: String): List<Intent> = listOf(
    Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, "package:$packageName".toUri()),
    Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS),
    Intent(Settings.ACTION_SETTINGS),
)

/** P317: where the text size picked on Display is kept, in the phone's display settings next to the Outdoor switches. */
internal const val TEXT_SIZE_KEY = "text-size"

/** P317: the text size picked on Display; Follow the phone when nothing is kept. */
internal fun keptTextSize(context: Context): TextSize = TextSize.from(displaySettings(context).getString(TEXT_SIZE_KEY, null))

/** The person's own Outdoor switch, for a page without the light sensor ([EraseActivity]). */
internal fun keptOutdoor(context: Context): Boolean = displaySettings(context).getBoolean("outdoor-forced", false)

/** The phone's display settings: the two Outdoor switches, the text size and what [BatteryAsk] and [AlertAsk] asked; nothing about a person, kept at sign-out. */
internal fun displaySettings(context: Context) = context.getSharedPreferences("display", Context.MODE_PRIVATE)
