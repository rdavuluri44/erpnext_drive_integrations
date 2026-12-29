package com.example.erp.app

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.erp.core.Jmap
import com.example.erp.core.MailAttachment
import com.example.erp.core.MailGate
import com.example.erp.core.MailReply
import com.example.erp.core.MailResult
import com.example.erp.core.MailSession
import com.example.erp.core.MailSignIn
import com.example.erp.core.MailSignInConfig
import com.example.erp.core.MailSignInFailure
import com.example.erp.core.MailTrouble
import com.example.erp.core.MailWindow
import com.example.erp.core.OpenedMail
import com.example.erp.core.TextPart
import com.example.erp.core.SignIn
import com.example.erp.core.TokenAnswer
import com.example.erp.core.Tokens
import java.security.SecureRandom
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONException
import org.json.JSONObject

/**
 * Mail on this phone (b61; the rules are in core `Jmap`, rows J1-J25): the second sign-in, its pair, the session and the
 * kept copies of the recent mail. Everything is in its own sealed file ([Safe.MAIL]), emptied by every [Safe.wipe]
 * (sign-out, another person, the key erased or made anew) and by any ending of the ERP sign-in ([forget]); nothing is
 * shown past the offline hours ([MailSignIn.gate]). Calls run off the main thread.
 *
 * @param http the mail connection (an [HttpTransport] on the mail host, with the sign-in service as its other host);
 *   null in a build without the mail values.
 * @param running a clock the person cannot set (the time since boot), for the 10 minutes of a sign-in.
 * @param user who is signed in to the ERP now: a mail sign-in started for one person is never finished for another.
 */
