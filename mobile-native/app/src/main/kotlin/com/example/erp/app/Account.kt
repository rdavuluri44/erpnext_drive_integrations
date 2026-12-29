package com.example.erp.app

import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit
import com.example.erp.core.Access
import com.example.erp.core.AccessWatch
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.ChatConnect
import com.example.erp.core.Door
import com.example.erp.core.Earlier
import com.example.erp.core.Grant
import com.example.erp.core.LockNumbers
import com.example.erp.core.LockRules
import com.example.erp.core.OpenWork
import com.example.erp.core.Outbox
import com.example.erp.core.Outcome
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.RequestProgress
import com.example.erp.core.Requests
import com.example.erp.core.Returned
import com.example.erp.core.Saver
import com.example.erp.core.SignIn
import com.example.erp.core.SignInConfig
import com.example.erp.core.SignInFailure
import com.example.erp.core.SelfUpdate
import com.example.erp.core.SignedDecision
import com.example.erp.core.Start
import com.example.erp.core.TokenAnswer
import com.example.erp.core.Tokens
import com.example.erp.core.Tracer
import com.example.erp.core.UpdateNews
import com.example.erp.core.UpdateOffer
import com.example.erp.core.UseMark
import com.example.erp.core.Transport
import java.security.SecureRandom
import java.time.LocalDateTime
import java.util.UUID
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** P396: what is finished before the pages follow a changed access: a fingerprint question, a face capture, a save on its way. */
internal val OPEN_WORK = OpenWork(SystemClock::elapsedRealtime)

/**
 * Who is signed in on this phone, and everything that follows from it: starting the sign-in, believing (or not)
 * the link that comes back, the tokens and their renewal, the server's start answer, and the wipe. The decisions
 * are the rules of `core` `SignIn` (its path table names the test of every path); this class carries them out.
 *
 * Where things are kept:
 * - the tokens and the server's last start answer: only in the safe, sealed under the fingerprint key. Read from
 *   there for every call, so a locked app holds no token in memory;
 * - a finished sign-in before the key exists ([fresh]) and the attempt in the browser: in memory only, gone with
 *   the app's process;
 * - who is signed in (the user ID and the name, `full_name`) and the three lock numbers: plain, because the door needs
 *   them before the fingerprint (the lock screen says whose key it is).
 *
 * Every function that talks to the server blocks: call it off the main thread.
 */
