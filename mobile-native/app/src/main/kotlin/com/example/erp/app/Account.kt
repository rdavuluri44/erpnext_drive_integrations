package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import android.os.SystemClock
import androidx.core.content.edit
import com.example.erp.core.AppSettings
import com.example.erp.core.Door
import com.example.erp.core.Earlier
import com.example.erp.core.LockNumbers
import com.example.erp.core.Outcome
import com.example.erp.core.Reply
import com.example.erp.core.Returned
import com.example.erp.core.Saver
import com.example.erp.core.SignIn
import com.example.erp.core.SignInConfig
import com.example.erp.core.SignInFailure
import com.example.erp.core.Start
import com.example.erp.core.TokenAnswer
import com.example.erp.core.Tokens
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.security.SecureRandom
import java.util.UUID
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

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
 * - who is signed in and the three lock numbers: plain, because the door needs them before the fingerprint.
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
) {
    private val app = context.applicationContext
    private val prefs = app.getSharedPreferences(FILE, Context.MODE_PRIVATE)
    private val safe = Safe(app)
    private val http: HttpTransport? = if (config.ready) HttpTransport(config.server) else null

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

    /** Held for the whole of one renewal, network and all; never while holding this object's own lock. */
    private val renewing = Any()

    /**
     * Which sign-in this is: changed by a wipe, an ending and every new sign-in. A call or renewal that was on its way
     * before the change writes and ends nothing when it comes back (review, 30 Nov: a renewal that answered after
     * sign-out put the old person's tokens back, or ended the next person's sign-in).
     */
    @Volatile
    private var generation = 0

    @Volatile
    var door: Door = Door.Out()
        private set

    /** Told after every change of [door], from whichever thread made it. */
    @Volatile
    var onChange: () -> Unit = {}

    private fun show(next: Door) {
        door = next
        onChange()
    }

    /** The ID of the person whose data this phone holds; null when it holds nobody's. Not a secret. */
    val user: String? get() = prefs.getString(USER, null)

    /** The lock numbers kept for the door (S23); null before the first start answer. */
    val keptLock: LockNumbers?
        get() = if (prefs.contains(AWAY)) LockNumbers(prefs.getInt(AWAY, 0), prefs.getInt(MISSES, 0), prefs.getInt(OFFLINE, 0)) else null

    /** A finished sign-in waits in memory for the key to be made. */
    val waiting: Boolean get() = fresh != null

    /** The settings at the door, before anyone opened the app: nobody's, with the kept lock numbers where stricter. */
    fun doorSettings(): AppSettings = AppSettings.parse(base + LockNumbers.of(AppSettings.parse(base).settings).stricter(keptLock).asSettings()).settings

    private fun id() = UUID.randomUUID().toString()

    private fun secret() = SignIn.secret(ByteArray(32).also { SecureRandom().nextBytes(it) })

    /**
     * The pair in use. Nothing while the app is locked (owner's review, 30 Nov: a renewal that answered after the app
     * locked left its pair handed out from memory); a pair waiting in memory then waits only for [settle]. Before the
     * phone's key exists, the first sign-in's pair is the one in memory.
     */
    private fun tokens(): Tokens? = if (PhoneLock.hasKey(app) && !Session.isOpen) null else waitingPair() ?: Tokens.parse(safe.get(TOKENS))

    /** [fresh], unless it was renewed under a key that is gone since. */
    private fun waitingPair(): Tokens? = fresh?.takeIf { freshKey == null || freshKey == PhoneLock.keyId(app) }

    /**
     * S1, S7: a new attempt. The address for the phone's browser, or null for a build that can sign in nowhere
     * (S29). An earlier attempt is worthless from here on.
     */
    @Synchronized
    fun begin(): String? {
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
        show(Door.Busy)
        val answer = SignIn.tokens(http.form(SignIn.TOKEN, SignIn.form(SignIn.exchangeForm(config, checked.code, made.verifier)), id()), wall())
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

    /** The same for calls that only read: sent as GET (see [HttpTransport.callAs]). */
    val reader = Transport { method, args, trackingId -> signedCall(method, args, trackingId, read = true) }

    private fun signedCall(method: String, args: Map<String, String?>, trackingId: String, read: Boolean): Reply {
        val http = http ?: return Reply.NoConnection("no server address is set in this build")
        val mine = generation
        // Nothing is sent for nobody: locked, or signed out.
        val first = usable(mine) ?: return Reply.Answer(401)
        val reply = http.callAs(first.access, method, args, trackingId, read)
        if (reply !is Reply.Answer || reply.status != 401) return reply
        // The server refused the token although the clock said it was good: one renewal, the call once more (S12).
        // A renewal without an answer keeps the sign-in (S14), so the call is "no connection", never "signed out".
        // A call of a sign-in that changed meanwhile answers as refused, never as "no connection" to try again.
        val second = renew(first, mine) ?: return if (generation != mine || tokens() == null) reply else Reply.NoConnection("the renewal got no answer")
        // Another sign-in began meanwhile: this call was this person's and is never sent under the next one's pair
        // (owner's review, 30 Nov: A's selfie and place under B's account).
        if (generation != mine) return reply
        val again = http.callAs(second.access, method, args, trackingId, read)
        if (again is Reply.Answer && again.status == 401) ended(mine) // S15: never a loop
        return again
    }

    private fun usable(mine: Int): Tokens? {
        val now = tokens() ?: return null
        return if (SignIn.renewDue(now, wall())) renew(now, mine) ?: tokens()?.takeIf { generation == mine } else now
    }

    /** One renewal at a time: two calls must never both spend the same renewal token. Null: none was made. */
    private fun renew(old: Tokens, mine: Int): Tokens? = synchronized(renewing) {
        val http = http ?: return null
        // The sign-in the call belongs to has ended meanwhile: no pair of the next one is handed to it.
        if (generation != mine) return null
        val now = tokens() ?: return null
        if (now.access != old.access) return now // another call of this same sign-in renewed it in the meantime
        val refresh = now.refresh
        if (refresh == null) {
            ended(mine)
            return null
        }
        when (val answer = SignIn.tokens(http.form(SignIn.TOKEN, SignIn.form(SignIn.renewForm(config, refresh)), id()), wall(), before = now)) {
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
            is TokenAnswer.NoAnswer -> null // S14: the server did not say no
        }
    }

    /**
     * The server ended the sign-in. The tokens go; the person's other data stays for when they sign in again.
     * [of]: the sign-in the refusal was about; an ending of an earlier one changes nothing now.
     */
    @Synchronized
    private fun ended(of: Int) {
        if (of != generation) return
        generation++
        fresh = null
        freshStart = null
        freshOwner = null
        freshKey = null
        safe.remove(TOKENS)
        safe.remove(START)
        show(Door.Out(SignInFailure.ENDED.sentence))
    }

    /**
     * Asks the server who this is and what it allows (`bootstrap`), at sign-in and after every opening of the app
     * (S19 to S27). Without an answer the last one, kept in the safe, stays in use.
     */
    fun start() {
        if (tokens() == null) return
        val result = Saver(tracer, transport).save(id(), "Start", SignIn.BOOTSTRAP, emptyMap())
        // The server ended the sign-in on the way (the door says so already), or the app locked: nothing to show.
        if (tokens() == null) return
        when (result.outcome) {
            Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> use(startText(result.fields), firstHand = true)
            Outcome.NOT_ALLOWED -> show(Door.Stuck(SignInFailure.NOT_ALLOWED.sentence, retry = false))
            // No answer, or one that is not a start: what the last start said stays (S27); without one, try again (S26).
            else -> if (door !is Door.In && door !is Door.Update) show(Door.Stuck(SignIn.startTrouble(result.outcome).sentence, retry = true))
        }
    }

    /** "Try again" on a sign-in that got stuck. */
    fun retry() {
        show(Door.Busy)
        start()
    }

    /** One start answer, fresh from the server ([firstHand]) or the one kept in the safe. */
    @Synchronized
    private fun use(text: String, firstHand: Boolean) {
        val answer = startMap(text)
        val who = SignIn.who(answer)
        if (firstHand && who != null) {
            if (SignIn.earlier(user, who) == Earlier.DIFFERENT_PERSON) {
                // S24: the earlier person's data goes, the key too, before anything of this one is written.
                val mine = tokens()
                wipe()
                fresh = mine
            }
            prefs.edit(commit = true) { putString(USER, who) }
            freshOwner = who
            freshStart = text
        }
        when (val start = SignIn.start(answer, appVersion, keptLock)) {
            Start.Unreadable -> if (door !is Door.In && door !is Door.Update) show(Door.Stuck(SignInFailure.WHO_UNKNOWN.sentence, retry = true))
            is Start.Update -> show(Door.Update(start.have, start.need))
            is Start.Go -> {
                if (firstHand) prefs.edit(commit = true) {
                    putInt(AWAY, start.lock.awayMinutes)
                    putInt(MISSES, start.lock.misses)
                    putInt(OFFLINE, start.lock.offlineHours)
                }
                SettingsInUse.now = start.settings.settings
                show(Door.In(start.person, start.newerServer, start.settings.problems))
            }
        }
        settle()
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
        settle()
        if (tokens() == null) {
            if (door !is Door.Out) show(Door.Out())
            return false
        }
        if (door !is Door.In && door !is Door.Update) {
            val kept = freshStart ?: safe.get(START)
            // Signed in, but nothing says as whom yet (the first start never came): the server is asked now.
            if (kept == null) show(Door.Busy) else use(kept, firstHand = false)
        }
        return true
    }

    /**
     * S16, S17: sign-out. The phone is wiped before this returns. What it returns tells the server (the alert
     * address removed, the token revoked) and must run off the main thread; without a connection it says so.
     * @param alertAddress this phone's delivery address for alerts, when it has one.
     */
    fun signOut(alertAddress: String?): () -> Unit {
        // A pair waiting in memory is told to the server too: ending a pair is not handing it out (second review).
        val last = tokens() ?: fresh
        wipe()
        show(Door.Out(SIGNED_OUT))
        return {
            val http = http
            if (last != null && http != null) {
                fun ok(reply: Reply) = reply is Reply.Answer && reply.status in 200..299
                // The alert address first: it needs the token that the second call ends.
                val forgotten = alertAddress == null || ok(http.callAs(last.access, SignIn.FORGET_PHONE, mapOf("token" to alertAddress), id()))
                val revoked = ok(http.form(SignIn.REVOKE, SignIn.form(mapOf("token" to last.access, "client_id" to config.clientId)), id(), bearer = last.access))
                // Shown only while the person still reads "signed out": never over a new sign-in.
                if (!(forgotten && revoked) && door == Door.Out(SIGNED_OUT)) show(Door.Out("$SIGNED_OUT $NOT_TOLD"))
            }
        }
    }

    /**
     * Sign-out, and a different person signing in (S24). Wiped, all of it:
     * 1. the attempt in the browser and a sign-in waiting in memory;
     * 2. the fingerprint key, its locked data key and the count of misses (`PhoneLock.forget`);
     * 3. the safe, whole: the tokens, the server's last start answer (person, roles, sites, settings), the test note;
     * 4. the open app (the data key in memory is overwritten);
     * 5. every alert on the phone, the reminder alarm and what the alerts remembered;
     * 6. who was signed in and the kept lock numbers (this class's plain file);
     * 7. the Data trace list;
     * 8. the unsent leave form, the unsent new task and the unsent attendance (own and team) with their request IDs,
     *    and a photo the camera left in the app's cache;
     * 9. the settings in use, back to those of nobody.
     * Not wiped: the two Outdoor switches of Display, which are the phone's and say nothing about a person.
     * There are no cached lists yet; whichever piece adds one adds it here.
     */
    @Synchronized
    private fun wipe() {
        generation++
        attempt = null
        fresh = null
        freshStart = null
        freshOwner = null
        freshKey = null
        lock.forget()
        prefs.edit(commit = true) { clear() }
        tracer.clear()
        forgetHrDraft()
        forgetTaskDraft()
        forgetAttendanceDrafts()
        forgetPhotos(app)
        SettingsInUse.now = AppSettings.parse(base).settings
    }

    companion object {
        const val FILE = "account"
        private const val USER = "user"
        private const val AWAY = "lock-away-minutes"
        private const val MISSES = "lock-misses"
        private const val OFFLINE = "lock-offline-hours"

        /** The safe's names. The safe binds each value to its name, so one can never be read back as the other. */
        const val TOKENS = "erp-tokens"
        const val START = "erp-start"
        const val SIGNED_OUT = "You are signed out. Nothing of yours is kept on this phone."
        const val NOT_TOLD = "The server could not be told just now. What it gave this phone is erased here, and the server ends it when it runs out."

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
                if (BuildConfig.DEBUG) STAND_IN_SERVER else emptyMap(),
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
                        name == "settings" -> settingsMap(JSONObject(value))
                        name == "roles" || name == "sites" -> settingsMap(JSONObject().put("list", JSONArray(value)))["list"]
                        name == "manager" -> value == "true" || value == "1"
                        else -> value
                    }
                } catch (e: JSONException) {
                    value
                }
            }
        }
    }
}