class MailLink(
    context: Context,
    val config: MailSignInConfig,
    private val http: HttpTransport?,
    private val running: () -> Long,
    private val user: () -> String?,
    private val wall: () -> Long = System::currentTimeMillis,
    private val random: () -> ByteArray = { ByteArray(32).also { SecureRandom().nextBytes(it) } },
) {
    private val app = context.applicationContext
    private val safe = Safe(app, Safe.MAIL)

    /** [made]: the wipe count when it began; a wipe in between means its pair is never stored. */
    private class Attempt(val state: String, val verifier: String, val startedAt: Long, val user: String, val made: Int)

    @Volatile
    private var attempt: Attempt? = null

    /** The mail sign-in ended (renewal refused, a 401 after a renewal): "Sign in to mail again" until the next one. */
    @Volatile
    var ended = false
        private set

    /** One renewal at a time (J25): a second caller waits and then uses the pair the first one stored. */
    private val renewing = Any()

    val signedIn: Boolean get() = Tokens.parse(safe.get(TOKENS)) != null

    fun gate(modules: List<String>, hasMailbox: Boolean, open: Boolean, offlineDue: Boolean): MailGate =
        MailSignIn.gate(modules, hasMailbox, open, offlineDue, config.ready && http != null, open && signedIn, ended)

    /** A mail sign-in is under way (Compose state): the button waits, and a tap never crosses the round that runs by itself. */
    var signingIn by mutableStateOf(false)
        private set

    private val work = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    @Synchronized
    private fun begun(): Boolean = !signingIn.also { signingIn = true }

    /**
     * J21-J24 (P392): one mail sign-in inside the app: [walk] to the return, its code exchanged, the pair sealed. [done]
     * once, on any thread, after that; at once, with nothing asked, while another mail sign-in runs. With a pair kept, or
     * the app locked, nothing is asked either.
     */
    fun signIn(walk: Walk, done: () -> Unit) {
        if (!begun()) return done()
        val mine = generation
        note = null
        work.launch {
            try {
                if (Session.isOpen && !signedIn) {
                    val why = signInRound(walk)
                    write(mine) { note = why; true } // after a wipe it is another person's
                }
            } finally {
                signingIn = false
                done()
            }
        }
    }

    private suspend fun signInRound(walk: Walk): MailSignInFailure? = try {
        val back = CompletableDeferred<String?>()
        val link = begin()?.let { address ->
            walk(address) { back.complete(it) }
            withTimeoutOrNull(SignIn.RETURN_WITHIN_MS) { back.await() }
        }
        if (link == null) MailSignInFailure.NOT_OPENED else finish(link)
    } catch (e: Exception) {
        MailSignInFailure.NOT_OPENED
    } finally {
        attempt = null // its return came, or none will
    }

    /** J21: a new attempt; the address the app walks to, or null for a build without the mail values. */
    @Synchronized
    internal fun begin(): String? {
        val who = user() ?: return null
        val made = Attempt(SignIn.secret(random()), SignIn.secret(random()), running(), who, generation)
        val address = MailSignIn.authorise(config, made.state, made.verifier) ?: return null
        attempt = made
        return address
    }

    /**
     * J22-J24: a return. Null when the mail sign-in is done (the pair sealed); else why not. A wrong link leaves the
     * attempt in progress (another app cannot cancel it); any other answer ends it.
     */
    internal fun returned(link: String): MailSignInFailure? = finish(link).also { note = it }

    /** What the last mail sign-in ended with, for the Mail place to say once; null: nothing to say. */
    @Volatile
    var note: MailSignInFailure? = null

    private fun finish(link: String): MailSignInFailure? {
        val pending = synchronized(this) { attempt }
        val (code, why) = MailSignIn.checkReturn(config, pending?.state, pending?.startedAt ?: 0, running(), link)
        if (why == MailSignInFailure.WRONG_LINK && pending != null) return why
        // Locked: nothing is exchanged, so no pair exists that could not be kept; the attempt stays for its 10 minutes.
        if (code != null && pending != null && !Session.isOpen) return MailSignInFailure.LOCKED
        val made = synchronized(this) { if (attempt === pending) attempt.also { attempt = null } else null }
        if (code == null || made == null || made.user != user()) return why ?: MailSignInFailure.NOT_EXPECTED
        val http = http ?: return MailSignInFailure.NOT_EXPECTED
        val answer = SignIn.tokens(http.signInForm(MailSignIn.TOKEN, SignIn.form(MailSignIn.exchangeForm(config, code, made.verifier))), wall())
        MailSignIn.failure(answer)?.let { return it }
        val got = (answer as TokenAnswer.Got).tokens
        // Stored before it is used; a pair that cannot be kept (locked or wiped meanwhile, the phone cannot write it) is revoked.
        if (!store(made.made, got)) return MailSignInFailure.NOT_EXPECTED.also { revoke(got) }
        ended = false
        return null
    }

    /** The pair written only while the app is open and no wipe came since [mine] (one lock with every wipe). */
    private fun store(mine: Int, tokens: Tokens): Boolean = write(mine) { Session.isOpen && safe.put(TOKENS, tokens.sealed()) }

    /** [block] under [MAIL_LOCK], only when no wipe came since [mine]: a call on its way never undoes a wipe. */
    private fun write(mine: Int, block: () -> Boolean): Boolean = synchronized(MAIL_LOCK) { generation == mine && block() }

    /** Best effort: a pair the phone could not keep is ended at the sign-in service. */
    private fun revoke(tokens: Tokens) {
        val refresh = tokens.refresh ?: return
        http?.signInForm(MailSignIn.REVOKE, SignIn.form(MailSignIn.revokeForm(config, refresh)))
    }

    /**
     * J25: the pair to use, renewed first when the clock says it is about to run out, or when [refused] is the access
     * the mail host just refused. Null: none (locked, signed out, the renewal refused or not stored).
     */
    private fun pair(mine: Int, refused: String? = null): Tokens? = synchronized(renewing) {
        if (generation != mine) return null // a wipe came: the pair kept now is not this call's
        val now = Tokens.parse(safe.get(TOKENS)) ?: return null
        // Another caller renewed meanwhile: its pair is the one to use.
        if (refused != null && now.access != refused) return now
        if (refused == null && !SignIn.renewDue(now, wall())) return now
        val refresh = now.refresh ?: return null.also { if (refused != null) end(mine) }
        val http = http ?: return null
        val reply = http.signInForm(MailSignIn.TOKEN, SignIn.form(MailSignIn.renewForm(config, refresh)))
        val answer = SignIn.tokens(reply, wall(), before = now)
        when {
            // The new renewal stored before use; one that cannot be kept (a wipe came meanwhile) is revoked.
            answer is TokenAnswer.Got -> if (store(mine, answer.tokens)) answer.tokens else null.also { revoke(answer.tokens) }
            MailSignIn.renewalRefused(reply) -> null.also { end(mine) }
            else -> if (refused == null) now else null // kept; a refused access is not sent again
        }
    }

    /**
     * The mail sign-in ended: mail only is wiped; the rest of the app is untouched. Never when a wipe came since [mine]:
     * a late answer to an earlier sign-in says nothing about the mail kept now. True when it was wiped.
     */
    private fun end(mine: Int): Boolean = write(mine) {
        emptied()
        ended = true
        true
    }

    /** Under [MAIL_LOCK]: everything of mail goes; without this link's own lock ([forget] holds it while it waits for that one). */
    private fun emptied() {
        attempt = null
        reset()
        wipe(app)
    }

    /** The mail server's word that this mail sign-in is not to be kept: dropped first, then revoked, best effort. */
    private fun dropped(mine: Int) {
        val tell = revokedLater()
        if (write(mine) { emptied(); true }) tell()
    }

    /**
     * P392: the start answer lists no mailbox while a pair is kept. That list is empty also when the sign-in service could
     * not be asked, so the mail server itself is asked, once. Mail is wiped only on a clear answer: a well-formed session
     * without any mail account, a renewal refused with `invalid_grant`, or a 401 after a renewal. A 403, a 429, a failure, a
     * page, no connection, an unsafe one: everything stays, and the next start answer asks again. Off the main thread.
     */
    fun check() {
        if (!signedIn) return
        val mine = generation
        val body = (call(config.session, null) as? MailReply.Answer)?.takeIf { it.status in 200..299 }?.body ?: return
        // Whose it is was asked at the sign-in: here only whether any mailbox is open to it.
        val own = body["username"] as? String ?: return
        if (Jmap.session(body, config.session, listOf(own)) == MailResult.Failed(MailTrouble.NO_MAILBOX)) dropped(mine)
    }

    /**
     * One mail call with the pair; a 401 renews once and the call goes once more; a second 401 ends mail. [none]: no
     * pair; [lost]: the renewal got no answer.
     */
    private fun <T> withPair(none: T, lost: T, refused: (T) -> Boolean, send: (HttpTransport, String) -> T): T {
        val http = http ?: return lost
        val mine = generation
        val first = pair(mine) ?: return none
        val reply = send(http, first.access)
        if (!refused(reply)) return reply
        val second = pair(mine, refused = first.access) ?: return if (ended) reply else lost
        return send(http, second.access).also { if (refused(it)) end(mine) }
    }

    private fun call(address: String, json: Map<String, Any?>?): MailReply =
        withPair(MailReply.Answer(401, null), MailReply.NoConnection, { it is MailReply.Answer && it.status == 401 }) { http, access -> http.mail(address, json, access) }

    /**
     * J1-J5: the session, read again when [fresh] or when none is kept. OTHER_PERSON, and the mail server's own NO_MAILBOX
     * (P392): the mail sign-in is not kept. An empty [mailboxes] is no word about either ("not known" looks the same):
     * nothing is asked, and nothing kept goes.
     */
    fun session(mailboxes: List<String>, fresh: Boolean = false): MailResult<MailSession> {
        if (mailboxes.isEmpty()) return MailResult.Failed(MailTrouble.NO_MAILBOX)
        if (!fresh) safe.get(SESSION)?.let(::plain)?.let { kept -> (Jmap.session(kept, config.session, mailboxes) as? MailResult.Got)?.let { return it } }
        val mine = generation
        val reply = call(config.session, null)
        val answer = (reply as? MailReply.Answer)?.takeIf { it.status in 200..299 }
        if (answer == null) return MailResult.Failed(Jmap.trouble(reply))
        val got = Jmap.session(answer.body, config.session, mailboxes)
        // Another person's mail sign-in, or one without any mailbox: its pair is dropped before anything of it is stored.
        if (got is MailResult.Failed && (got.why == MailTrouble.OTHER_PERSON || got.why == MailTrouble.NO_MAILBOX)) dropped(mine)
        if (got is MailResult.Got) write(mine) {
            safe.put(SESSION, jsonOf(answer.body).toString())
            val open = got.value.accounts.map { WINDOW + it.id }.toSet()
            safe.names().filter { it.startsWith(WINDOW) && it !in open }.forEach(safe::remove) // an account no longer open
            true
        }
        return got
    }

    /** The kept copy of [account] (J18); null when there is none, the app is locked, or it is damaged. */
    fun kept(account: String): MailWindow? = safe.get(WINDOW + account)?.let(::plain)?.let(Jmap::kept)?.takeIf { it.account == account }

    /**
     * J6-J12: one refresh of [account]: only the changes since the kept state, else the recent window. A good answer is
     * kept sealed; a mail account no longer open drops its copy.
     */
    fun refresh(session: MailSession, account: String): MailResult<MailWindow> {
        // Only an account the session lists is ever asked for; one no longer listed drops its copy.
        if (session.accounts.none { it.id == account }) return MailResult.Failed(MailTrouble.BOX_GONE).also { safe.remove(WINDOW + account) }
        val mine = generation
        val kept = kept(account)
        val result = kept?.let { k -> Jmap.changes(session, k)?.let { Jmap.applyChanges(call(session.apiUrl, it), session, k) } } ?: MailResult.ReadAgain
        val got = if (result == MailResult.ReadAgain) Jmap.window(call(session.apiUrl, Jmap.refresh(session, account)), session, account) else result
        when {
            got is MailResult.Got -> write(mine) { safe.put(WINDOW + account, jsonOf(Jmap.keep(got.value)).toString()) }
            got is MailResult.Failed && got.why == MailTrouble.BOX_GONE -> write(mine) { safe.remove(WINDOW + account); true }
        }
        return got
    }

    /** J15, J16: one mail's text; never kept on the phone. */
    fun open(session: MailSession, account: String, mail: String): MailResult<OpenedMail> =
        if (session.accounts.none { it.id == account }) MailResult.Failed(MailTrouble.BOX_GONE)
        else Jmap.opened(call(session.apiUrl, Jmap.open(account, mail)), session)

    /**
     * J17, J33, J34 (b74): one attachment of an opened mail, fetched whole into a new random folder under [root] (the
     * folder of files opened on the phone, `DriveOpen`: private storage, deleted when the viewer closes, at lock, at every
     * start and in every wipe). Only a picture, a PDF or text the mail calls small enough is ever fetched. Any failure,
     * and a wipe or a lock while it came, deletes the folder; nothing of it stays.
     */
    fun file(session: MailSession, account: String, attachment: MailAttachment, root: java.io.File): MailResult<java.io.File> {
        Jmap.notFetched(attachment)?.let { return MailResult.Failed(it) }
        val got = blob(session, account, attachment, root)
        // J35: only the bytes of the kind it says are ever shown.
        if (got is MailResult.Got && !Jmap.looksLike(Jmap.view(attachment), head(got.value))) {
            got.value.parentFile?.deleteRecursively()
            return MailResult.Failed(MailTrouble.CANNOT_SHOW)
        }
        return got
    }

    /**
     * J36 (R24): the file of [part] of an opened mail, fetched as an attachment is into its own random folder under
     * [root] and kept there only while the mail shows it (read a page at a time, never whole in memory; the caller
     * deletes the folder on close, and every lock, start and wipe sweeps [root]).
     */
    fun restFile(session: MailSession, account: String, part: TextPart, root: java.io.File): MailResult<java.io.File> {
        if (part.blobId.isEmpty()) return MailResult.Failed(MailTrouble.UNREADABLE)
        if (part.size > Jmap.FILE_BYTES) return MailResult.Failed(MailTrouble.TEXT_TOO_BIG)
        return blob(session, account, Jmap.textFile(part), root)
    }

    /** One file of the mail ([attachment]'s blob) into a new random folder under [root]; any failure deletes the folder. */
    private fun blob(session: MailSession, account: String, attachment: MailAttachment, root: java.io.File): MailResult<java.io.File> {
        if (session.accounts.none { it.id == account }) return MailResult.Failed(MailTrouble.BOX_GONE)
        val address = Jmap.download(session, account, attachment) ?: return MailResult.Failed(MailTrouble.NOT_SET_UP)
        val mine = generation
        val folder = DriveOpen.folder(root)
        val part = java.io.File(folder, Jmap.fileName(attachment.name))
        val got = withPair<Fetched>(Fetched.Refused(401, null), Fetched.Lost("no answer"), { it is Fetched.Refused && it.status == 401 }) { http, access ->
            http.mailFile(address, access, part, attachment.size)
        }
        val result: MailResult<java.io.File> = when (got) {
            Fetched.Whole -> if (!synchronized(MAIL_LOCK) { generation == mine && Session.isOpen }) MailResult.Failed(MailTrouble.SIGNED_OUT) else MailResult.Got(part)
            Fetched.Damaged, Fetched.RangeRefused -> MailResult.Failed(MailTrouble.FILE_DAMAGED)
            is Fetched.Lost -> MailResult.Failed(if (got.reason == "cut short") MailTrouble.FILE_DAMAGED else MailTrouble.NO_CONNECTION)
            is Fetched.Refused -> MailResult.Failed(
                when (got.status) {
                    401 -> MailTrouble.SIGNED_OUT
                    403 -> MailTrouble.BOX_GONE
                    404 -> MailTrouble.GONE
                    429, in 500..599 -> MailTrouble.FAILED
                    else -> MailTrouble.UNREADABLE
                },
            )
            is Fetched.Unsafe -> MailResult.Failed(if (got.clock) MailTrouble.CLOCK else MailTrouble.NOT_SAFE)
        }
        if (result !is MailResult.Got) folder.deleteRecursively()
        return result
    }

    /**
     * Before the sign-out's wipe: what it returns runs after it, off the main thread (the renewal revoked, best effort).
     * From here on an answer still on its way is not kept: the wipe can be seconds later, so the pair is revoked instead.
     */
    fun beforeSignOut(): () -> Unit = synchronized(MAIL_LOCK) {
        generation++
        revokedLater()
    }

    private fun revokedLater(): () -> Unit {
        val pair = Tokens.parse(safe.get(TOKENS))
        val http = http
        return { if (pair?.refresh != null && http != null) http.signInForm(MailSignIn.REVOKE, SignIn.form(MailSignIn.revokeForm(config, pair.refresh!!))) }
    }

    /** Everything of mail on this phone goes, also while locked. [Safe.wipe] empties the file too. */
    @Synchronized
    fun forget() {
        synchronized(MAIL_LOCK) { emptied() }
    }

    /** What this phone knew of the last mail sign-in goes with every wipe (cleanup 2.88 g). */
    private fun reset() {
        ended = false
        note = null
    }

    private fun plain(text: String): Map<String, Any?>? = try {
        settingsMap(JSONObject(text))
    } catch (e: JSONException) {
        null
    }

    companion object {
        const val TOKENS = "mail-tokens"
        const val SESSION = "mail-session"
        const val WINDOW = "mail-window-"

        /** Every write of mail and every wipe of it take this lock (as KeptCopies' LOCK): a wipe never falls inside a write. */
        internal val MAIL_LOCK = Any()

        /** Moves with every wipe; a write started before it is dropped. */
        @Volatile
        internal var generation = 0
            private set

        /** Everything of mail on this phone goes (works while locked); calls on their way write nothing afterwards. */
        fun wipe(context: Context) = synchronized(MAIL_LOCK) {
            generation++
            // No lock on the link here (forget holds it while it waits for this one): its fields are volatile.
            one?.let { it.attempt = null; it.reset() }
            Safe.clear(context, Safe.MAIL)
        }

        // Holds only the application's context and the app's one Account: no screen is kept alive by it.
        @android.annotation.SuppressLint("StaticFieldLeak")
        @Volatile
        private var one: MailLink? = null

        /** The app's one mail connection (its attempt in memory outlives a screen); who is signed in comes from [Account]. */
        fun of(context: Context): MailLink = one ?: synchronized(this) {
            one ?: CONFIG.let { c ->
                val app = context.applicationContext
                val http = if (c.ready) HttpTransport("https://" + java.net.URI(c.session).rawAuthority, signIn = c.signIn) else null
                MailLink(app, c, http, android.os.SystemClock::elapsedRealtime, { Account.of(app).user })
            }.also { one = it }
        }

        /** The private build values: the sign-in host, the webmail's client, the return on the ERP's host, the JMAP address. */
        val CONFIG get() = MailSignInConfig(
            if (BuildConfig.SIGN_IN_HOST.isEmpty()) "" else "https://" + BuildConfig.SIGN_IN_HOST, BuildConfig.MAIL_CLIENT_ID,
            BuildConfig.APP_LINK_HOST, BuildConfig.MAIL_LINK_PATH, BuildConfig.MAIL_SESSION,
        )
    }
}