class Account(
    context: Context,
    val config: SignInConfig,
    private val appVersion: String,
    private val lock: PhoneLock,
    val tracer: Tracer,
    /** What a server would have sent for the settings while nobody is signed in: nothing (a test build: the stand-in's). */
    private val base: Map<String, Any?> = emptyMap(),
    private val wall: () -> Long = System::currentTimeMillis,
    /** A clock the person cannot set, for how long a sign-in may take. */
    private val running: () -> Long = SystemClock::elapsedRealtime,
    /**
     * Asks Google for this phone's delivery address and waits a few seconds; null for a build without the alert
     * service. Used at sign-out when the address is not known yet in this process.
     */
    private val askAddress: (() -> String?)? = null,
    /** S34: which start of the phone this is (its boot count); -1 when the phone does not say. */
    private val boot: () -> Int = { -1 },
    /** B46: whether the phone sets its clock by itself (`Settings.Global.AUTO_TIME`); off, its clock is not believed. */
    private val autoTime: () -> Boolean = { true },
    /** The app's own API client for [config]'s server; a test plays a refusal on it. */
    transport: (server: String, appVersion: String) -> HttpTransport = { server, version -> HttpTransport(server, version) },
    /** How long a call waits for a renewal another call has on its way ([renew]); a test sets a short one. */
    private val renewWaitMs: Long = RENEW_WAIT_MS,
    /** b137 (SD17): the wait before a decision answered `busy` is sent again by itself; a test waits nothing. */
    private val busyPause: (Long) -> Unit = Thread::sleep,
    /** P392: mail on this phone, asked for only when it is needed; a test its own. */
    private val mail: () -> MailLink = { MailLink.of(context) },
) {
    private val app = context.applicationContext
    private val prefs = app.getSharedPreferences(FILE, Context.MODE_PRIVATE)
    private val safe = Safe(app)
    /** The app's own API client: it alone sends `X-App-Version` (P158, P157), never a page the app shows. */
    private val http: HttpTransport? = if (config.ready) transport(config.server, appVersion) else null

    /** The outbox (core `Outbox`): this person's items only; a waiting own check-in goes with every write (OB7). */
    private val outbox = OutboxStore.of(app).also { store ->
        store.user = { user }
        // P331 (the review of ca72f927c): not once a sign-out is asked for: the header holds the waiting check-in itself (who, where, when).
        http?.pendingCheckIn = { if (signOutDue) null else store.pendingCheckIn() }
        // S10 (SD5): a decision's header: the kept one for its ID, the one made in this run, or signed now once.
        http?.signDecision = { method, id, body -> DECISIONS.header(method, id, body, user, store.clockOffsetS, store.decisionHeader(id) ?: again[id]) }
        http?.asksAccess = { access.asks(running()) } // P396
        // The team's marks without signal (b38, C12): sent per capture; the last ones before a role ends (G4). They go
        // with the sign-out, another person, a key erase and `no_access` only (TeamMarks), never with a withdrawal.
        store.senders = store.senders + (com.example.erp.core.TeamOffline.SYNC to com.example.erp.face.TeamMarks.Sender(app))
        teamAccount = this
        if (teamLastSync !in com.example.erp.face.PhoneFaces.beforeRoleWipe) com.example.erp.face.PhoneFaces.beforeRoleWipe += teamLastSync
    }

    private class Attempt(val state: String, val verifier: String, val startedAt: Long)

    private var attempt: Attempt? = null

    /** Tokens, and the start answer that came with them, that are not in the safe (yet): see the class's own words. */
    @Volatile
    private var fresh: Tokens? = null
    private var freshStart: String? = null

    /**
     * Whose [fresh] pair it is: the person the start answer named, or null while no start answer came for it yet. It
     * is sealed into the safe only beside that person's own data (owner's review, 30 Nov: the next person's pair could
     * be sealed beside the previous person's data).
     */
    private var freshOwner: String? = null

    /**
     * Set when [fresh] is a pair renewed while the app was locked: the key it belongs to. Once that key is gone (erased,
     * a fingerprint added), the pair is never used or sealed under the next key (second review, 1 Dec).
     */
    private var freshKey: String? = null

    /**
     * This phone's delivery address for alerts (Google's), when known: the phone's, not a person's. In memory only,
     * never written to a file, a trace or a log.
     */
    @Volatile
    private var alertAddress: String? = null

    /** The sign-in and the address the server last took for this phone, so it is told once per sign-in and address. */
    @Volatile
    private var alertsTold: Pair<Int, String>? = null

    /**
     * Held across "is it told yet?" and the registration's send, and by sign-out's removal: a registration can never
     * reach the server after the removal, and two threads never both send the first one.
     */
    private val alerts = Any()

    /** The last address sent to the server for alerts, whatever its answer (it may have arrived): what sign-out removes. */
    @Volatile
    private var alertsSent: String? = null

    /**
     * Held only to look at or set [renewal], never across the network; never while holding this object's own lock
     * (b59: a hung renewal held every signed call).
     */
    private val renewing = Any()

    /**
     * The one renewal on its way ([renew]), spending the pair whose access token is [from]. Joined on [from] alone (b59
     * review L1): a pair belongs to one sign-in, and a waiting call checks its own sign-in again after the wait.
     */
    private class Renewal(val from: String) {
        val done = java.util.concurrent.CountDownLatch(1)

        /** What a call says instead of "no connection" when this renewal got none: not safe, or paused (P216). */
        @Volatile
        var instead: Reply? = null
    }

    private var renewal: Renewal? = null

    /**
     * Which sign-in this is: changed by a wipe, an ending and every new sign-in. A call or renewal that was on its way
     * before the change writes and ends nothing when it comes back (review, 30 Nov: a renewal that answered after
     * sign-out put the old person's tokens back, or ended the next person's sign-in).
     */
    @Volatile
    private var generation = 0

    /**
     * `bootstrap` `granted` (Access G1 to G5): from the server's last start answer this run, in memory only; empty until
     * one comes, and after sign-out. Read again whenever the app comes to the front ([start]) and on any alert ([regrant]).
     */
    @Volatile
    var granted: List<Grant> = emptyList()
        private set(value) {
            field = value
            // S6 (b88): what waits on a receiver phone follows every start answer, wipe and ending of the sign-in (ReceiverInbox).
            ReceiverInbox.follow(app, value)
        }

    /** P396 (core [AccessWatch]): the number of what this person may do, of the last start answer. In memory only. */
    private val access = AccessWatch()

    /** P396: the start answer must be read again: an alert said so, or another answer's number did. */
    val accessOwed: Boolean get() = access.owed

    /** P396: told, from whichever thread, when [accessOwed] turned true; the open screen then reads the start answer. */
    @Volatile
    var onAccessOwed: () -> Unit = {}

    /** P396: the app came to the front: its next call also asks for the number. */
    fun accessFront() = access.front()

    /** P396: the alert `access_changed` came. It says nothing and gives nothing; a start answer decides ([start]). */
    fun accessAlert() {
        access.alert()
        onAccessOwed()
    }

    /** Goes up with every start answer that set [granted]: a reading on an alert that began before one is dropped. */
    private var grantedBy = 0L

    /** One reading on an alert at a time; alerts that come while it runs ask for none. */
    private val regranting = java.util.concurrent.atomic.AtomicBoolean(false)

    /** Which sign-in this is, for work that must not outlive it (the face part's contact and last sync, P135). */
    val signInNumber: Int get() = generation

    @Volatile
    var door: Door = Door.Out()
        private set

    /** Told after every change of [door], from whichever thread made it. */
    @Volatile
    var onChange: () -> Unit = {}

    /**
     * P353: the server took this phone and says alerts of this person wait for a retry (`waiting`, a count): the open
     * app reads its Inbox again, so what waits shows even before the alert arrives. From whichever thread registered.
     */
    @Volatile
    var onSendsWaiting: () -> Unit = {}

    /** Called at the end of every wipe: the sign-up's desk drops what it holds in memory ([SignupDesk]). */
    @Volatile
    var onWipe: (() -> Unit)? = null

    /**
     * P331: true from the tap on "Sign out" ([beginSignOut]) until the phone is wiped. The process's, not one screen's
     * (the owner's review of 259da64e4): on Android 9 to 11 Back ends the screen, and the next one must not show the work
     * screens, nor read or ask for the lock, in the middle of the wipe.
     */
    var signingOut by mutableStateOf(false)
        private set

    /** The tap, on the main thread: false when a sign-out runs already. [signOutEnded] follows, however it ends. */
    fun beginSignOut(): Boolean {
        if (signingOut) return false
        signingOut = true
        SignInJar.endAll() // P392: no chat or mail sign-in goes on beside a sign-out
        return true
    }

    /** On the main thread, in one step with the reading of the screen then in use ([onChange]): no sign-out runs any more. */
    fun signOutEnded() {
        Handler(Looper.getMainLooper()).post {
            signingOut = false
            onChange()
        }
    }

    /**
     * P331 (the owner, 22 Dec 2026): the reports' notice is due: someone is signed in in a build that sends reports (it
     * has a [contact]) and has not tapped OK yet on today's text, which names the daily speed record (P336, the owner and
     * the MD, 23 Dec 2026): an OK on the text before it does not count, so that person sees the notice once more. Kept
     * with the person's data: the wipe takes it, as everything of theirs.
     */
    fun reportsNoticeDue(contact: String = reportsContact): Boolean =
        contact.isNotEmpty() && door is Door.In && !prefs.getBoolean(SPEED_NOTICE, false)

    /**
     * P331: phone reports may be taken and sent: the build names whom to ask ([reportsContact]) and this person has read
     * the notice, also as it was before P336 (its words about the reports are the same). Not asked of [door]: a sign-in
     * changing meanwhile must never let one report through before the OK.
     */
    fun reportsAllowed(): Boolean = reportsContact.isNotEmpty() && prefs.getBoolean(REPORTS_NOTICE, false)

    /** The person tapped OK on the reports' notice: only from here on is anything taken or sent; what is kept goes now. */
    fun reportsNoticeRead() {
        prefs.edit(commit = true) {
            putBoolean(REPORTS_NOTICE, true)
            putBoolean(SPEED_NOTICE, true)
        }
        PhoneReports.afterStart(app)
    }

    /** P331: a sign-out is asked for and its wipe is not done (it runs now, or failed at this start). */
    val signOutDue: Boolean get() = signOutDue(app)

    private fun show(next: Door) {
        door = next
        onChange()
    }

    /** The ID of the person whose data this phone holds; null when it holds nobody's. Not a secret. */
    val user: String? get() = prefs.getString(USER, null)

    /**
     * P331 (Opus review of ff313ac48): the sign-in's number and its person in one read, under the lock every change of
     * them takes (a new sign-in, [use], [wipe], [ended]). Null unless the door is In and the pair in use is that
     * person's: a new sign-in's pair waiting for its start answer is nobody's yet (the number is already the new one,
     * [user] still the earlier person).
     */
    @Synchronized
    fun signedInAs(): Pair<Int, String>? {
        if (door !is Door.In) return null
        val who = user ?: return null
        if (fresh != null && freshOwner != who) return null
        return generation to who
    }

    /**
     * Whose key this phone holds, as the lock screen says it before unlocking (MD hand test, 1 Dec): the person's name
     * from the start answer (`full_name`), else the sign-in address. Wiped with the rest at sign-out.
     */
    val shownAs: String? get() = prefs.getString(NAME, null) ?: user

    /** The lock numbers kept for the door (S23); null before the first start answer. */
    val keptLock: LockNumbers?
        get() = if (prefs.contains(AWAY)) LockNumbers(prefs.getInt(AWAY, 0), prefs.getInt(MISSES, 0), prefs.getInt(OFFLINE, 0)) else null

    /** A finished sign-in waits in memory for the key to be made. */
    val waiting: Boolean get() = fresh != null

    /**
     * B70 for a renewal (MD, 9 Dec, A): the server's last word, kept in plain prefs (yes or no, not secret), so a renewal
     * after a restart, before any start answer, follows it. Gone with every wipe (sign-out, another person, through
     * [wipe]), with `account_disabled`, and at the next sign-in (a key erase signs the person in again; the exchange
     * itself always takes the default). `no_access` keeps it, as it keeps the tokens.
     */
    private fun unauthorizedClientEnds(): Boolean = SettingsInUse.now.signoutOnUnauthorizedClient || prefs.getBoolean(SIGNOUT_ON_UNAUTHORIZED_CLIENT, false)

    /** The settings at the door, before anyone opened the app: nobody's, with the kept lock numbers where stricter. */
    fun doorSettings(): AppSettings = AppSettings.parse(base + LockNumbers.of(AppSettings.parse(base).settings).stricter(keptLock).asSettings()).settings

    private fun id() = UUID.randomUUID().toString()

    private fun secret() = SignIn.secret(ByteArray(32).also { SecureRandom().nextBytes(it) })

    /**
     * The pair in use. Nothing while the app is locked (owner's review, 30 Nov: a renewal that answered after the app
     * locked left its pair handed out from memory); a pair waiting in memory then waits only for [settle]. Before the
     * phone's key exists, the first sign-in's pair is the one in memory.
     */
    private fun tokens(): Tokens? = if (wipeDue(app) || (PhoneLock.hasKey(app) && !Session.isOpen)) null else waitingPair() ?: Tokens.parse(safe.get(TOKENS))

    /** [fresh], unless it was renewed under a key that is gone since. */
    private fun waitingPair(): Tokens? = fresh?.takeIf { freshKey == null || freshKey == PhoneLock.keyId(app) }

    /**
     * S1, S7: a new attempt. The address for the phone's browser, or null for a build that can sign in nowhere
     * (S29). An earlier attempt is worthless from here on.
     */
    @Synchronized
    fun begin(): String? {
        if (!wipeCleared()) return null
        val made = Attempt(secret(), secret(), running())
        val address = SignIn.authorise(config, made.state, made.verifier)
        if (address == null) {
            show(Door.Out(SignInFailure.NOT_SET_UP.sentence))
            return null
        }
        attempt = made
        show(Door.Out(started = true))
        return address
    }

    /** The phone could not open the address (no browser): the attempt is dropped. */
    @Synchronized
    fun notStarted() {
        attempt = null
        show(Door.Out(SignInFailure.NO_BROWSER.sentence))
    }

    /**
     * The app's own sign-in (P82, [SignupDesk]) stopped before its return: the attempt is dropped and [why] is shown
     * (null: the person cancelled the fingerprint; nothing to say).
     */
    @Synchronized
    fun stopped(why: String?) {
        attempt = null
        if (door !is Door.In) show(Door.Out(why))
    }

    /**
     * Before a key is made for [user] (P82 enrolment): the data of a different person on this phone is wiped first,
     * the lock's key too, as at a sign-in (S24). The user names are mail addresses: compared without case.
     * Assumed, and for the server's owner to confirm: the sign-in service's user name (the registration's
     * `user.name`) is always the ERP's user ID. Where they differ, the same person's data is wiped here. b121: nothing on
     * the phone maps one to the other (the registration carries only the sign-in service's user name, the start answer
     * only the ERP's user ID), so this stays strict until the server gives the sign-in user name.
     * b121: the earlier person is signed out here too (the door Out). The wipe took the tokens; a door still "In" kept the
     * app's screens up for nobody (Cockpit "signed out", This phone the earlier person) and hid the key being made.
     */
    @Synchronized
    fun forgetEarlier(user: String): Boolean {
        // P323 (Opus re-review of a508a5c75, 1): a wipe left unfinished is finished first; still unfinished, no key is made.
        if (!wipeCleared()) return false
        val kept = this.user ?: return true
        if (samePerson(kept, user)) return true
        if (!wipe()) {
            show(Door.Out(SIGNOUT_UNFINISHED))
            return false
        }
        show(Door.Out())
        return true
    }

    /** A link opened the app. Believed only as the one return of the attempt in progress (S1 to S10). */
    fun returned(link: String) {
        // A link for another address is not a return at all: it leaves the attempt in progress alone (review, 30 Nov:
        // any app could end a real sign-in with a stray link).
        if (!link.startsWith(config.returnAddress + "?")) return
        val pending = synchronized(this) { attempt }
        val checked = SignIn.checkReturn(config, pending?.state, pending?.startedAt ?: 0, running(), link)
        // Not this attempt's own return (a wrong state, a damaged link): the attempt stays in progress, as for a stray
        // link (owner's review, 30 Nov: another app could cancel a sign-in with an explicit intent).
        if (pending != null && checked is Returned.Refused && checked.why == SignInFailure.WRONG_LINK) return
        // Taken out only now that it is this attempt's own: one attempt, one return.
        val made = synchronized(this) { if (attempt === pending) attempt.also { attempt = null } else null }
        // Two returns at once: the other one took the attempt and is signing in; this one says nothing (second review).
        if (checked is Returned.Code && pending != null && made == null) return
        val http = http
        if (checked !is Returned.Code || made == null || http == null) {
            // A link nobody asked for changes nothing for a person who is signed in (S4).
            if (made != null || door is Door.Out) show(Door.Out(((checked as? Returned.Refused)?.why ?: SignInFailure.NOT_SET_UP).sentence))
            return
        }
        // P323 (Opus re-review of a508a5c75, 1): a wipe left unfinished is finished first; still unfinished, no sign-in.
        if (!wipeCleared()) return
        show(Door.Busy)
        // B70 (MD, 9 Dec, A): a new sign-in starts from the default; the kept switch is the last sign-in's.
        prefs.edit(commit = true) { remove(SIGNOUT_ON_UNAUTHORIZED_CLIENT) }
        val answer = SignIn.tokens(http.form(SignIn.TOKEN, SignIn.form(SignIn.exchangeForm(config, checked.code, made.verifier)), id(), streamed = true), wall(), unauthorizedClientEnds = false)
        if (answer !is TokenAnswer.Got) {
            show(Door.Out(SignIn.failure(answer)?.sentence)) // S6, S28
            return
        }
        // In memory until the server said who this is: nothing of a sign-in is written beside another person's data.
        synchronized(this) {
            generation++
            fresh = answer.tokens
            freshOwner = null // nobody's until the start answer names the person
            freshKey = null
        }
        start()
    }

    /** Every call of the app: it carries the token, and a refusal is one renewal away from "signed out" (S11 to S15). */
    val transport = Transport { method, args, trackingId -> signedCall(method, args, trackingId, read = false) }

    /** P384: what the last start answer says about updates of the app; about the app, not the person. */
    @Volatile
    var update: UpdateNews? = null
        private set

    /** P384: the release's file over this app's one connection; the page is public, so no token goes with it. */
    internal fun updateApp(offer: UpdateOffer, work: UnsentWork, mobileData: Boolean, anyway: Boolean) {
        http?.let { AppUpdate.start(app, it, offer, work, mobileData, anyway) }
    }

    /**
     * P384 (U40): the start answer asked for again, for what it says about updates. True: there is one now, in [update]; also
     * while the app is locked, where nothing can be asked and the last one is all there is.
     */
    internal fun askUpdate(): Boolean {
        if (!Session.isOpen) return true
        val before = update
        start(byItself = true)
        return update !== before // every start answer makes its own, also when it says the same
    }

    /** The same for calls that only read: sent as GET (see [HttpTransport.callAs]). */
    val reader = Transport { method, args, trackingId -> signedCall(method, args, trackingId, read = true) }

    /**
     * [transport] and [reader] bound to the sign-in numbered [made] (P135's face part): once that sign-in has ended
     * (signed out, another person) every call answers 401 and nothing is sent under the next person's tokens.
     */
    fun transportFor(made: Int) = Transport { method, args, trackingId -> signedCall(method, args, trackingId, read = false, expect = made) }
    fun readerFor(made: Int) = Transport { method, args, trackingId -> signedCall(method, args, trackingId, read = true, expect = made) }

    /**
     * The last start answer kept in the safe, as plain values: what an own check-in without signal needs (the sites, the
     * person). Null while locked or signed out. Past the offline hours no screen shows it (the door decides).
     */
    fun keptStart(): Map<String, Any?>? = if (tokens() == null) null else (freshStart ?: safe.get(START))?.let(::startMap)

    /** True while someone is signed in and the app shows their screens. */
    val signedIn: Boolean get() = door is Door.In

    private fun signedCall(method: String, args: Map<String, String?>, trackingId: String, read: Boolean, expect: Int? = null): Reply {
        // P319: the sign-in's number last, so a wipe between these reads leaves the others old and nothing is kept.
        val begun = Begun(PhoneLock.keyId(app), outbox.erasures, expect ?: generation)
        // P396: a screen's own save (the outbox and the background sends name their sign-in, [expect]) ends before pages go.
        val save = !read && expect == null
        if (save) OPEN_WORK.begin()
        try {
            val reply = if (read) signedOnce(method, args, trackingId, read = true, expect = expect) else noted(method, args, trackingId, expect)
            if (read || !SignedDecision.resends(method, args)) return reply
            return decided(method, args, trackingId, reply, begun)
        } finally {
            if (save) OPEN_WORK.end()
        }
    }

    /**
     * SD22: one send, whoever asks for it (a screen's own retry, a try after `busy`): a kept change of `SignedDecision.NO_LATE`
     * is noted as "may have left" first; otherwise it is not sent, so "not made" is never said of a change that was made.
     * [header]: a try after the first goes with the signature it was first sent with ([again]).
     */
    private fun noted(method: String, args: Map<String, String?>, trackingId: String, expect: Int?, header: String? = null): Reply {
        val id = args["request_id"] ?: trackingId
        if (method in SignedDecision.NO_LATE && !outbox.leaving(id)) return Reply.NoConnection("the send could not be noted on the phone", kept = outbox.keptDecision(id) != null)
        if (header == null) return signedOnce(method, args, trackingId, read = false, expect = expect)
        again[id] = header
        try {
            return signedOnce(method, args, trackingId, read = false, expect = expect)
        } finally {
            again.remove(id)
        }
    }

    /**
     * SD5, SD17: the signatures of the tries on their way now, by request ID. The outbox may finish the kept decision during the
     * wait and forget its signature ([Decisions.done]); the try then goes neither unsigned nor with the next question's.
     */
    private val again = java.util.concurrent.ConcurrentHashMap<String, String>()

    /**
     * P319 (Opus B1): under what a decision began. Its later tries go only under the same sign-in ([signIn]). It is kept only
     * while the phone still holds that person's things ([stillTheirs]): the lock's key ([keyId]) and the outbox ([erasures])
     * are the same. Never by [signIn]: the server ending a sign-in moves it too, and there the decision stays.
     */
    private class Begun(val keyId: String?, val erasures: Int, val signIn: Int)

    /** No sign-out asked for or done since, and no erase of the outbox done or due (`no_access`, `account_disabled`). */
    private fun stillTheirs(begun: Begun) =
        !signOutDue && PhoneLock.keyId(app) == begun.keyId && outbox.erasures == begun.erasures && !eraseDue

    /**
     * [OutboxStore.keepDecision], asked and written under this account's lock: [wipe] and this class's erases of the outbox
     * hold it from their first step to their last, so none fits between the two. The order is theirs: this lock, then the
     * outbox's, then the open safe's; nothing that holds one of those asks for this one. Asked before the lock too, so
     * nobody waits here for a wipe that hangs. The lock's own erase ([PhoneLock], 5 misses) does not hold it: what is
     * written beside it is sealed with the lost key, and a new key starts with an empty safe.
     */
    private fun keepFor(begun: Begun, method: String, args: Map<String, String?>, requestId: String, header: String): Boolean =
        stillTheirs(begun) && synchronized(this) { stillTheirs(begun) && outbox.keepDecision(method, args, requestId, header) }

    /**
     * S10 (core `SignedDecision`): after a signed decision's answer. SD9: `signature_used` while `request_status` says
     * it was carried out: the same call once more gives its first answer (that answer too may be lost: kept as below);
     * SD12: `not_received` is not final while a slow first call may still run (the server answers the same then): kept
     * like `in_progress`; closed with [SignedDecision.USED_LOST_CODE] only once the first send is older than
     * [SignedDecision.USED_LOST_AFTER_MS]. Not carried out yet: kept like `in_progress`, sent again by itself with the same ID and header. SD6: a lost
     * answer, no signal or a busy server: kept in the outbox with its header, and said so ([Reply.kept]). A decision
     * sent without a header (none was made) is not kept.
     */
    private fun decided(method: String, args: Map<String, String?>, trackingId: String, reply: Reply, begun: Begun): Reply {
        val expect = begun.signIn
        val requestId = args["request_id"] ?: trackingId
        DECISIONS.answered(requestId, reply) // SD22: whether it may have left the phone
        val header = DECISIONS.made(requestId) ?: outbox.decisionHeader(requestId) ?: return reply
        var answer = reply
        val hours = SettingsInUse.windows.hours(method, args)
        // SD17 (b137): `busy` is never final: the same request with the same header again by itself, then kept (SD6).
        // Kept in the outbox before the first wait, so a stopped app loses nothing (a second send of the same request ID
        // is done once by the server); a final answer here takes out what this call kept (the outbox's own item stays).
        // P311 (SD15): a kind with 0 hours is sent again online only, never kept.
        // Coordinator, P319 review: already kept (the outbox's own send): no waits; it stays kept for the next pass, so
        // the outbox's run (SendBox.sending) never holds the send-only job or the big transfers for those seconds.
        val inOutbox = outbox.keptDecision(requestId) != null
        var tries = 0
        var usedAsked = false
        var keptHere = false
        while (true) {
            if (answer is Reply.Answer && answer.fields["code"] == SignedDecision.USED) {
                // SD9 runs once per call: a second `signature_used` is kept like `in_progress`.
                if (usedAsked) return kept(method, args, requestId, header, answer, begun)
                usedAsked = true
                val status = Requests.status(signedOnce(Requests.STATUS, Requests.statusArgs(requestId), id(), read = true, expect = expect))
                // SD12 (the outbox's own clocks, corrected as its deadlines): still not received long after the first send (the server's abandoned-call time has passed): it can
                // never pass, so it is closed once. Sooner, a slow first call may still be running: kept like `in_progress`.
                if (status?.state == RequestProgress.NOT_RECEIVED && outbox.usedLost(requestId)) {
                    if (keptHere) outbox.remove(requestId)
                    return Reply.Answer(answer.status, SignedDecision.USED_LOST, mapOf("code" to SignedDecision.USED_LOST_CODE))
                }
                if (status?.state != RequestProgress.DONE) return kept(method, args, requestId, header, answer, begun)
                answer = noted(method, args, trackingId, expect, header)
                continue
            }
            if (!SignedDecision.busy(answer) || inOutbox || tries >= SignedDecision.BUSY_TRIES) break
            if (tries == 0) keptHere = hours > 0 && outbox.keptDecision(requestId) == null && keepFor(begun, method, args, requestId, header)
            busyPause(SignedDecision.BUSY_WAIT_MS * ++tries)
            answer = noted(method, args, trackingId, expect, header)
        }
        if (SignedDecision.keeps(answer)) return kept(method, args, requestId, header, answer, begun)
        if (!keptHere) return SignedDecision.onlyWithSignal(answer, hours)
        // Opus b137: what this call kept goes only on an answer final by the outbox's own rule (done, or a coded
        // refusal that lasts); anything else (locked or signed out, a gateway's page, an unsafe connection) stays kept.
        // Opus S2: a 401 is about the sign-in, whatever its code: never final here. What an erase or a sign-out took
        // meanwhile (`account_disabled` too) is not said to be kept.
        val final = answer is Reply.Answer && answer.status != 401 && (answer.status in 200..299 || Outbox.lasting(method, answer.fields["code"], answer.frappe))
        if (!final) return if (!stillTheirs(begun)) answer else when (answer) {
            is Reply.Answer -> answer.copy(kept = true)
            is Reply.NoConnection -> answer.copy(kept = true)
            is Reply.Unsafe -> answer
        }
        outbox.remove(requestId)
        return answer
    }

    /** SD6: [reply] kept in the outbox with its [header] and said so; as it was when the outbox cannot keep it, or not for them any more ([keepFor]). */
    private fun kept(method: String, args: Map<String, String?>, requestId: String, header: String, reply: Reply, begun: Begun): Reply {
        // P311 (SD15): a kind with 0 hours is never kept; said so in the phone's own words.
        val hours = SettingsInUse.windows.hours(method, args)
        if (hours == 0) return SignedDecision.onlyWithSignal(reply, hours)
        if (!keepFor(begun, method, args, requestId, header)) return reply
        return when (reply) {
            is Reply.NoConnection -> reply.copy(kept = true)
            is Reply.Answer -> reply.copy(kept = true)
            is Reply.Unsafe -> reply
        }
    }

    private fun signedOnce(method: String, args: Map<String, String?>, trackingId: String, read: Boolean, expect: Int? = null, start: Boolean = false): Reply {
        val http = http ?: return Reply.NoConnection("no server address is set in this build")
        val mine = generation
        // P336: a sign-out's exception ([heldBack]) is the reports' alone, never the speed batch's in the same call.
        val held = if (method == PhoneReports.METHOD && args["kind"] == Speed.KIND) Speed.KIND else method
        if (expect != null && expect != mine) return Reply.Answer(401)
        // Nothing is sent for nobody: locked, or signed out.
        val first = usable(mine, held) ?: return Reply.Answer(401)
        val reply = http.callAs(first.access, method, args, trackingId, read, start, stillGoes(held, mine))
        if (!start) compared(method, reply, mine)
        if (reply !is Reply.Answer || reply.status != 401) return reply
        // DA-1 (the owner, #225; PR #286): the account switched off (rule 7: deactivation): no renewal, all of it goes.
        if (refusalCode(http, first, reply.fields["code"], read) == ACCOUNT_DISABLED) return reply.also { disabled(mine) }
        // The server refused the token although the clock said it was good: one renewal, the call once more (S12).
        // A renewal without an answer keeps the sign-in (S14), so the call is "no connection", never "signed out".
        // A call of a sign-in that changed meanwhile answers as refused, never as "no connection" to try again.
        // A renewal refused as not safe is said as such, never as "no connection" (the sign-in stays, nothing is wiped).
        var instead: Reply? = null
        val second = renew(first, mine) { instead = it } ?: return if (generation != mine || tokens() == null) reply else instead ?: Reply.NoConnection("the renewal got no answer")
        // Another sign-in began meanwhile: this call was this person's and is never sent under the next one's pair
        // (owner's review, 30 Nov: A's selfie and place under B's account).
        if (heldBack(held) || generation != mine) return reply
        val again = http.callAs(second.access, method, args, trackingId, read, start, stillGoes(held, mine))
        // S15: never a loop. Opus B1: the second 401's own code decides, as the first's.
        // P216 (S9): an ending code (`refresh_reused`, a pair a grace revoked used again) ends it with its own reason.
        if (again is Reply.Answer && again.status == 401) refusalCode(http, second, again.fields["code"], read).let { if (it == ACCOUNT_DISABLED) disabled(mine) else endedBy(mine, it) }
        return again
    }

    /** P396: the number that came with an answer the app read anyway; the start answer's own is read in [use]. */
    private fun compared(method: String, reply: Reply, mine: Int) {
        if (reply !is Reply.Answer || reply.status !in 200..299 || generation != mine) return
        val number = reply.fields[AccessWatch.FIELD]?.takeIf { method == SignIn.BOOTSTRAP } ?: reply.access ?: return
        if (access.heard(number, running())) onAccessOwed()
    }

    /**
     * One face file into [part] (P135; [HttpTransport.fetch]), signed like every call: a refused token is renewed
     * once, and a file of a sign-in that changed meanwhile is never asked under the next one's pair.
     */
    fun fetch(method: String, args: Map<String, String?>, part: java.io.File, size: Long, progress: (Long) -> Unit, expect: Int? = null, seen: (((String) -> String?, Long) -> Unit)? = null): Fetched =
        // b58 (core `Lanes` L6, L7): a big transfer (lane 4): one at a time, paused while waiting attendance is being sent
        // or the server asked to wait. Not for marks that merely wait (no signal, or refused for now): those may wait for
        // hours, and a run starts at every unlock, return and new network anyway.
        APP_LANES.big({ outbox.sending }) { fetchNow(method, args, part, size, progress, expect, seen) }

    private fun fetchNow(method: String, args: Map<String, String?>, part: java.io.File, size: Long, progress: (Long) -> Unit, expect: Int?, seen: (((String) -> String?, Long) -> Unit)?): Fetched {
        val http = http ?: return Fetched.Lost("no server address is set in this build")
        val mine = generation
        if (expect != null && expect != mine) return Fetched.Refused(401, null)
        val first = usable(mine, method) ?: return Fetched.Refused(401, null)
        val got = http.fetch(first.access, method, args, part, size, id(), progress, stillGoes(method, mine), seen)
        if (got !is Fetched.Refused || got.status != 401) return got
        if (got.code == ACCOUNT_DISABLED) return got.also { disabled(mine) } // DA-1, as in [signedCall] (a GET: its code comes)
        var instead: Reply? = null
        val second = renew(first, mine) { instead = it } ?: return if (generation != mine || tokens() == null) got else (instead as? Reply.Unsafe)?.let { Fetched.Unsafe(it.clock) } ?: Fetched.Lost("the renewal got no answer")
        if (heldBack(method) || generation != mine) return got
        val again = http.fetch(second.access, method, args, part, size, id(), progress, stillGoes(method, mine), seen)
        if (again is Fetched.Refused && again.status == 401) if (again.code == ACCOUNT_DISABLED) disabled(mine) else endedBy(mine, again.code)
        return again
    }

    /**
     * One picture of the signed-in person's server (cleanup 2.40: `entry_photo`), in memory only; null when there is
     * none. The token is renewed ahead of time by the clock, like every call ([usable]), but never on a 401: a refusal
     * is no picture, and nothing is renewed or ended for it (the screens' own calls do that). A picture of a sign-in
     * that changed meanwhile is never handed on.
     */
    fun picture(method: String, args: Map<String, String?>, refused: (Reply.Answer) -> Unit = {}): ByteArray? {
        val http = http ?: return null
        val mine = generation
        val first = usable(mine, method) ?: return null
        return http.picture(first.access, method, args, id(), stillGoes(method, mine), refused)?.takeIf { generation == mine }
    }

    /**
     * DA-1: a 401 says the account is switched off. A write's 401 often comes without its body (the phone's HTTP code
     * drops it on a streamed POST), so a write's 401 not saying `account_disabled` is followed by one GET with the same token, the
     * start call (`require_user`), and its code decides (Opus M1). Once per refusal, never a loop; nothing else is read.
     */
    /** The 401's code that decides: the call's own, or for a write the start call's (b87: an ending code too, P216). */
    private fun refusalCode(http: HttpTransport, with: Tokens, code: String?, read: Boolean): String? {
        // Opus M-1: a write's 401 with any other code (a header's `invalid_token`) is read once as well.
        if (read || code == ACCOUNT_DISABLED) return code
        val probe = http.callAs(with.access, SignIn.BOOTSTRAP, emptyMap(), id(), read = true, start = true)
        return (probe as? Reply.Answer)?.takeIf { it.status == 401 }?.fields?.get("code")
    }

    /**
     * P331 (the owner's agent's review of a697b1608; the review of b33d59e38): from the tap on "Sign out" to the end of its
     * wipe nothing goes under this sign-in but the phone reports' last try (never the speed batch, P336); the person was told that what waits is erased.
     * Asked just before every single call ([usable], and again after a renewal), so a sender that makes two calls for one
     * item stops between them too. A call held back here answers 401, as for nobody; one held back only when its turn comes
     * ([stillGoes], at the connection's gate) says "no connection". Either way what waits stays for the wipe. The start
     * call still goes: it carries no work, and after a wipe that failed a new sign-in needs it to be wiped for ([use]).
     * The sign-out's own calls to the server ([tellServer]) do not pass here.
     */
    private fun heldBack(method: String) = signOutDue && method != PhoneReports.METHOD && method != SignIn.BOOTSTRAP

    /** The pair for one call of [method] now; null: nothing is sent. */
    private fun usable(mine: Int, method: String): Tokens? = usable(mine)?.takeIf { stillGoes(method, mine)() }

    /**
     * Asked again by the connection when the request leaves: a call may have waited a minute for its turn (P333). The mark
     * first, then the sign-in: a wipe clears the mark last.
     */
    private fun stillGoes(method: String, mine: Int): () -> Boolean = { !heldBack(method) && generation == mine }

    private fun usable(mine: Int): Tokens? {
        // Read, then checked: a bound call never goes out with a later person's token.
        val now = tokens()?.takeIf { generation == mine } ?: return null
        // By the phone's clock only: no server has refused anything yet. ([SignIn.renewDue] is false without a
        // renewal token, so the clock alone never reaches the ending in [renew]; an ending there keeps the faces.)
        return if (SignIn.renewDue(now, wall())) renew(now, mine, serverSaid = false) ?: tokens()?.takeIf { generation == mine } else now
    }

    /**
     * One renewal at a time: two calls must never both spend the same renewal token. Null: none was made. The renewal's
     * network call holds no lock (b59): a call that finds one on its way for the same pair waits for it, at most
     * [renewWaitMs], and then takes what is stored (the new pair, or nothing: "no answer", the sign-in stays). The
     * renewal itself ends within its own time limit ([CallLimits]), so the next one can start after it.
     */
    /**
     * [instead]: told what the call says when the renewal got no pair: refused as not safe ([Reply.Unsafe]), or the app
     * paused by the server ([PAUSED_REPLY], P216); the sign-in stays (S14).
     */
    private fun renew(old: Tokens, mine: Int, serverSaid: Boolean = true, instead: (Reply) -> Unit = {}): Tokens? {
        val http = http ?: return null
        var refresh: String? = null
        var now: Tokens? = null
        val (mineToRun, other) = synchronized(renewing) {
            // The sign-in the call belongs to has ended meanwhile: no pair of the next one is handed to it.
            if (generation != mine) return null
            val kept = tokens() ?: return null
            if (kept.access != old.access) return kept // another call of this same sign-in renewed it in the meantime
            now = kept
            refresh = kept.refresh
            val running = renewal?.takeIf { it.from == kept.access }
            if (running != null || refresh == null) null to running
            else Renewal(kept.access).also { renewal = it } to null
        }
        if (other != null) {
            // Another call is renewing this pair: never a second renewal beside it (both would spend one renewal token).
            try {
                other.done.await(renewWaitMs, java.util.concurrent.TimeUnit.MILLISECONDS)
            } catch (e: InterruptedException) {
                // b59 review SF2: stopped while waiting: "no answer" as for a wait past its time (the pair only if it changed).
                Thread.currentThread().interrupt()
            }
            other.instead?.let(instead)
            // What it stored, read again as any call reads it (locked, ended, another person: nothing).
            return tokens()?.takeIf { generation == mine && it.access != old.access }
        }
        if (mineToRun == null) {
            // Nothing to renew with: the sign-in ends; the faces stay (only `account_disabled` and the server's ending
            // codes take them, DA-1, b93).
            ended(mine, serverSaid = serverSaid)
            return null
        }
        try {
            return renewOn(http, now!!, refresh!!, mine, mineToRun, instead)
        } finally {
            synchronized(renewing) { if (renewal === mineToRun) renewal = null }
            mineToRun.done.countDown()
        }
    }

    /** The renewal's own call and what follows from its answer; [renewal] is this one, kept until it returns. */
    private fun renewOn(http: HttpTransport, now: Tokens, refresh: String, mine: Int, run: Renewal, instead: (Reply) -> Unit): Tokens? =
        when (val answer = SignIn.tokens(http.form(SignIn.TOKEN, SignIn.form(SignIn.renewForm(config, refresh)), id()), wall(), before = now, unauthorizedClientEnds = unauthorizedClientEnds())) {
            is TokenAnswer.Got -> {
                val kept = synchronized(this) {
                    // Signed out, ended or someone else signed in while it was on its way: the pair is nobody's now.
                    if (generation != mine) return@synchronized false
                    // The server has already replaced the pair. If the app locked meanwhile and the safe takes
                    // nothing, the new pair waits in memory for the next opening instead of being lost.
                    if (fresh != null || !safe.put(TOKENS, answer.tokens.sealed())) {
                        // The pair renewed for the recorded person, unless a waiting sign-in's owner is still unknown.
                        if (fresh == null) {
                            freshOwner = user
                            freshKey = PhoneLock.keyId(app)
                        }
                        fresh = answer.tokens
                    }
                    true
                }
                if (kept) answer.tokens
                else {
                    // Told to the server, so the pair cannot be used by anyone; without an answer it runs out.
                    http.form(SignIn.REVOKE, SignIn.form(mapOf("token" to answer.tokens.access, "client_id" to config.clientId)), id(), bearer = answer.tokens.access)
                    null
                }
            }
            TokenAnswer.Refused -> {
                ended(mine) // S13
                null
            }
            is TokenAnswer.Ended -> {
                // P216 (S9): the server ended this sign-in (`refresh_reused`, `sign_in_ended`, `sign_in_expired`). As S13,
                // with the server's reason; the unsent work stays sealed on the phone for the next sign-in. b93 (MD, 11 Dec):
                // a sign-out for safety takes the downloaded workers' faces too.
                ended(mine, answer.why, faces = true)
                null
            }
            is TokenAnswer.NoAnswer -> {
                (answer.unsafe ?: PAUSED_REPLY.takeIf { answer.paused })?.let { run.instead = it; instead(it) }
                // P216 (S9) `refresh_raced`: another request of this sign-in got the new pair: the stored one, read again;
                // none stored is "no answer" as below (tried again later, never a sign-out).
                if (answer.raced) tokens()?.takeIf { generation == mine && it.access != now.access }
                else null // S14: the server did not say no
            }
        }

    /**
     * DA-1 (the owner, #225; PR #286): a 401 with `account_disabled`: the account is switched off (rule 7: deactivation). As
     * [ended], and the unsent work goes too (as `no_access`), and the person is told how much.
     */
    @Synchronized
    private fun disabled(of: Int) {
        if (of != generation) return
        val (chat, times) = counted()
        val erased = eraseOutbox(now = sum(chat, times))
        // BG-1: the send copies, the token and the job go now, also while locked (the outbox's own erase may wait for it).
        SendSafe.wipe(app)
        grantedBy++
        prefs.edit(commit = true) { remove(SIGNOUT_ON_UNAUTHORIZED_CLIENT) }
        ended(of, SignInFailure.NOT_ALLOWED, faces = true)
        if (erased != 0) show(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + Outbox.erasedWords(erased)))
    }

    /** S-b: the unsent work goes now; while locked, at the next opening ([opened]), never uncounted. How many went now ([Outbox.UNCOUNTED]: it could not be read). [now], [withOutbox]: see [forgetUnsent]. */
    private fun eraseOutbox(now: Int, withOutbox: Int = 0): Int = forgetUnsent(now, withOutbox) ?: 0.also { noteErase() }

    /**
     * P370: an erase is due from now on, under a number of its own ([eraseDue]), beside those not finished: a storage
     * that refuses this write keeps the earlier note, so the next erase must mark that one's numbers as done too. Only what
     * the safe says is done leaves the note (locked: nothing), so it does not grow with each refusal on a full phone.
     */
    private fun noteErase() = writeNote(dueErases() - erasesDone().orEmpty() + id())

    /**
     * P370: done numbers the storage may still hold: it refused the write that took them out of the note. A key erase takes
     * the safe's word that they are done ([ERASE_DONE]), so this run keeps it too, and [finishErase] writes it again.
     */
    @Volatile
    private var stillStored = emptySet<String>()

    @SuppressLint("UseKtx") // the suggested form hides whether the note was written
    private fun writeNote(numbers: Set<String>) {
        val before = dueErases() + stillStored
        val edit = prefs.edit().apply { if (numbers.isEmpty()) remove(ERASE_DUE) else putString(ERASE_DUE, numbers.joinToString(" ")) }
        stillStored = if (edit.commit()) emptySet() else before - numbers
    }

    /**
     * P370: an erase is due ([noteErase]) and the safe does not say that each one noted is done ([ERASE_DONE], put there by the
     * very write that takes the work out). So on a full phone the note and the work never contradict each other, also when
     * the app ends in between: either the old work is still on the storage and the erase is due, or both are gone and what
     * is there now was kept later. An earlier build's note is a plain `true`: a number like any other.
     */
    private val eraseDue: Boolean get() = (dueErases() - erasesDone().orEmpty()).isNotEmpty()

    /** The numbers in the note. One erase is the erase of all of them. */
    private fun dueErases(): Set<String> = prefs.all[ERASE_DUE]?.toString()?.split(" ")?.toSet().orEmpty()

    /** All of them until the wipe, not the last alone: a full phone may still have an earlier note on its storage. Null while the app is locked and some are there: nobody knows then, so nothing is erased. */
    private fun erasesDone(): Set<String>? = if (safe.sealed(ERASE_DONE) == null) stillStored else safe.read(ERASE_DONE)?.split(" ")?.toSet()?.plus(stillStored)

    /**
     * P370: how many unsent chat messages and site entry and exit times are kept, only for the sentence, so an erase never
     * waits for it: read on a thread of its own, both within [countWaitMs]; not known, failed or too late is
     * [Outbox.UNCOUNTED]. A late read only reads, its answer is dropped, and it holds no lock the erase needs
     * (`SendSafe.peek`).
     */
    private fun counted(chat: Boolean = true): Pair<Int, Int> = runCatching {
        val read = java.util.concurrent.FutureTask {
            ((if (chat) ChatStore.unsentCount(app) else 0) ?: Outbox.UNCOUNTED) to (com.example.erp.app.fence.FenceWatch.unsentCount(app) ?: Outbox.UNCOUNTED)
        }
        kotlin.concurrent.thread(isDaemon = true) { read.run() }
        read.get(countWaitMs, java.util.concurrent.TimeUnit.MILLISECONDS)
    }.onFailure { if (it is InterruptedException) Thread.currentThread().interrupt() }.getOrDefault(Outbox.UNCOUNTED to Outbox.UNCOUNTED)

    /** One part not known: no number is claimed for the whole. */
    private fun sum(vararg counts: Int): Int = if (Outbox.UNCOUNTED in counts) Outbox.UNCOUNTED else counts.sum()

    /**
     * P370 (the owner's C3 of 23 Dec 2026): the outbox, the team's waiting marks before it ([OutboxStore.forget]), then
     * the kept site walk, the leave request sealed as a draft and the signed fences drawn on the map (the owner, 25 Dec 2026). How many went, as [OutboxStore.forget]; null while
     * locked: nothing goes. Stopped half way: whoever asked asks again (the server refuses again, or the erase is
     * still due, [eraseDue]), and it goes on with what is left. Under the leave request's own lock, so the draft is never moved into the
     * outbox behind this erase. Null too when the phone could not write the removal (storage full), so it is not said to
     * be done and stays due; how many went is said once it is ([unsaid]).
     * [now]: how many things the caller erases itself right after this, also while locked. [withOutbox]: how many go with
     * the outbox's send copies ([SendSafe.wipe]).
     */
    private fun forgetUnsent(now: Int, withOutbox: Int): Int? = synchronized(ServerHr.InFlight) {
        fun locked(): Int? = null.also { unsaid = sum(unsaid, now) }
        // The outbox alone answers also while locked when nothing waits in it; these are read first, so they do not.
        val apart = listOf(ServerWalk.KEPT, ServerHr.DRAFT, ServerWalk.DRAWN)
        val own = apart.filter { safe.sealed(it) != null }.associateWith { safe.read(it) ?: return locked() }
        val before = erasesDone() ?: return locked()
        val waiting = outbox.waiting
        val words = listOfNotNull(ServerWalk.keptWords(own[ServerWalk.KEPT]), ServerHr.draftWords(own[ServerHr.DRAFT]) { id -> waiting.any { it.id == id } })
        val gone = outbox.forget() ?: return locked()
        val erased = sum(gone, words.size, ServerWalk.drawnUnsent(own[ServerWalk.DRAWN]), withOutbox, now)
        // Every name, always: this write holds the whole file, so its answer is also about a removal that failed before.
        // The due erases' numbers with it: from this write on they are done, and what is kept later is never taken for them.
        val done = dueErases().ifEmpty { null }?.let { mapOf(ERASE_DONE to (before + it).joinToString(" ")) }.orEmpty()
        val written = safe.put(done, removed = apart)
        if (safe.sealed(ServerWalk.DRAWN) == null) DrawnWaiting.count = 0 // the open app's waiting line
        when {
            // Locked just before that write: the walk, the draft and the fences are still there and are counted when they go.
            !written -> null.also { unsaid = if (own.keys.any { safe.sealed(it) != null }) sum(unsaid, gone, withOutbox, now) else sum(unsaid, erased) }
            // A new sign-in the server has not named yet may be another person's: they never read the earlier number.
            fresh != null && freshOwner == null -> erased
            else -> sum(erased, unsaid).also { unsaid = 0 }
        }
    }

    /**
     * How many went and nobody read it yet ([forgetUnsent] unwritten or locked, [finishErase]); said with the next refusal,
     * or to the same person let in again ([use]). A number only, kept across a restart; the wipe clears it.
     */
    private var unsaid: Int
        get() = prefs.getInt(ERASE_UNSAID, 0)
        set(count) { if (count != unsaid) prefs.edit(commit = true) { putInt(ERASE_UNSAID, count) } }

    /**
     * P370: an erase still due ([eraseDue]) is done now. How many went; null when it could not be done or written. Not
     * written (storage full), the open app holds nothing of the old work any more. With a pair held (let in again, or
     * `no_access`, which keeps it) this run never erases for it again: it would take what the person keeps from now on (a
     * server that still refuses erases again). With nobody in it is due anew, so the next opening says how many went.
     */
    private fun finishErase(): Int? {
        val due = (dueErases() + stillStored).ifEmpty { return null }
        val done = erasesDone() ?: return null // locked just now: asked again at the unlock
        if (done.containsAll(due)) {
            // Done already. Its note goes only once that is surely on the storage, in a new key's empty safe too.
            if (safe.put(mapOf(ERASE_DONE to done.joinToString(" ")))) writeNote(emptySet())
            return null
        }
        val erased = forgetUnsent(now = 0, withOutbox = counted(chat = false).second)
        val held = tokens() != null
        if (erased != null) writeNote(emptySet()) else if (!held && !eraseDue) noteErase()
        if (erased != null && held) unsaid = sum(unsaid, erased) // the next answer replaces the page at once: said with a refusal
        return erased
    }

    /**
     * P370: a page's write of its unsent work (the site walk, the leave request, a drawn fence): only for a person who is in, and under
     * the lock [forgetUnsent] runs in: a page still open when the account was switched off puts nothing back. Nor once a
     * sign-out was confirmed ([signOutDue]): nothing new is taken, and what is kept stays as it is for the wipe.
     */
    @Synchronized
    fun whileIn(write: () -> Boolean): Boolean = door is Door.In && !signOutDue && write()

    /**
     * b93 (MD, 11 Dec 2026): a 401 after a renewal, by its code: a server's ending code ([SignIn.ENDING_CODES],
     * `refresh_reused`, `sign_in_ended`, `sign_in_expired`) is a sign-out for safety and takes the workers' faces too; a
     * bare 401 or another code keeps them. The unsent work stays either way.
     */
    private fun endedBy(of: Int, code: String?) = ended(of, SignIn.endedBy(code), faces = code in SignIn.ENDING_CODES)

    /**
     * The sign-in ended. The tokens go; the person's other data stays for when they sign in again. The workers' faces
     * (P135: face numbers, face key, registration) go only with [faces]: the account switched off (DA-1, the owner, PR #286;
     * P172: `account_disabled`) and, since b93 (MD, 11 Dec 2026), the server's ending codes (a sign-out for safety:
     * `refresh_reused`, `sign_in_ended`, `sign_in_expired`). [faces] uses the existing withdrawal
     * ([com.example.erp.face.FaceKit.withdraw]): the team's unsent marks and every other unsent work stay (rule 7).
     * A bare 401 (a gateway, a token refusal, a module without the code) keeps them.
     * [of]: the sign-in the refusal was about; an ending of an earlier one changes nothing now.
     */
    @Synchronized
    private fun ended(of: Int, why: SignInFailure = SignInFailure.ENDED, faces: Boolean = false, serverSaid: Boolean = true) {
        if (of != generation) return
        generation++
        SignInJar.endAll() // P392: mail's and chat's own sign-ins end with the ERP's, whatever ended it
        granted = emptyList()
        access.forget() // P396
        fresh = null
        freshStart = null
        freshOwner = null
        freshKey = null
        safe.remove(TOKENS)
        safe.remove(START)
        // BG-1 (B4, Opus review of 3a36a0bd): every ending, a sign-out for safety too, takes the second safe whole (the
        // token, every copy, the key, the job); the unsent work stays only in the fingerprint-sealed outbox (P319: and
        // the reminder of its decisions; where the outbox goes too, [disabled] took it already).
        SendSafe.wipe(app, outboxStays = true)
        // b34 (rule 7, OC7): the screens' kept copies go with any ending (the server's, deactivation, too long unused).
        KeptCopies.wipe(app)
        ServerSiteMaps.wipe(app) // P298 (Opus review of fd78b039): the kept site maps go with any ending too
        forgetServerFiles(app) // DF14: the files opened from Drive go with any ending too
        // b61: mail goes with any ending of the ERP sign-in (its pair, its session, the recent mail kept).
        // P392: its renewal is ended at the sign-in service too, best effort, as at a sign-out.
        endMail()
        // Only the account's switch-off and the server's ending codes end face work on this phone (P135, DA-1, b93).
        // Never a bare 401 or the phone's own
        // clock (too long unused): the downloaded faces have their own proven limit and their own lock (PhoneFaces),
        // and the next sign-in of another person wipes everything.
        // P349: the person's own face goes with any ending (withdraw deletes it too); their yes stays for their next sign-in.
        if (faces) com.example.erp.face.FaceKit.withdraw(app) else com.example.erp.face.OwnFaceKeep.wipe(app)
        // P331 (the owner and the MD, 22 Dec 2026): signed out by any ending, so the unsent phone reports go; there is no
        // session left to send them with.
        PhoneReports.forget(app)
        // The server's word (not the phone's clock: too long unused, a renewal entered by the clock alone) ends the chat
        // on this phone: the chat store, its key and the chat session (chat plan, row 7; C19).
        if (serverSaid) ChatStore.forget(app)
        // S34: any ending of a sign-in clears the last use: the next sign-in starts its own count of days (second review
        // of b5014ac8, S4; of 19c7660, B1: never signed out for good).
        prefs.edit(commit = true) { USE_KEYS.forEach(::remove) }
        show(Door.Out(why.sentence))
    }

    /** Mail on this phone goes, now; its renewal is revoked afterwards on a thread of its own (locked: nothing can be read to revoke). */
    private fun endMail() {
        val tell = mail().beforeSignOut()
        MailLink.wipe(app)
        kotlin.concurrent.thread { tell() }
    }

    /** S34: a use now; [serverMs] the server's own time when a start answer brought it. */
    private fun mark(serverMs: Long? = null) = UseMark(serverMs, wall(), running(), boot())

    /** S34: the last use kept; null before the first. */
    private fun lastUse(): UseMark? = if (!prefs.contains(LAST_USED_WALL)) null
    else UseMark(
        if (prefs.contains(LAST_USED)) prefs.getLong(LAST_USED, 0L) else null,
        prefs.getLong(LAST_USED_WALL, 0L), prefs.getLong(LAST_USED_SINCE_BOOT, 0L), prefs.getInt(LAST_USED_BOOT, -1),
    )

    /** B46: the last start answer the server gave (its time, the boot count, the time since boot); null before one. */
    private fun lastAnswer(): UseMark? = if (!prefs.contains(ANSWER_SINCE_BOOT)) null
    else UseMark(
        if (prefs.contains(ANSWER_SERVER)) prefs.getLong(ANSWER_SERVER, 0L) else null,
        prefs.getLong(ANSWER_WALL, 0L), prefs.getLong(ANSWER_SINCE_BOOT, 0L), prefs.getInt(ANSWER_BOOT, -1),
    )

    /** B46: past the offline hours since the last start answer, by [LockRules.offlineDue]. */
    private fun offlineDue(now: UseMark): Boolean =
        // The clock is not believed before the last answer either: one the open app asked for by itself is not a use.
        LockRules.offlineDue(lastAnswer(), now, maxOf(lastUse()?.wallMs ?: 0, lastAnswer()?.wallMs ?: 0), autoTime(), prefs.getInt(OFFLINE, AppSettings.OFFLINE_LOCK_HOURS.default))

    /** B46's hours in use on this phone, in milliseconds. */
    val offlineMs: Long get() = LockRules.offlineMs(prefs.getInt(OFFLINE, AppSettings.OFFLINE_LOCK_HOURS.default))

    /** When the last start answer came, on the clock since the phone started; after a restart by the server's time. Null: not known. */
    fun answeredAt(): Long? {
        val answer = lastAnswer() ?: return null
        val now = mark()
        return if (SignIn.sameStart(answer, now)) answer.sinceBootMs else answer.serverMs?.let { now.sinceBootMs - (now.wallMs - it) }
    }

    /** b34 (core OfflineCopies OC5, OC6): past the offline hours, by the lock's own rule and clocks: no kept copy is shown. */
    fun copiesHidden(): Boolean = offlineDue(mark())

    /**
     * b74 (review 6): about how long until [copiesHidden] turns true, for a screen to ask again at that moment.
     * [Long.MAX_VALUE] when it is true already or cannot turn true by the clock alone (no start answer, no server time):
     * nothing to wait for, so a screen looks again only at its own pace (battery). Only a time to look again: the answer itself is always [copiesHidden]'s (a wrong guess here only
     * means one more look).
     */
    fun copiesHiddenInMs(): Long {
        val now = mark()
        val answer = lastAnswer()
        if (answer == null || offlineDue(now)) return Long.MAX_VALUE
        val limit = LockRules.offlineMs(prefs.getInt(OFFLINE, AppSettings.OFFLINE_LOCK_HOURS.default))
        val used = if (SignIn.sameStart(answer, now)) now.sinceBootMs - answer.sinceBootMs else now.wallMs - (answer.serverMs ?: return Long.MAX_VALUE)
        return (limit - used).coerceAtLeast(0)
    }

    /**
     * b34: the server's time now, counted on from the last start answer by the time since the phone started; after a
     * restart of the phone (or before any answer) the phone's clock. Only the time a kept copy is "as of".
     * ponytail: the phone's clock after a restart; read the server's `Date` of each answer if that ever matters.
     */
    fun serverNow(): Long {
        val answer = lastAnswer()
        val now = mark()
        val server = answer?.serverMs
        return if (server != null && SignIn.sameStart(answer, now)) server + (now.sinceBootMs - answer.sinceBootMs) else now.wallMs
    }

    /** P321: the site's time zone as the last start answer named it; null when it named none this phone knows. */
    fun siteZone(): java.time.ZoneId? = prefs.getString(SITE_ZONE, null)?.let { runCatching { java.time.ZoneId.of(it) }.getOrNull() }

    /** S34: keep [use] as the last use. */
    private fun keepUse(use: UseMark) {
        prefs.edit(commit = true) {
            use.serverMs?.let { putLong(LAST_USED, it) } ?: remove(LAST_USED)
            putLong(LAST_USED_WALL, use.wallMs)
            putLong(LAST_USED_SINCE_BOOT, use.sinceBootMs)
            putInt(LAST_USED_BOOT, use.boot)
        }
    }

    /**
     * S34: [now] checked against the last use with [days]: too long unused signs out (as S13) and tells the server as
     * Sign out does, off this thread; otherwise [now] is kept as the last use, unless it is none ([aUse] false: the open
     * app asked by itself, so the days are checked and run on). True when still signed in.
     */
    @Synchronized
    private fun stillUsed(now: UseMark, days: Int, aUse: Boolean = true): Boolean {
        val last = lastUse()
        if (SignIn.unusedTooLong(last, now, days)) {
            val pair = tokens()
            val registered = alertsTold != null || prefs.getBoolean(ALERTS_TOLD, false)
            ended(generation, SignInFailure.UNUSED, serverSaid = false)
            val tell = tellServer(pair, null, registered)
            kotlin.concurrent.thread { tell() }
            return false
        }
        if (aUse) keepUse(SignIn.afterUse(last, now))
        return true
    }

    /**
     * Asks the server who this is and what it allows (`bootstrap`, read with GET as API.md says), at sign-in and after
     * every opening of the app (S19 to S27). Without an answer the last one, kept in the safe, stays in use. Then a
     * crash report kept from an earlier run goes, for the signed-in person only (P150, core CrashReport C10).
     * [byItself]: the open app asks, nobody waits for it (core `StartAgain`): without an answer nothing on the screen changes.
     * It is no use of the app (S34): a phone or tablet left open does not renew its `key_unused_days` by itself. Its answer
     * is still checked against them, and past them it ends the sign-in as at an unlock.
     */
    fun start(byItself: Boolean = false) {
        // The sign-in this start is for: a late answer of an earlier one (signed out, another person) changes nothing.
        val mine = generation
        if (tokens() == null) return
        val begun = access.begin() // P396: an alert that comes from here on asks for a start answer of its own
        val callId = id()
        // P333 review: a step of the sign-in, so never behind four transfers (HttpTransport's lane of decisions).
        val codes = RefusalCodes(Transport { method, args, trackingId -> signedOnce(method, args, trackingId, read = true, start = true) })
        val result = Saver(tracer, codes).save(callId, "Start", SignIn.BOOTSTRAP, emptyMap())
        // The server ended the sign-in on the way (the door says so already), or the app locked: nothing to show.
        if (tokens() == null) return
        // DA-1 (the owner, #225; PR #286): only a 403 with `no_access` is the account's refusal. A 403 without it (a gateway) and
        // any other refusal (a 429 rate limit, another 4xx) keep everything: the last start stays; without one, "Please
        // try again later" (S19b) with its "Try again" (Door.Stuck, retry): the recovery passes also ask again by
        // themselves (MainActivity's onPass), spaced by Recovery's waits (5 s, 15 s, 60 s, then every 5 minutes).
        val noAccess = result.outcome == Outcome.NOT_ALLOWED && codes.take(callId) == NO_ACCESS
        when (if (result.outcome == Outcome.NOT_ALLOWED && !noAccess) Outcome.SERVER_FAILED else result.outcome) {
            Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                // A late answer of an earlier sign-in: nothing follows (no alerts, crash reports or faces for it).
                if (!use(startText(result.fields), firstHand = true, mine = mine, byItself = byItself, begun = begun)) return
                tellAlerts()
                // P392: the server names no mailbox: the mail server is asked once whether that is so, only where mail is kept
                // ([MailLink.check]); only its own clear answer takes mail from this phone. On its own thread.
                if ((door as? Door.In)?.facts?.mailbox == false) kotlin.concurrent.thread { mail().check() }
                // BG-1 (N1): the send-only token, only from the open app and the phone's own sign-in.
                user?.let { me -> if (door is Door.In && Session.isOpen) SendJob.issue(app, me, transportFor(mine), person = { user }) }
                // P288: the site circles of the key phone (its token), from this start answer; none: nothing is watched.
                user?.let { me -> (door as? Door.In)?.let { d -> com.example.erp.app.fence.FenceWatch.update(app, me, d.contract, keptStart(), SettingsInUse.now, outbox.clockOffsetS) } }
                if (door is Door.In) Crashes.send(app, transport, tracer)
                // P331: phone reports, on their own thread: an end of the app since this person's cut, then the kept reports.
                if (door is Door.In) PhoneReports.afterStart(app)
            }
            Outcome.NOT_ALLOWED -> {
                // b34: an account that may not use the app keeps no copies (OC7); a read of this sign-in still on its
                // way writes none afterwards either: the sign-in's number moves first (second review of ff253f9a).
                // The door first: a copy's write checks it under the copies' lock, so none is written after the wipe.
                // The kept start answer goes too, so the next unlock asks the server instead of showing it (Door.In).
                // An account refusal is a deactivation (rule 7): what it was granted and the workers' faces go at once.
                synchronized(this) {
                    if (generation != mine || tokens() == null) return
                    // `no_access` (P134): the account may not use the app (rule 7: deactivation), so its unsent work goes,
                    // and the person is told how much. After the check above, so a late refusal of an earlier sign-in
                    // never erases the next person's outbox.
                    val (chat, times) = counted()
                    val erased = eraseOutbox(now = chat, withOutbox = times)
                    // B70's kept word stays: `no_access` keeps the tokens, so a restart still follows the server's last word.
                    generation++
                    SignInJar.endAll() // P392
                    PhoneReports.forget(app) // P331: a deactivation takes the unsent phone reports too (after the number moved)
                    granted = emptyList()
                    grantedBy++
                    freshStart = null
                    safe.remove(START)
                    show(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence + (if (erased != 0) " " + Outbox.erasedWords(erased) else ""), retry = false))
                    // Under this lock to the last, in the order of [ended].
                    KeptCopies.wipe(app)
                    ServerSiteMaps.wipe(app) // P298: the kept site maps go with the account's refusal too
                    forgetServerFiles(app) // DF14
                    endMail() // b61: mail goes with the account's refusal too
                    com.example.erp.face.FaceKit.withdraw(app)
                    ChatStore.forget(app) // a deactivation ends chat on this phone too (C19; review of b60, L1)
                }
            }
            // No answer, or one that is not a start: what the last start said stays (S27); without one, try again (S26).
            // S34: after a restart of the phone without the server's time, the phone's clock decides (offline).
            else -> {
                // P308: StartWait's quick tries only for no answer or a server failure (5xx), read before the gateway-403
                // mapping above; a gateway's 403, a refused safe connection and a paused app keep Recovery's pace.
                val quick = !result.unsafe && !result.paused && (result.outcome == Outcome.NO_CONNECTION || result.outcome == Outcome.SERVER_FAILED)
                // B46: past the offline hours nothing kept is shown; the sign-in stays for the next answer ("Try again").
                if ((freshStart ?: safe.get(START)) != null && offlineDue(mark())) {
                    // An app that was open when the hours ended stays as it is, with the copies, Chat and Mail hidden.
                    if (!byItself || door !is Door.In) show(Door.Stuck(SignInFailure.OFFLINE_TOO_LONG.sentence, retry = true, noAnswer = result.outcome == Outcome.NO_CONNECTION, quick = quick))
                    com.example.erp.face.OwnFaceKeep.check(app) // P349: its days are longer than these hours, so it is looked at here too
                    return
                }
                if (!byItself && lastUse() != null && !stillUsed(mark(), prefs.getInt(UNUSED_DAYS, AppSettings.KEY_UNUSED_DAYS.default))) return
                if (door !is Door.In && door !is Door.Update) show(Door.Stuck(if (result.unsafe) result.sentence else SignIn.startTrouble(result.outcome, refused = result.outcome == Outcome.NOT_ALLOWED).sentence, retry = true, noAnswer = !result.unsafe && result.outcome == Outcome.NO_CONNECTION, quick = quick))
            }
        }
        // P135: a person with face work: the phone's own time limit lock (also without signal), its state or registration,
        // the faces of their sites and the face files (com.example.erp.face.PhoneFaces). Its own thread.
        // A person without face work keeps no face files (they are public models, but take hundreds of MB), unless they
        // said yes to the own-face hint (P349: the model reads their selfie; owner, 21 Dec).
        // P349: the own face for the check-in hint first, only when the server offers it and the person said yes (own thread).
        // The door is read and both are written under this account's lock, as the wipe: a start answer that ends during or
        // after a wipe leaves no offer and no role answer behind. [user] too: a sign-out moves the door just after its wipe.
        synchronized(this) {
            (door as? Door.In)?.takeIf { user != null }?.let { d ->
                com.example.erp.face.OwnFaceKeep.started(app, this)
                d.facts?.also { com.example.erp.face.OwnFaceKeep.faceWork(app, Access.faceWork(it)) }
            }
        }?.let {
            if (Access.faceWork(it)) com.example.erp.face.PhoneFaces.contact(app, this)
            else when (com.example.erp.face.OwnFaceKeep.filesWanted(app)) {
                true -> com.example.erp.face.FaceFiles.start(app, com.example.erp.face.FaceLine.of(this))
                false -> com.example.erp.face.FaceFiles.deleteAll(app)
                null -> Unit // locked: the person's answer cannot be read now; the files stay until the next start
            }
        }
    }

    /**
     * Google gave this phone its delivery address, at start or anew (`onNewToken`). The server is told at once when
     * someone is signed in and the app is open; otherwise at the next start answer. Blocks: off the main thread.
     */
    fun alertsAt(address: String) {
        if (address.isEmpty() || address.length > 4096) return
        alertAddress = address
        ChatStore.alertsAt(address) // P73: the chat server's pusher has the same address (CF-3)
        tellAlerts()
    }

    /**
     * Tells the server that this phone takes the signed-in person's alerts (`register_device`, one phone per person),
     * once per sign-in and address. Through the Saver and the signed connection, with its own request ID; the trace
     * names the fields only. Refused, locked or without an answer: tried again at the next start answer.
     */
    private fun tellAlerts() {
        val address = alertAddress ?: return
        val mine = generation
        synchronized(alerts) {
            // A sign-out (or another sign-in) came while this waited: nothing is sent for the sign-in that ended.
            if (generation != mine || door !is Door.In || alertsTold == (mine to address)) return
            alertsSent = address
            // P157: its request ID as the argument and as the tracking number, the same value.
            val request = id()
            val result = Saver(tracer, transport).save(request, "Alerts on this phone", SignIn.REGISTER_PHONE, mapOf("token" to address, "platform" to "android", "request_id" to request))
            if (result.outcome == Outcome.SAVED && generation == mine) {
                alertsTold = mine to address
                // Remembered beyond this process, so a sign-out knows there is a registration to remove. Not the address.
                prefs.edit(commit = true) { putBoolean(ALERTS_TOLD, true); putString(ALERTS_FOR, told(address)) }
                if ((result.fields["waiting"]?.toIntOrNull() ?: 0) > 0) onSendsWaiting()
            }
        }
        onChange() // the Alerts screen says whether this phone is registered
    }

    /**
     * Whether the server took this phone for the signed-in person's alerts, for the address Google gave this run:
     * told in this run, or in an earlier run of this sign-in for the same address (the server keeps it until
     * sign-out; the phone keeps only a fingerprint of that address, never the address). False when nobody is signed
     * in, when Google has given no address yet, or when the address changed and the server was not told yet.
     */
    val alertsRegistered: Boolean
        get() {
            if (door !is Door.In) return false
            val address = alertAddress ?: return false
            val told = alertsTold
            if (told != null && told.first == generation && told.second == address) return true
            return prefs.getString(ALERTS_FOR, null) == told(address)
        }

    /** A fingerprint of an alert address: says whether it is the one told, never what it is. */
    private fun told(address: String): String =
        java.security.MessageDigest.getInstance("SHA-256").digest("alerts-told\n$address".toByteArray()).take(16).joinToString("") { "%02x".format(it) }

    /**
     * Contract round 6: `granted` read again on an alert. Only while the app is open (a locked app holds no token) and
     * only `granted` changes; an answer of a sign-in that changed meanwhile, or none, changes nothing. Blocks.
     */
    fun regrant() {
        if (!regranting.compareAndSet(false, true)) return
        try {
            val mine = generation
            val since = synchronized(this) { grantedBy }
            if (tokens() == null) return
            val reply = reader.call(SignIn.BOOTSTRAP, emptyMap(), id())
            if (reply !is Reply.Answer || reply.status !in 200..299) return
            synchronized(this) {
                val answer = startMap(startText(reply.fields))
                // A start answer that came meanwhile is as new or newer: this one is dropped.
                if (generation == mine && grantedBy == since && SignIn.who(answer) != null) granted = Access.granted(answer["granted"])
            }
        } finally {
            regranting.set(false)
        }
    }

    /** [regrant] off the caller's thread (an alert's), unless one is already running. */
    fun regrantSoon() {
        if (!regranting.get()) kotlin.concurrent.thread { regrant() }
    }

    /** "Try again" on a sign-in that got stuck. */
    fun retry() {
        show(Door.Busy)
        start()
    }

    /**
     * One start answer, fresh from the server ([firstHand]) or the one kept in the safe. [mine]: the sign-in a fresh one
     * was asked for; an answer of an earlier one (signed out, another person since) changes nothing. False when it was
     * dropped or ended the sign-in (too long unused): nothing more follows from it.
     */
    @Synchronized
    private fun use(text: String, firstHand: Boolean, mine: Int? = null, byItself: Boolean = false, begun: Int = 0): Boolean {
        if (firstHand && (generation != mine || tokens() == null)) return false
        val answer = startMap(text)
        val who = SignIn.who(answer)
        if (firstHand && who != null) {
            // P331 (the review of b33d59e38): a new sign-in (its pair is nobody's yet) while a sign-out's mark still stands: the
            // wipe now, for the same person too, or the mark would hold back and later erase their new work. A wipe that failed
            // does not come here: while it is due no sign-in starts ([wipeCleared]) and no pair is handed out ([tokens]).
            // Not for a start answer of the person who signs out: that sign-out sends its reports first, then wipes.
            val unfinished = fresh != null && freshOwner == null && signOutDue
            if (unfinished || SignIn.earlier(user, who) == Earlier.DIFFERENT_PERSON) {
                // S24: the earlier person's data goes, the key too, before anything of this one is written.
                val mine = tokens()
                if (!wipe()) {
                    // P323 (Opus re-review of a508a5c75, 1): nothing of this person beside what is left; the new pair
                    // dropped (the wipe took it from memory) and ended at the server, best effort, as at a sign-out.
                    show(Door.Out(SIGNOUT_UNFINISHED))
                    val tell = tellServer(mine, null, registered = false)
                    kotlin.concurrent.thread { tell() }
                    return false
                }
                fresh = mine
            }
            finishErase() // P370: before the door opens, so an erase still due never takes work kept after it
            prefs.edit(commit = true) {
                putString(USER, who)
                (answer["full_name"] as? String)?.trim()?.takeIf { it.isNotEmpty() }.let { if (it == null) remove(NAME) else putString(NAME, it) }
            }
            freshOwner = who
            freshStart = text
        }
        // G5: only a start answer from the server counts; one kept on the phone grants nothing.
        if (firstHand) {
            granted = if (who != null) Access.granted(answer["granted"]) else emptyList()
            grantedBy++
        }
        val now = mark(SignIn.serverTimeMs(answer["server_now_utc"] as? String))
        // API.md "A time": an offline check-in sends the server's clock minus the phone's at the last connection.
        if (firstHand && who != null) Attendance.clockOffset(answer, LocalDateTime.now())?.let(outbox::keepClock)
        // P321: times kept with the last list are the site's own clock; another zone makes them unknown.
        if (firstHand && who != null && answer["time_zone"] as? String != prefs.getString(SITE_ZONE, null)) AlertCenter.forgetTimes(app)
        // B46: the offline hours count from every start answer that names the person.
        if (firstHand && who != null) prefs.edit(commit = true) {
            now.serverMs?.let { putLong(ANSWER_SERVER, it) } ?: remove(ANSWER_SERVER)
            putLong(ANSWER_WALL, now.wallMs)
            putLong(ANSWER_SINCE_BOOT, now.sinceBootMs)
            putInt(ANSWER_BOOT, now.boot)
            (answer["time_zone"] as? String)?.let { putString(SITE_ZONE, it) } ?: remove(SITE_ZONE)
        }
        if (who != null) update = SelfUpdate.news(answer, appVersion, config.server) // P384
        if (firstHand && who != null && update?.offer == null) AppUpdate.tidy(app)
        when (val start = SignIn.start(answer, appVersion, keptLock)) {
            Start.Unreadable -> if (door !is Door.In && door !is Door.Update) show(Door.Stuck(SignInFailure.WHO_UNKNOWN.sentence, retry = true))
            is Start.Update -> show(Door.Update(start.have, start.need))
            is Start.Go -> {
                if (firstHand) prefs.edit(commit = true) {
                    putInt(AWAY, start.lock.awayMinutes)
                    putInt(MISSES, start.lock.misses)
                    putInt(OFFLINE, start.lock.offlineHours)
                    putInt(UNUSED_DAYS, start.settings.settings.keyUnusedDays)
                    putBoolean(SIGNOUT_ON_UNAUTHORIZED_CLIENT, start.settings.settings.signoutOnUnauthorizedClient)
                }
                // S34: every start answer is judged with the server's own time (`server_now_utc`): after a restart of the
                // phone the decision is made here (second review of b5014ac8, SF2, SF3). One an opening asked for is a use;
                // one the open app asked for by itself is not.
                if (firstHand && !stillUsed(now, start.settings.settings.keyUnusedDays, aUse = !byItself)) return false
                // P392: the person's chat name was taken away (sent, and empty): chat goes from this phone, nothing else. A server
                // that does not send the field, a kept start answer and no answer at all say nothing about it.
                if (firstHand && ChatConnect.nameTakenAway(answer) && ChatStore.SESSION in Safe(app).names()) ChatStore.forget(app)
                SettingsInUse.now = start.settings.settings
                // b108 (PN20): the hold rule kept only from the company system's own start answer, before anything else is
                // sent; never from the defaults a cold start has before its start answer (Opus recheck).
                PrivateLink.keep(app, start.settings.settings.let { it.privateNetwork && !it.privateNetworkFallback })
                SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(answer["decision_windows"]) // P311, SD14
                val facts = Access.facts(answer)
                // R15: a person without face work (a PM anywhere, or a role that no longer uses it) keeps no workers' faces.
                if (Access.faceWithdrawn(facts)) com.example.erp.face.FaceKit.withdraw(app)
                // P396: only the server's own answer says what the person may do; the number says whether that changed.
                val changed = firstHand && access.started(answer[AccessWatch.FIELD] as? String, begun, running())
                if (!firstHand) access.kept(answer[AccessWatch.FIELD] as? String) else if (!access.owed) AlertCenter.accessShown(app)
                show(Door.In(start.person, start.newerServer, start.settings.problems, facts, start.contract, accessChanged = changed))
                // P370: the same person let in again (another's sign-in wiped it above) reads what went before; locked: at the next start answer.
                if (firstHand && unsaid != 0 && outbox.tellErased(Outbox.erasedWords(unsaid))) unsaid = 0
            }
        }
        settle()
        return true
    }

    /** What waits in memory goes into the safe as soon as the safe is open; a locked safe takes nothing. */
    @Synchronized
    private fun settle() {
        // Never before the phone has recorded whose they are: nothing of a sign-in beside another person's data. A
        // waiting pair goes in only when the start answer named the person whose data the phone holds (owner's review).
        val recorded = user ?: return
        // A pair renewed under a key that is gone since is dropped, never sealed under the new key (second review).
        if (fresh != null && waitingPair() == null) {
            fresh = null
            freshKey = null
        }
        fresh?.let { if (freshOwner == recorded && safe.put(TOKENS, it.sealed())) { fresh = null; freshKey = null } }
        if (fresh == null) freshStart?.let { if (safe.put(START, it)) freshStart = null }
    }

    /**
     * The fingerprint opened the app (or made its key). What waited in memory goes into the safe; then what the
     * safe holds decides what is shown. True when someone is signed in: the caller then asks the server again
     * with [start], off the main thread.
     */
    @Synchronized
    fun opened(): Boolean {
        // P331: the wipe of a sign-out failed at this start ([SIGN_OUT_DUE] or P323's note, [signOutDue]): no unlock takes that sign-in up again.
        if (signOutDue(app)) return false
        settle()
        // S-b: an erase decided while locked runs now, and the person is told how much went.
        finishErase()?.let { erased -> if (erased != 0) show(Door.Out(SignInFailure.NOT_ALLOWED.sentence + " " + Outbox.erasedWords(erased))) }
        if (tokens() == null) {
            if (door !is Door.Out) show(Door.Out())
            return false
        }
        // S34 (`key_unused_days`, owner-only): within one start of the phone, decided now by the time since boot. After
        // a restart the start answer that follows decides with the server's time (or, without one, the phone's clock).
        val last = lastUse()
        val now = mark()
        val days = prefs.getInt(UNUSED_DAYS, AppSettings.KEY_UNUSED_DAYS.default)
        if (last != null && SignIn.sameStart(last, now) && !stillUsed(now, days)) return false
        // After a restart, provisionally by the phone's clock (second review of bf3fcd47): too long unused, nothing kept
        // is shown; the start answer that follows decides (the server's time), or without one the phone's clock.
        // B46: past the offline hours, the same: only a new start answer shows what is kept (start() says "Try again").
        if ((last != null && !SignIn.sameStart(last, now) && SignIn.unusedTooLong(last, now, days)) || offlineDue(now)) {
            show(Door.Busy)
            return true
        }
        if (door !is Door.In && door !is Door.Update) {
            val kept = freshStart ?: safe.get(START)
            // Signed in, but nothing says as whom yet (the first start never came): the server is asked now.
            if (kept == null) show(Door.Busy) else use(kept, firstHand = false)
        }
        return true
    }

    /**
     * S16, S17: sign-out, after the person confirmed it once. The phone is wiped before this returns and the person
     * reads only [SIGNED_OUT]. Off the main thread: with phone reports waiting it first tries, for at most 5 s, to send
     * them (P331, [PhoneReports.sendLast]). What it returns tells the server, best effort, and must run off the main thread: the
     * alert address removed (`unregister_device`), then the token revoked. Whether it was reached is not shown (MD,
     * 1 Dec). Alerts that still come are dropped: a phone without its key shows none, and the server moves the
     * address to whoever signs in on this phone next.
     * @param alertAddress this phone's delivery address for alerts. By default (null): the last one sent to the server,
     *   read after any registration on its way has ended, else the one Google gave; unknown while a registration was
     *   made (in this process or an earlier one): Google is asked again, briefly.
     */
    @SuppressLint("UseKtx") // the suggested form hides whether the mark was written
    fun signOut(alertAddress: String? = null): () -> Unit {
        // A pair waiting in memory is told to the server too: ending a pair is not handing it out (second review).
        val held = tokens() ?: fresh
        // P331 (the owner's review of 259da64e4): marked on the phone's storage first, so a sign-out whose app is closed
        // before the wipe is done at the next start ([finishWipe]). A whole wipe clears the mark with this file.
        val marked = written(true) { prefs.edit().putBoolean(SIGN_OUT_DUE, true).commit() }
        ChatStore.close() // chat sends what waits by itself, on its own connection: closed as at the lock; the wipe deletes its store
        // P331 (the owner and the MD, 22 Dec 2026): one attempt to send the unsent phone reports, while the session and
        // the keys are there; at most 5 s, nothing kept: no wait. The wipe takes what is left. No mark (the storage
        // refused it, such as a full phone): no attempt, the wipe comes at once.
        if (marked) PhoneReports.sendLast(app, this)
        // Read again: that sending may have renewed the pair; the app may have locked meanwhile.
        val last = tokens() ?: fresh ?: held
        val registered = alertsTold != null || prefs.getBoolean(ALERTS_TOLD, false)
        // Made before the wipe: it takes the send-only token with it, to end it at the server (BG-1).
        val tell = tellServer(last, alertAddress, registered)
        // P323 (Opus review of 73c687413, 3): a wipe with a failed step is not called done. One step with the wipe: a rerun
        // that finishes in between never has its sentence replaced by this one.
        synchronized(this) { show(Door.Out(if (wipe()) SIGNED_OUT else SIGNOUT_UNFINISHED)) }
        return tell
    }

    /**
     * Best effort, never shown: the alert address removed, then the token revoked. Runs off the main thread (sign-out,
     * and S34's sign-out after too long unused).
     */
    private fun tellServer(last: Tokens?, alertAddress: String?, registered: Boolean): () -> Unit {
        val send = SendBox.token(app)
        return tell@{
            val http = http ?: return@tell
            // BG-1: the send-only token ended first, with its own header alone (the server ends it at sign-out too).
            send?.let { http.callWithSendToken(it.token, com.example.erp.core.BackgroundSend.REVOKE, emptyMap(), id()) }
            // SF1 (second review of b5014ac8): the gateway lets these calls in only with a live access token (the revoke
            // too: only `get_token` is open), so a pair past its life is renewed once first, and once more on a 401.
            var pair = last
            fun renewed(p: Tokens): Tokens? = p.refresh?.let { refresh ->
                (SignIn.tokens(http.form(SignIn.TOKEN, SignIn.form(SignIn.renewForm(config, refresh)), id()), wall(), before = p) as? TokenAnswer.Got)?.tokens
            }
            fun refused(reply: Reply) = reply is Reply.Answer && reply.status == 401
            pair?.let { p -> if (SignIn.renewDue(p, wall()) || p.expiresAt in 1..wall()) pair = renewed(p) ?: p }
            // After any registration on its way: none can reach the server after this removal.
            synchronized(alerts) {
                val made = registered || alertsSent != null
                val p = pair
                if (p != null) {
                    val address = alertAddress ?: alertsSent ?: this.alertAddress ?: if (made) askAddress?.invoke()?.takeIf { it.isNotEmpty() } else null
                    // The alert address first: it needs the token that the revoke below ends.
                    if (address != null) id().let { request ->
                        val args = mapOf("token" to address, "request_id" to request)
                        if (refused(http.callAs(p.access, SignIn.FORGET_PHONE, args, request))) renewed(p)?.let { again -> pair = again; http.callAs(again.access, SignIn.FORGET_PHONE, args, request) }
                    }
                }
                alertsSent = null
            }
            pair?.let { p ->
                val revoke = { t: Tokens -> http.form(SignIn.REVOKE, SignIn.form(mapOf("token" to t.access, "client_id" to config.clientId)), id(), bearer = t.access) }
                if (refused(revoke(p))) renewed(p)?.let { revoke(it) }
            }
        }
    }

    /**
     * Sign-out, and a different person signing in (S24). Wiped, all of it:
     * 1. the attempt in the browser and a sign-in waiting in memory;
     * 2. the fingerprint key, its locked data key and the count of misses, and the app's own sign-in keys (P82)
     *    with their records (`PhoneLock.forget`, which calls `AppKey.forget`);
     * 3. the safe, whole: the tokens, the server's last start answer (person, roles, sites, settings), the test note,
     *    and the outbox (core `Outbox`: the saves waiting to send, after the sign-out question listed them);
     * 4. the open app (the data key in memory is overwritten);
     * 5. every alert on the phone, the reminder alarm and what the alerts remembered;
     * 6. who was signed in (the user ID and the name) and the kept lock numbers, with the last use and the last
     *    start answer of B46 (this class's plain file, cleared whole), and the sign-up's file (`SignupStore`: the
     *    request, the sign-in key's user name and ID; P82). Not the install ID, which only uninstalling removes;
     * 7. the Data trace list;
     * 8. the unsent leave form, the unsent new task and the unsent attendance (own and team) with their request IDs
     *    (photos are never written to the phone: the in-app camera keeps them in memory);
     *    and the request IDs of Inbox decisions not yet answered for good (Inbox keeps no list on the phone);
     *    and every project file opened from Drive (`drive-open/`) with the request IDs of links (Files keeps no list);
     * 9. the settings in use, back to those of nobody, and a crash report not sent yet (`Crashes.forget`);
 * 10. everything face: the people, requests, marks, failed checks, attempts and the names' made-up sounds
 *     (`FaceKit.forget`, plan of 1 Dec); the faces downloaded for the person's sites, the phone's face key and its
 *     registration, and the downloaded face files (P135; MD, 2 Dec);
     * 11. the screens' kept copies for reading offline (b34, `KeptCopies`; `Safe.wipe` empties them too);
 * 12. everything chat: the client closed, the store folder (`noBackupFilesDir/chat`) deleted, the chat session and the
 *     store's key out of the safe (`ChatStore.forget`; chat plan of 6 Dec, C19). Its session, read before the first
 *     step while the safe is open, tells the chat server afterwards, best effort (`ChatStore.goodbye`, C24).
 * 13. everything mail: its pair, session and kept recent mail, in their own sealed file (`Safe.MAIL`, emptied by
 *     `Safe.wipe` through `lock.forget`; b61, `MailLink`);
 * 14. the second safe (BG-1): the waiting items' send copies, the send-only token, the job's answers, its key, and
 *     the background job (`SendSafe.wipe`; PhoneLock.forget does it too);
 * 15. the phone reports (P331; the owner and the MD, 22 Dec 2026): the unsent reports, their mark file, the name key, the
 *     push and pause times and the reports' own key (`PhoneReports.forget`, through `PhoneLock.forget`). A sign-out tries
 *     once to send the reports first ([signOut]); another person's sign-in never sends them.
 * 16. the site maps (P298): the kept sealed copies and their open plain ones (`noBackupFilesDir/site-maps`,
 *     `ServerSiteMaps.wipe`; `Safe.wipe` does it too). Signed fences not sent yet are in the safe and go with item 3.
 * 17. the person's own face kept for the check-in hint (P349, `OwnFaceKeep`): the sealed copy with its times, the yes
 *     (in the safe) and the role answer. `FaceKit.forget` and `Safe.wipe` delete it and say whether it went.
     * 18. the app's own update (P384, `AppUpdate.wipe`): a download on its way stops; its folder (`noBackupFilesDir/update`)
     *     goes, and its entries beside the display settings: the release asked for, its size, the day of "Later", "updated",
     *     and the release this phone refused.
     * Not wiped: the two Outdoor switches and the text size of Display, and whether the battery question and card were
     * answered (P334, [BatteryAsk]), and the page about alerts (P382, [AlertAsk]), which are the phone's and say nothing about a person.
     * Whichever piece adds another kept list adds it here.
     * P323: false when a step failed or the note could not be written; the note then stays, the wipe runs again at the
     * next start, and until then no pair is handed out ([tokens]).
     */
    @Synchronized
    @android.annotation.SuppressLint("UseKtx") // the suggested form hides whether the note was written
    private fun wipe(): Boolean {
        val marked = signOutMarked(app)
        // P323 (owner's condition 1): noted on the phone's storage before the first step, in a file of its own (the plain
        // file is cleared below), and taken away only after the last: a stop of the app half-way is finished at the next
        // start ([finishWipe], the `init` below). Every step is safe to run again on a phone that holds nothing.
        // P323 (Opus review of 73c687413, 5): a note that did not reach the storage is a failed wipe, never a silent one.
        // Opus re-review of a508a5c75, 3: tried once more before the steps.
        fun note() = written(true) { wiping(app).edit().putBoolean(WIPE_STARTED, true).commit() }
        var noted = note() || note()
        if (!noted) {
            // P323 (owner's review of 3086bd617, 1): a full storage: the wipe's own copies, opened files and kept site maps
            // (P298) go first, to make room, then the note once more. All are steps of the wipe anyway, safe to run early and again.
            runCatching { KeptCopies.wipe(app) }
            runCatching { forgetServerFiles(app) }
            runCatching { ServerSiteMaps.wipe(app) }
            noted = note()
        }
        // Still not written: every step runs, the sign-out says it did not finish, and this run lets nobody sign in.
        if (!noted) noteStuck = true
        noteSaved = noted
        var failed = !noted
        // C24: read before the safe is emptied, sent after the last step, on a thread of its own; a locked app sends nothing.
        val chatGoodbye = ChatStore.goodbye(app)
        var fatal: VirtualMachineError? = null
        fun caught(e: Throwable, what: String) {
            failed = true
            if (e is VirtualMachineError && fatal == null) fatal = e
            android.util.Log.w("Account", "wipe $what failed")
        }
        listOf(
            {
                generation++
                SignInJar.endAll() // P392
                granted = emptyList()
                access.forget() // P396
                attempt = null
                fresh = null
                freshStart = null
                freshOwner = null
                freshKey = null
                alertsTold = null
            },
            // P323 (Opus re-review of a508a5c75, 3): a file that could not be emptied fails its step.
            { check(lock.forget()) },
            // P323 (Opus review of 73c687413, 1a): the app locked as a step of its own, should the lock's forget stop
            // before its own lock.
            { Session.lock() },
            // BG-1: the second safe (the waiting items' send copies, the send-only token), its key and the job.
            // PhoneLock.forget does it too; here as well, so this list stays whole whatever the lock does.
            { check(SendSafe.wipe(app)) },
            // The face files, the names' made-up sounds and what the face screens hold (plan of 1 Dec). PhoneLock.forget
            // does it too; here as well, so this list stays whole whatever the lock does.
            // P323 (owner's review of 3086bd617, 4): each of these reports whether it was done; the note stays until all are.
            { check(com.example.erp.face.FaceKit.forget(app)) },
            { check(ChatStore.forget(app)) }, // item 12; PhoneLock.forget does it too
            { check(SignupStore.forget(app)) }, // the sign-up's record, and the sign-in key's name and ID (P82)
            {
                outbox.forgetMemory() // the outbox went with the safe (lock.forget); nothing of it stays in memory
                DrawnWaiting.count = 0 // P298: nor how many drawn fences wait (the waiting line)
            },
            { onWipe?.invoke() }, // what the sign-up's desk holds in memory (the request, the form's copy with the photo)
            { tracer.clear() },
            { TestParts.forgetDrafts() },
            { forgetAttendanceDrafts() },
            { InboxIds.clear() },
            { forgetServerTasks() },
            { check(forgetServerFiles(app)) }, // the files opened from Drive and the request IDs of links (DF14)
            { check(Crashes.forget(app)) },
            { check(KeptCopies.wipe(app)) },
            {
                SettingsInUse.now = AppSettings.parse(base).settings
                SettingsInUse.windows = com.example.erp.core.DecisionWindows.NONE
            },
            // P298: the kept site maps and their open copies (`Safe.wipe` does it too); false when a file stays.
            { check(ServerSiteMaps.wipe(app)) },
            { check(AppUpdate.wipe(app)) }, // P384, item 18
            // Last: a sign-out's mark ([SIGN_OUT_DUE], P331) is in this file. It stays, alone, while something above failed
            // (Opus review of 9cd367587): the next start then wipes again, also without the note, and says when it is done.
            // The file keeps its time, from which [finishWipe] counts [ERASE_AFTER_MS]: else each failed start began the day anew.
            // 0: a write Android refused before left no file; its time is unknown, so the day begins now (later, never sooner).
            {
                val file = prefsFile(app, FILE)
                val since = file.lastModified()
                check(prefs.edit().clear().apply { if (failed && marked) putBoolean(SIGN_OUT_DUE, true) }.commit())
                if (failed && marked && since > 0) file.setLastModified(since)
            },
        ).forEachIndexed { step, run ->
            // P323 (round-2 audit R2-2, proposal H): a step that throws never stops the others nor the app's start; the note
            // stays, so the whole wipe runs again at the next start. Only the step's number is logged (nothing of the person).
            try {
                wipeStepFault(step)
                run()
            } catch (e: Throwable) {
                caught(e, "step $step")
            }
            afterWipeStep(step)
        }
        // P323 (Opus review of 73c687413, 1a and 4): the app is locked whatever the steps did; then an error of the
        // machine itself (out of memory, ...) ends the process as before, the note kept.
        try {
            Session.lock()
        } catch (e: Throwable) {
            caught(e, "lock")
        }
        // P323 (Opus review of cfa697fe8, 1): a note refused before the steps is written now that they made room, so the next
        // start runs the whole wipe again. Refused once more: only this run is held (the decision entry's known limit).
        if (!noted) noteStuck = !note()
        fatal?.let { throw it }
        chatGoodbye()
        if (!failed) {
            // P323 (owner's review of 3086bd617, 2): a note that stays on the storage would wipe the next person's work at
            // the next start; tried once more, and if it still stays, this run lets nobody sign in (the door says so).
            fun removed() = written(false) { wiping(app).edit().remove(WIPE_STARTED).remove(FAILED_STARTS).commit() }
            if (removed() || removed()) {
                noteStuck = false
                eraseReady = false
            } else {
                noteStuck = true
                failed = true
            }
        }
        // Left alone by a wipe that finished: the door still says "not finished" for a moment, with the sentence shown until now.
        if (failed) storageFull = !noted && noteStuck && freeBytes(app) < FULL_BYTES
        return !failed
    }

    // P323 (owner's condition 2): a wipe stopped half-way is finished here, before this account is handed to anyone: no
    // stored sign-in, QR or key sign-in, alert or call can use what is left. Last in the class, after every field it uses.
    // P331: also a sign-out the app was closed in before its wipe began (the mark alone): the wipe, nothing is sent, and the
    // person reads that the sign-out is done, or that it is not finished.
    init {
        if (signOutMarked(app)) show(Door.Out(if (wipe()) SIGNED_OUT else SIGNOUT_UNFINISHED)) else wipeCleared()
    }

    /**
     * P323 (Opus re-review of a508a5c75, 1): a wipe left unfinished runs again; true when none is due any more. Still
     * unfinished: the door says so and the caller starts no sign-in (no endless "Busy").
     */
    @Synchronized
    private fun wipeCleared(): Boolean {
        if (!wipeDue(app)) return true
        val done = wipe()
        // Finished on a rerun: the door no longer says "not finished", which the page draws.
        if (!done) show(Door.Out(SIGNOUT_UNFINISHED)) else if ((door as? Door.Out)?.why == SIGNOUT_UNFINISHED) show(Door.Out(SIGNED_OUT))
        return done
    }

    /**
     * P323 (Opus re-reviews of 8d02ee56a and 798c37461): for the sign-up ([SignupDesk]): a wipe left unfinished is run
     * again; true only while it is still unfinished (the door says so), and then nothing may go to the sign-in service
     * or the server, so no invitation is spent and no request is sent only to be erased. Finished: the tap goes on.
     */
    fun wipeHolds(): Boolean = !wipeCleared()

    companion object {
        /**
         * b121: the same user name: ASCII only, compared in lower case with the root locale (never the phone's language).
         * A name with any other letter is taken as a different person (never wrongly the same).
         */
        internal fun samePerson(a: String, b: String): Boolean =
            a.all { it.code < 128 } && b.all { it.code < 128 } && a.lowercase(java.util.Locale.ROOT) == b.lowercase(java.util.Locale.ROOT)

        /** G4 for the team's marks (b38), registered once; it uses the newest account. */
        internal val teamLastSync = com.example.erp.face.PhoneFaces.LastSync { context, _, sameSignIn, progress ->
            val account = teamAccount ?: return@LastSync
            val made = account.signInNumber
            com.example.erp.face.TeamMarks.lastSync(context, account.transportFor(made), account.readerFor(made), account.tracer, sameSignIn, progress)
        }

        @Volatile
        private var teamAccount: Account? = null

        const val FILE = "account"

        /** P331: a sign-out was asked for and the phone is not wiped yet; in [FILE], which the wipe clears. */
        internal const val SIGN_OUT_DUE = "sign-out-due"

        /** P331: the person in [FILE] tapped OK on the reports' notice, with or without the speed record's sentence. */
        internal const val REPORTS_NOTICE = "reports-notice"

        /**
         * P336: the person in [FILE] tapped OK on the notice that names the daily speed record (its text since 23 Dec
         * 2026). An OK on the text before it set only [REPORTS_NOTICE]: it allows no speed record, and the notice is due.
         */
        internal const val SPEED_NOTICE = "speed-notice"

        /** As [reportsAllowed], for the speed records: in a build that names whom to ask, after that OK. */
        internal fun speedAllowed(context: Context) = reportsContact.isNotEmpty() && context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getBoolean(SPEED_NOTICE, false)

        /** P331: whom the reports' notice names (the build's private `erpReportsContact`); a test sets its own. */
        internal var reportsContact: String = BuildConfig.REPORTS_CONTACT

        private fun signOutMarked(context: Context) = context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getBoolean(SIGN_OUT_DUE, false)

        /**
         * The person was told that what waits here is erased: from the mark on nothing of it goes, nor while a wipe is due.
         * Both are asked here, so no caller can forget one: the mark ([SIGN_OUT_DUE], P331) stands from the tap, through the
         * reports' last seconds; the wipe's own note ([wipeDue], P323) from the wipe's first step to its end. [heldBack]
         * asks this for every signed call; the send job and the waiting check, with their own token, ask it themselves.
         */
        internal fun signOutDue(context: Context) = signOutMarked(context) || wipeDue(context)

        /** `bootstrap`'s refusal when the account may not use the app (P134). */
        private const val NO_ACCESS = "no_access"

        /** A 401's code when the account is switched off (DA-1, the owner's PR #286). */
        private const val ACCOUNT_DISABLED = "account_disabled"

        /** P216 (S9) `client_revoked`: the call's answer while the server does not take this app (kept, tried again). */
        private val PAUSED_REPLY = Reply.Answer(503, SignIn.PAUSED, mapOf("code" to SignIn.CLIENT_REVOKED))

        /**
         * How long a call waits for a renewal another call has on its way. The renewal itself may take up to
         * [com.example.erp.core.CallLimits.SAVE_MS] (b59 review SF1); a waiting call gives up sooner, as "no answer".
         */
        private const val RENEW_WAIT_MS = 25_000L
        private const val ERASE_DUE = "outbox-erase-due"

        /** In the safe: the numbers of the due erases that are done ([eraseDue]). */
        private const val ERASE_DONE = "outbox-erase-done"
        private const val ERASE_UNSAID = "outbox-erase-unsaid"

        /** P370: how long an erase waits for [counted]; a test sets its own. */
        internal var countWaitMs = 1_500L

        /** P323: the file and the note of a wipe under way; its own file, so the wipe's clearing of [FILE] keeps it. */
        internal const val WIPING = "account-wipe"
        internal const val WIPE_STARTED = "wipe-started"

        private fun wiping(context: Context) = context.applicationContext.getSharedPreferences(WIPING, Context.MODE_PRIVATE)

        private fun prefsFile(context: Context, name: String) = java.io.File(context.applicationContext.dataDir, "shared_prefs/$name.xml")

        /** P323: a wipe was started and not finished (the app was stopped half-way). */
        fun wipeDue(context: Context): Boolean = noteStuck || wiping(context).getBoolean(WIPE_STARTED, false)

        /**
         * P323 (owner's review of 3086bd617, 1 and 2): the note held in this run when the storage took neither its writing
         * nor its removal: no sign-in in this run until a wipe writes and removes it.
         */
        @Volatile
        internal var noteStuck = false

        /**
         * P323: this wipe's own write of its note reached the storage before its steps, so the next start surely runs it again
         * ([AppKey.forget]). False also when only a later or an earlier write did.
         */
        @Volatile
        internal var noteSaved = false

        /**
         * P323: the last wipe that failed could not write its note, and the phone has no space left: closing the app would
         * end the tries, so the person reads [SIGNOUT_STORAGE_FULL] in place of [SIGNOUT_UNFINISHED].
         */
        internal var storageFull by mutableStateOf(false)
            private set

        /** The space left for the app; a test sets its own. Below [FULL_BYTES] Android itself calls the storage full. */
        @SuppressLint("UsableSpace") // nothing is to be written: lint's getAllocatableBytes counts the cache too and may throw inside the wipe
        internal var freeBytes: (Context) -> Long = { it.dataDir.usableSpace }
        internal const val FULL_BYTES = 1L shl 20

        /** Runs the write ([writing]) or removal of the note, and the write of [SIGN_OUT_DUE]; replaced in tests only, to play a storage that refuses it. */
        internal var noteWritten: (writing: Boolean, run: () -> Boolean) -> Boolean = { _, run -> run() }

        /**
         * [noteWritten], where a write that throws counts as refused: a failed wipe. Android's `commit` answers false for a
         * full or broken storage. If the file cannot be loaded at all, the start stops at the read before it, as before.
         */
        private fun written(writing: Boolean, run: () -> Boolean): Boolean = try {
            noteWritten(writing, run)
        } catch (e: Exception) {
            android.util.Log.w("Account", "note not written (${e.javaClass.simpleName})")
            false
        }

        /**
         * P323: at the start of the app's process, before any screen, job, alert or receiver runs ([ErpApp]): a wipe
         * stopped half-way, or a sign-out the app was closed in before its wipe (P331), is finished (making the account
         * does it). Nothing is made when none is due.
         */
        @SuppressLint("UseKtx") // the suggested form hides whether the count was written
        fun finishWipe(context: Context) {
            if (one != null || !signOutDue(context)) return // an account made before: its wipe ran then, nothing runs here
            // Both read before the wipe: a removal of the note that the storage refused has already taken them from memory.
            val failed = wiping(context).getInt(FAILED_STARTS, 0) + 1
            // A sign-out the app was closed in before its wipe (P331) has no note yet: its mark's file says since when. Not the
            // note's file, which a finished wipe leaves empty, with the day of that earlier sign-out.
            val since = prefsFile(context, if (wiping(context).getBoolean(WIPE_STARTED, false)) WIPING else FILE).lastModified()
            fun kept() = written(true) { wiping(context).edit().putBoolean(WIPE_STARTED, true).putInt(FAILED_STARTS, failed).commit() }
            // Counted before it runs: a wipe that never comes back (a key chip that does not answer) has the phone end the app.
            if (!kept()) kept()
            if (failed <= ERASE_AFTER_STARTS) of(context) else {
                // Three starts did not finish it. It is tried all the same, but the page no longer waits for one that hangs.
                // An error of the machine itself (out of memory) no longer ends the app either, or the page would never come.
                val wipe = kotlin.concurrent.thread(name = "wipe") {
                    try {
                        of(context)
                    } catch (e: Throwable) {
                        android.util.Log.w("Account", "wipe at the start failed")
                    }
                }
                wipe.join(WIPE_WAIT_MS)
                if (wipe.isAlive) {
                    eraseReady = true
                    if (!wipeDue(context)) eraseReady = false // finished just now: the flag must not wait for the next sign-out
                    return
                }
            }
            if (!wipeDue(context)) return
            // Again: a removal the storage refused took note and count from memory, and the wipe may have made room for them.
            // A clock set far back or forward counts as old, so nobody waits for ever.
            eraseReady = failed >= ERASE_AFTER_STARTS ||
                (!(kept() || kept()) && kotlin.math.abs(System.currentTimeMillis() - since) >= ERASE_AFTER_MS)
        }

        /**
         * P323, the erase button (agreed 22 Dec 2026): how many starts of the app's process began the wipe and did not
         * finish it. Beside the note and taken away with it. Only [finishWipe] counts, so a screen made again, a second
         * account or a sign-in's own try never does.
         */
        internal const val FAILED_STARTS = "wipe-failed-starts"
        internal const val ERASE_AFTER_STARTS = 3

        /** From the fourth start on: how long the app's start waits for the wipe; well under the time the phone gives a start. */
        private const val WIPE_WAIT_MS = 5_000L

        /**
         * Where the count could not be written: the erase is offered this long after the last write of the note's file, or of
         * the account's file with P331's mark while there is no note.
         */
        internal const val ERASE_AFTER_MS = 24 * 3_600_000L

        /** This run's start failed and was the third, or a later one hangs (or [ERASE_AFTER_MS] spoke for it). */
        internal var eraseReady by mutableStateOf(false)

        /** P323: the erase button may be shown: only while a wipe is due, when nobody can be signed in ([tokens]). */
        fun eraseOffered(context: Context): Boolean = eraseReady && wipeDue(context)

        /**
         * P323: erases everything the app keeps on this phone, by Android's own "clear data": files, databases, keys,
         * jobs, alarms, notifications and granted permissions. True: Android took the request (it then ends the app); false:
         * it refused, and the phone stays blocked.
         */
        fun eraseApp(context: Context): Boolean = eraseOffered(context) && try {
            eraser(context)
        } catch (e: RuntimeException) { // a phone's own administration may protect the app's data (SecurityException)
            android.util.Log.w("Account", "erase refused")
            false
        }

        /** Replaced in tests only, to play a phone that refuses. */
        internal var eraser: (Context) -> Boolean = { it.getSystemService(ActivityManager::class.java).clearApplicationUserData() }

        /** Runs after each step of a wipe, by its number. Replaced in tests, to play the app stopped after a step. */
        internal var afterWipeStep: (Int) -> Unit = {}

        /** Runs inside each step of a wipe, before it, by its number. Replaced in tests, to play a step that throws. */
        internal var wipeStepFault: (Int) -> Unit = {}
        private const val USER = "user"
        private const val NAME = "name"
        private const val AWAY = "lock-away-minutes"
        private const val MISSES = "lock-misses"
        private const val OFFLINE = "lock-offline-hours"
        private const val ALERTS_TOLD = "alerts-registered"
        private const val ALERTS_FOR = "alerts-registered-for"

        /** S34: the server's `key_unused_days`, and when the app was last opened (the phone's clock). Not secrets. */
        internal const val UNUSED_DAYS = "key-unused-days"
        /** B70's last value from the server (plain: yes or no). */
        internal const val SIGNOUT_ON_UNAUTHORIZED_CLIENT = "signout-on-unauthorized-client"
        internal const val LAST_USED = "last-used"
        internal const val LAST_USED_WALL = "last-used-phone-clock"
        internal const val LAST_USED_SINCE_BOOT = "last-used-since-boot"
        internal const val LAST_USED_BOOT = "last-used-boot"
        /** B46: the last start answer the server gave. */
        internal const val ANSWER_SERVER = "last-answer-server"
        internal const val ANSWER_WALL = "last-answer-phone-clock"
        internal const val ANSWER_SINCE_BOOT = "last-answer-since-boot"
        internal const val ANSWER_BOOT = "last-answer-boot"
        internal const val SITE_ZONE = "last-answer-time-zone"
        private val USE_KEYS = listOf(LAST_USED, LAST_USED_WALL, LAST_USED_SINCE_BOOT, LAST_USED_BOOT, ANSWER_SERVER, ANSWER_WALL, ANSWER_SINCE_BOOT, ANSWER_BOOT, SITE_ZONE)

        /** The safe's names. The safe binds each value to its name, so one can never be read back as the other. */
        const val TOKENS = "erp-tokens"
        const val START = "erp-start"
        const val SIGNED_OUT = "Your sign-out is successful. Your private key and data are erased."
        /** P323: a sign-out whose wipe had a failed step; it is finished at the next start. */
        const val SIGNOUT_UNFINISHED = "Sign-out is not finished. Close and open the app to finish it."

        /** P323 (the owner, 22 Dec 2026): the same while [storageFull]; coming back to the app finishes it (`MainActivity.onStart`). */
        const val SIGNOUT_STORAGE_FULL = "This phone's storage is full. Free some space, then come back to this app to finish signing out."

        /** The fields of `bootstrap` that are lists; every other field stays text (or yes/no, below). */
        private val LISTS = setOf("roles", "sites", "check_in_sites", "role_words", "mailboxes", "granted")

        // Holds only the application's context (Account, Safe and PhoneLock each take applicationContext), which
        // lives as long as the app itself: no screen is kept alive by it.
        @SuppressLint("StaticFieldLeak")
        @Volatile
        private var one: Account? = null

        /** The app's one account: a sign-in in the browser outlives the screen that started it. */
        fun of(context: Context): Account = one ?: synchronized(this) {
            one ?: Account(
                context,
                SignInConfig(BuildConfig.SERVER, BuildConfig.CLIENT_ID, BuildConfig.APP_LINK_HOST, BuildConfig.APP_LINK_PATH),
                BuildConfig.VERSION_NAME,
                PhoneLock(context.applicationContext),
                Tracer(),
                TestParts.serverSettings,
                askAddress = if (AlertCenter.connect(context.applicationContext)) ({ AlertCenter.addressNow() }) else null,
                boot = { android.provider.Settings.Global.getInt(context.applicationContext.contentResolver, android.provider.Settings.Global.BOOT_COUNT, -1) },
                autoTime = { android.provider.Settings.Global.getInt(context.applicationContext.contentResolver, android.provider.Settings.Global.AUTO_TIME, 0) == 1 },
            ).also { one = it }
        }

        /** The start answer as one text for the safe: each field as the connection read it. */
        internal fun startText(fields: Map<String, String?>): String = JSONObject().apply { for ((name, value) in fields) put(name, value ?: JSONObject.NULL) }.toString()

        /**
         * The kept text as the plain values the rules read: `settings` as a Map, `roles` and `sites` as Lists.
         * A part that cannot be read is handed on as it is, and the rules say what they make of it.
         */
        internal fun startMap(text: String): Map<String, Any?> {
            val json = try {
                JSONObject(text)
            } catch (e: JSONException) {
                return emptyMap() // not a start answer: the rules answer "unreadable"
            }
            return json.keys().asSequence().associateWith { name ->
                val value = if (json.isNull(name)) null else json.optString(name)
                try {
                    when {
                        value == null -> null
                        name == "settings" || name == "decision_windows" -> settingsMap(JSONObject(value)) // P311: an object too
                        // The lists of `bootstrap` (API.md; P142 `role_words`, M3 `mailboxes`): kept as text, read as lists.
                        name in LISTS -> settingsMap(JSONObject().put("list", JSONArray(value)))["list"]
                        // `bootstrap`'s yes/no fields (API.md): `manager`, `hr` (P158), `hr_head` (P159) and `has_mailbox`.
                        name == "manager" || name == "hr" || name == "hr_head" || name == "has_mailbox" || name == "fence_times" -> value == "true" || value == "1"
                        else -> value
                    }
                } catch (e: JSONException) {
                    value
                }
            }
        }
    }
}
