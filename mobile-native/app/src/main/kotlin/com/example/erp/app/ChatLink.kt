package com.example.erp.app

import android.content.Context
import android.os.Build
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.erp.core.ChatConnect
import com.example.erp.core.ChatFacts
import com.example.erp.core.ChatGate
import com.example.erp.core.ChatReturned
import com.example.erp.core.ChatSession
import com.example.erp.core.ChatSignInConfig
import com.example.erp.core.ChatSignInFailure
import com.example.erp.core.ChatTrust
import com.example.erp.core.SignIn
import com.example.erp.core.Space
import java.io.File
import java.security.SecureRandom
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * What [ChatLink] drives: the chat library's client ([MatrixChat], matrix-rust-sdk 26.11.17), and a stand-in in the tests. It turns the library's rooms and timelines into core [Space]s and the screen's
 * taps into library calls ([ChatActions]), so [ChatScreen] stays as it is. The test builds' Chat place keeps the
 * made-up `ChatPreview` until the real client exists.
 */
interface ChatClient {
    fun spaces(): List<Space>

    fun actions(sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit): ChatActions

    /**
     * This phone's alert address (the ERP alerts' own, CF-3) registered with the chat server as its pusher, kind
     * [ChatConnect.PUSHER_KIND], format [ChatConnect.PUSH_FORMAT]; null removes it. Never waits for the server. False: not done (tried again at the next start).
     */
    fun pusher(address: String?): Boolean

    /**
     * The sync stopped and the store closed: nothing of it is readable until the next [ChatLink.start]. The library
     * shuts down off the main thread; the job ends when the store is closed (null: closed already). Nothing deletes or
     * opens the store folder before then ([ChatStore]).
     */
    fun close(): Job?

    /** Why chat cannot reach its server, when it is the connection's safety ([ChatConnect.trouble]); null: none. */
    val trouble: String? get() = null

    /** The library says its sync with the chat server runs ([ChatLink.online]); a change of it counts up [changes] too. */
    val syncing: Boolean get() = false

    /** Counts up whenever [spaces] changed, so the screen draws again; null: the screen reads [spaces] when it is drawn. */
    val changes: StateFlow<Long>? get() = null

    /** P370: how many of the person's own messages the library still keeps unsent, in every room; null: not known (yet). */
    val queued: Int? get() = null

    /** The Chat screen came in front (true) or left: a read that failed is tried again only while it is in front. */
    fun front(shown: Boolean) = Unit
}

/**
 * The chat sign-in's library half for one attempt ([MatrixSignIn] in a real build): the address it made with its own
 * PKCE verifier, then the session from the return. [close] ends it; it is used once.
 */
interface ChatSignInRound : AutoCloseable {
    suspend fun address(): String

    suspend fun finish(link: String): ChatSession
}

/**
 * Everything a client is opened with, all from the safe and the app: the store folder and its key, the session, the
 * four roots (with the phone's own store off, [ChatTrust.BUILT_IN_ROOTS_OFF]). [renewed] is the library's session
 * delegate writing a renewed session back (false: the safe took nothing); [ended] the chat server refusing a renewal.
 */
class ChatOpen(
    val dir: File, val passphrase: String, val session: ChatSession, val roots: List<ByteArray>,
    val renewed: (ChatSession) -> Boolean, val ended: () -> Unit,
    /** The client before this one, still shutting: the store is opened only after it closed (S1). */
    val after: Job? = null,
)

/** The chat store on this phone: one folder in `noBackupFilesDir` (never in a backup), its key and session only in [Safe]. */
object ChatStore {
    const val DIR = "chat"
    const val SESSION = "chat-session"
    const val STORE_KEY = "chat-store-key"

    private var client: ChatClient? = null

    /** The last client's shutting down; the store is neither opened again nor deleted before it ended (S1, S2). */
    private var shutting: Job? = null

    /** A wipe's folder deletion waiting for that shutting down to end. */
    private var wiping: Job? = null

    /** The chat sign-in's own client on the store (B1): closed by a wipe before the folder goes. */
    private var signingIn: AutoCloseable? = null

    /** Counts the wipes (F1): a client made from what the safe held before a wipe is never held after it. */
    @Volatile
    internal var wipes = 0
        private set

    @Synchronized
    internal fun signingIn(round: AutoCloseable) {
        signingIn = round
    }

    @Synchronized
    internal fun signingDone(round: AutoCloseable) {
        if (signingIn === round) signingIn = null
    }

    fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)

    /** The last client's shutting down while it still runs, else null. */
    @Synchronized
    internal fun shutting(): Job? {
        // SF4: the lock's closing of a sign-in's client counts too, so a wipe never deletes the folder under it.
        val open = listOfNotNull(shutting, roundClosing, wiping).filter { !it.isCompleted }
        return if (open.size <= 1) open.firstOrNull() else closing.launch { open.joinAll() }
    }

    /** The lock's closing of a sign-in's client ([locked]), while it runs. */
    private var roundClosing: Job? = null

    /** SF3: typed text the library has not queued yet, by its composer ID; memory only, gone with the lock and every wipe. */
    internal val unsent = java.util.concurrent.ConcurrentHashMap<String, ChatUnsent>()

    /** P370: the file of [note], in the store's own folder, so it goes wherever the store goes. */
    private const val UNSENT = "unsent"

    /**
     * P370: how many messages the library keeps unsent ([count]; null: not known), written into the store's folder [dir]
     * for the sign-out question while chat is closed. A number only, in the clear: never a word, a room or a person. False:
     * not written, and an older number goes too, so it can never say too few. Never makes the folder (a wipe took it).
     */
    internal fun note(dir: File, count: Int?): Boolean = try {
        val next = File(dir, "$UNSENT.new")
        java.io.FileOutputStream(next).use { out ->
            out.write((count?.toString() ?: "?").toByteArray())
            out.fd.sync()
        }
        java.nio.file.Files.move(next.toPath(), File(dir, UNSENT).toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING, java.nio.file.StandardCopyOption.ATOMIC_MOVE)
        true
    } catch (e: java.io.IOException) {
        File(dir, UNSENT).delete()
        false
    }

    /**
     * P370 (the owner's C3 of 23 Dec 2026): how many chat messages a sign-out would erase unsent: typed ones the library has
     * not queued, and its own queue, or while chat is closed the number it left ([note]). Null: chat is signed in here and
     * that number is missing (chat not opened since an update) or cannot be read; a sign-in on a new store leaves 0 ([ChatLink.signedIn]). The safe is asked before
     * this store's lock is taken (as [goodbye]). While chat is open the higher of the two numbers: a message just handed
     * over that the library has not named yet is only in the one [note] wrote before. Read in the order a message goes
     * (typed, noted, queued), so one that moves on meanwhile is counted twice at worst, never left out (but when the phone could not write the number).
     */
    fun unsentCount(context: Context): Int? {
        val typed = unsent.size
        val signedIn = Safe(context).sealed(SESSION) != null
        val noted = runCatching { File(dir(context), UNSENT).readText().toInt() }.getOrNull()?.takeIf { it >= 0 }
        return synchronized(this) { if (signedIn) listOfNotNull(noted, client?.queued).maxOrNull()?.plus(typed) else typed }
    }

    @Synchronized
    internal fun client(): ChatClient? = client

    @Synchronized
    internal fun hold(open: ChatClient) {
        client = open
        address?.let(open::pusher)
    }

    /** C21: this phone's alert address, as Google gave it: the phone's own, not the person's, so a wipe leaves it. In memory only. */
    private var address: String? = null

    /** C21: Google gave this phone its address, or a new one (`Account.alertsAt`): registered now when chat runs, else at its next start. */
    @Synchronized
    fun alertsAt(address: String) {
        this.address = address
        client?.pusher(address)
    }

    /** C21: a new round of tries for this phone's pusher (the network is back); without a running chat nothing. */
    @Synchronized
    fun registerAgain() {
        address?.let { client?.pusher(it) }
    }

    /** The Chat screen is in front ([ChatLink.front]): a message that comes then is on the screen already. */
    @Volatile
    internal var inFront = false

    /** C24: what the chat server is told after a wipe; a test its own. */
    internal var tell: (session: ChatSession, address: String?) -> Unit = { session, address -> tellChat(session, address) }

    /**
     * C24: before a wipe of chat: the session is read now, while the safe is open (locked: nothing is told, C25). What it
     * returns goes after the wipe: the pusher removed and the chat sign-in ended, best effort, on a thread of its own, so
     * the wipe never waits for the network and never fails by it.
     * The safe is read before this store's lock is taken, never under it: [Session.lock] holds the key's lock and then
     * takes this one ([locked]), so the opposite order could stop both for good.
     */
    fun goodbye(context: Context): () -> Unit {
        val session = runCatching { ChatSession.parse(Safe(context).get(SESSION)) }.getOrNull() ?: return {}
        val (address, tell) = synchronized(this) { address to tell }
        return { closing.launch { runCatching { tell(session, address) } } }
    }

    /**
     * The app locked (C6): the client closed, and a chat sign-in under way ended (its client too; its return is then
     * not expected). The store and the session stay.
     */
    @Synchronized
    fun locked() {
        close()
        // The sign-in's client is taken out under this lock and closed off the main thread: no native close on the lock path.
        val rounds = listOfNotNull(signingIn, ChatAttempt.drop()).distinct()
        signingIn = null
        unsent.clear()
        if (rounds.isNotEmpty()) roundClosing = closing.launch { for (r in rounds) r.close() }
    }

    /** Where [locked] closes a sign-in's client. */
    private val closing = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    /** The app locked (C6) or chat paused: the client closed; the store and what waits in it stay. */
    @Synchronized
    fun close() {
        client?.close()?.let { shutting = it }
        client = null
    }

    /**
     * C19: sign-out, another person, the key erased or made anew, the server ending the ERP sign-in, the chat server
     * ending the chat sign-in. The client closed, the folder deleted, the session and the store's key out of the safe.
     * Works while locked. A folder that could not be deleted is unreadable all the same: its key is gone.
     * S2: the folder is deleted only once the client closed its store (at once when none was open, else when its
     * shutting down ends, off the main thread); a new store cannot be made before that ([ChatLink.storeKey]).
     * C24: the chat server is told afterwards ([goodbye]); a chat alert still shown goes, and that can fail without
     * stopping anything here.
     */
    fun forget(context: Context): Boolean = forget(context, null) == true

    /** [forget], only while no wipe came since [seen] (null: always); null when one came: the call does not match what is here. */
    internal fun forget(context: Context, seen: Int?): Boolean? {
        val goodbye = goodbye(context) // before this store's lock (see there)
        val done = emptied(context, seen) ?: return null
        goodbye()
        runCatching { AlertCenter.receive(context, mapOf("kind" to "read", "what" to "chat"), tell = false) }
        return done
    }

    /** [forget]'s own part, under this store's lock: it never opens the safe, only takes out of it. */
    @Synchronized
    private fun emptied(context: Context, seen: Int?): Boolean? {
        if (seen != null && wipes != seen) return null
        wipes++
        unsent.clear()
        close()
        signingIn?.close()
        signingIn = null
        ChatAttempt.forget()
        Safe(context).remove(SESSION)
        Safe(context).remove(STORE_KEY)
        return folderGone(context)
    }

    /**
     * B3 (P392): what a chat sign-in that did not finish left behind goes, so the next one starts on a clean store (SF1).
     * Only that: a store with a session, an open client's, or one made after a wipe that came since [seen] belongs to
     * somebody's chat, with messages that wait in it, and stays as it is. No wipe is counted: nobody's chat went.
     */
    @Synchronized
    internal fun roundGone(context: Context, seen: Int) {
        if (wipes != seen || client != null || SESSION in Safe(context).names()) return
        Safe(context).remove(STORE_KEY)
        folderGone(context)
    }

    /** B3: a session the phone does not keep is ended at the chat server, best effort, off this thread; it has no pusher yet. */
    internal fun end(session: ChatSession) {
        val tell = synchronized(this) { tell }
        closing.launch { runCatching { tell(session, null) } }
    }

    /** The store's folder deleted, now or when its client has closed it (S2); under this store's lock. */
    private fun folderGone(context: Context): Boolean {
        val dir = dir(context)
        val open = shutting()
        // P323: false when the store's folder could not be deleted now; a store still closing deletes it when it is shut
        // (counted as done: the folder is gone before the store could be opened again).
        if (open == null) return dir.deleteRecursively()
        wiping = open
        open.invokeOnCompletion {
            synchronized(this) {
                dir.deleteRecursively()
                if (wiping === open) wiping = null
            }
        }
        return true
    }
}

/**
 * C24: the chat server told that this phone's chat ended, with the [session] read before the wipe: the pusher of
 * [address] removed first (it needs the session), then the chat sign-in ended, which takes the phone's pushers with it
 * also when the session's own short life was over already. Best effort: each call has the app's own time limit, the
 * answers are not read, nothing is repeated, nothing is kept.
 */
internal fun tellChat(session: ChatSession, address: String?, app: String = BuildConfig.CHAT_ALERTS_APP, issuer: String = BuildConfig.CHAT_ISSUER, client: String = BuildConfig.CHAT_CLIENT_ID) {
    val server = session.homeserver.trimEnd('/')
    runCatching { if (address != null && app.isNotEmpty()) HttpTransport(server).mail(server + ChatConnect.PUSHERS, ChatConnect.pusherOff(app, address), session.access) }
    // ponytail: a chat sign-in service on a host of its own (as the plan has it); one under a path is not told.
    runCatching { if (issuer.isNotEmpty()) HttpTransport(server, signIn = issuer.trimEnd('/')).signInForm(ChatConnect.REVOKE, SignIn.form(mapOf("token" to (session.refresh ?: session.access), "client_id" to client))) }
}

/**
 * The chat sign-in this phone started (C12-C15), in memory only: a stopped app has none, so a return then is refused.
 * The library makes the address with its own PKCE verifier and keeps the verifier; this holds the address's state and
 * when it began, so only the return of this phone's own attempt reaches the library (`loginWithOauthCallback`).
 */
object ChatAttempt {
    /**
     * One chat sign-in at a time in the whole app, whichever screen's [ChatLink] began it: a tap never crosses the round
     * that runs by itself. Compose state: the button waits while it is true.
     */
    var running by mutableStateOf(false)
        private set

    /** True for the one caller that may begin; it must call [ended]. */
    @Synchronized
    internal fun begun(): Boolean = !running.also { running = true }

    @Synchronized
    internal fun ended() {
        running = false
    }

    /** The owner, C2: the chat client's return, `https://<ERP host>/chat-signed-in`; the chat sign-in service's values are set privately (empty: chat shut). */
    val CONFIG get() = ChatSignInConfig(BuildConfig.CHAT_ISSUER, BuildConfig.CHAT_CLIENT_ID, "https://" + BuildConfig.APP_LINK_HOST + BuildConfig.CHAT_LINK_PATH)

    private var state: String? = null
    private var startedAt = 0L

    /** The library's half of the attempt in progress (it holds the PKCE verifier); in memory only. */
    private var round: ChatSignInRound? = null

    /** C12: the library's address, believed or not; a new attempt makes an older one worthless. Null: not opened. */
    @Synchronized
    fun begin(address: String, now: Long, config: ChatSignInConfig = CONFIG, round: ChatSignInRound? = null): String? {
        state = ChatConnect.checkAddress(config, address)
        startedAt = now
        this.round?.takeIf { it !== round }?.close()
        this.round = round.takeIf { state != null }
        if (state == null) round?.close()
        return address.takeIf { state != null }
    }

    /**
     * C13-C15: a return. Used once: any answer but a wrong link ends the attempt, so a second copy finds none (as the
     * ERP's S3, S4: a wrong link cannot cancel the attempt).
     */
    @Synchronized
    fun returned(link: String, now: Long, config: ChatSignInConfig = CONFIG): ChatReturned =
        ChatConnect.checkReturn(config, state, startedAt, now, link).also {
            if (it != ChatReturned.Refused(ChatSignInFailure.WRONG_LINK)) state = null
            if (it is ChatReturned.Refused && it.why != ChatSignInFailure.WRONG_LINK) round?.close().also { round = null }
        }

    @Synchronized
    internal fun forget() {
        drop()?.close()
    }

    /** The attempt ended; its round handed back unclosed, for the caller to close where it may. */
    @Synchronized
    internal fun drop(): ChatSignInRound? {
        state = null
        return round.also { round = null }
    }
}

/** Who chat is signed in for: the number of the ERP sign-in (it moves with every ending) and the person's chat name. */
data class ChatWho(val signIn: Int, val chatName: String) {
    override fun toString() = "ChatWho($signIn)" // never the name in a log
}

/**
 * The real chat's seam (plan of 6 Dec 2026): decides by [ChatConnect.gate] whether chat runs, opens the client with
 * what the safe holds, closes it when the app locks, and keeps a renewed session in the safe. The phone's pusher is
 * [ChatStore]'s ([ChatStore.alertsAt], [ChatStore.goodbye]). The rules are in `core` ChatConnect.kt (rows C1-C29).
 * @param who the signed-in person now; null: nobody, or no chat name. Never called while a lock of chat's is held.
 * @param connect makes the client; the library's in a real build, from 16 Dec 2026.
 */
class ChatLink(
    context: Context,
    private val config: ChatSignInConfig,
    private val who: () -> ChatWho?,
    private val connect: (ChatOpen) -> ChatClient,
    /** The library's half of a chat sign-in, on the store folder with its key, trusting only the four roots. */
    private val round: (dir: File, key: String, roots: List<ByteArray>) -> ChatSignInRound = { _, _, _ -> error("no chat sign-in in this build") },
    private val abis: List<String> = Build.SUPPORTED_ABIS.toList(),
    private val rootFiles: Map<String, Int> = ROOT_FILES,
    private val random: () -> ByteArray = { ByteArray(32).also { SecureRandom().nextBytes(it) } },
) {
    private val app = context.applicationContext
    private val safe = Safe(app)

    /** C10: the chat server ended the chat sign-in; shown until the next chat sign-in (in memory only). */
    var ended = false
        private set

    /** C11: a renewed session the safe could not keep; chat pauses until the app is opened again. */
    var storageFull = false
        private set

    /** Compose state (SF2): an ending by the server, a pause or a new start redraws the Chat place at once. */
    var gate: ChatGate by mutableStateOf(ChatGate.LOCKED)
        private set

    /** C1, C2: the bundled roots, only when they are exactly the four of [ChatTrust.ROOTS]. */
    fun roots(): List<ByteArray>? {
        val files = rootFiles.mapValues { (_, id) -> app.resources.openRawResource(id).use { it.readBytes() } }
        return if (ChatTrust.holds(files)) ChatTrust.ROOTS.keys.map { files.getValue(it) } else null
    }

    /**
     * Unlock, a start answer, or Chat opened: where chat stands, and the client opened when it may run. [open] is the
     * fingerprint's open app; [offlineDue] the app's B46 (nothing kept is shown then, and nothing is started).
     */
    @Synchronized
    fun start(modules: List<String>, chatName: String?, open: Boolean, offlineDue: Boolean): ChatGate {
        if (!open) storageFull = false // C11: the next opening tries again
        // S-1: read under the lock, so a wipe half done (its count raised, the session not yet out) is never seen.
        val seen = synchronized(ChatStore) { ChatStore.wipes }
        val text = if (open) safe.get(ChatStore.SESSION) else null
        val session = ChatSession.parse(text)
        val key = if (open) safe.get(ChatStore.STORE_KEY) else null
        val roots = roots()
        val whole = session != null && key != null
        // C16, C20: a session that does not read, or one without its store's key, cannot open the store: chat is
        // signed in again from the start. A key alone is a chat sign-in under way (S4, B1): it stays.
        if (text != null && !whole) ChatStore.forget(app)
        gate = ChatConnect.gate(ChatFacts(modules, chatName, abis, open, offlineDue, roots != null, whole, ChatConnect.ready(config), ended, storageFull))
        if (gate != ChatGate.RUN || session == null || key == null || roots == null) {
            ChatStore.close()
            return gate
        }
        // F1: under the store's lock, and only when no wipe came since the safe was read.
        synchronized(ChatStore) {
            if (ChatStore.wipes != seen) return gate
            if (ChatStore.client() == null) {
                val client = connect(ChatOpen(ChatStore.dir(app), key, session, roots, { renewed(it, seen) }, { endedByServer(seen) }, ChatStore.shutting()))
                if (ChatStore.wipes != seen) {
                    client.close() // a wipe came while it was made
                    return gate
                }
                ChatStore.hold(client)
            }
        }
        return gate
    }

    /** C6: the app locked. */
    fun stop() {
        storageFull = false
        ChatStore.close()
        gate = ChatGate.LOCKED
    }

    fun spaces(): List<Space> = if (gate == ChatGate.RUN) ChatStore.client()?.spaces().orEmpty() else emptyList()

    fun changes(): StateFlow<Long>? = if (gate == ChatGate.RUN) ChatStore.client()?.changes else null

    /**
     * P406: whether the screen counts chat as connected: the phone calls its network good ([Recover.online];
     * null: not known), or it has one it does not call good ([any], [Recover.anyNetwork]) and the library's sync runs: some
     * networks are never marked good (core `Recovery` R12) and chat works there. With no network at all the sync is not
     * asked: it says it runs at every start, before any answer.
     */
    fun online(network: Boolean?, any: Boolean): Boolean = network != false || (any && gate == ChatGate.RUN && ChatStore.client()?.syncing == true)

    fun trouble(): String? = if (gate == ChatGate.RUN) ChatStore.client()?.trouble else null

    fun front(shown: Boolean) {
        ChatStore.inFront = shown && gate == ChatGate.RUN
        ChatStore.client()?.front(shown)
    }

    /** The sentence of the last chat sign-in with the wipe count it belongs to. */
    @Volatile private var note: Pair<Int, String>? = null

    /** What the last chat sign-in came to, when it did not sign in; in memory. A wipe takes it: it was another person's. */
    val signInNote: String? get() = note?.takeIf { it.first == ChatStore.wipes }?.second

    /** A chat sign-in is under way (Compose state). */
    val signingIn: Boolean get() = ChatAttempt.running

    private val work = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    /**
     * C12-C15 (P392): one chat sign-in inside the app: the library's address on a clean store, [walk] to its return, the
     * code taken by the library, the session into the safe. [done] once, on any thread; at once, with nothing asked, while
     * another chat sign-in runs. Everything else is off the caller's thread.
     */
    fun signIn(now: () -> Long, walk: Walk, done: () -> Unit) {
        if (!ChatAttempt.begun()) return done()
        val seen = synchronized(ChatStore) { ChatStore.wipes }
        note = null
        work.launch {
            try {
                val me = who()
                // Chat is signed in, or nobody could be: no request, and nothing on this phone is touched.
                if (me != null && ChatSession.parse(safe.get(ChatStore.SESSION)) == null) note = signInRound(now, walk, me, seen)?.let { seen to it }
            } catch (e: Exception) {
                note = seen to ChatSignInFailure.NOT_OPENED.sentence
            } finally {
                ChatAttempt.ended()
                done()
            }
        }
    }

    /** [signIn]'s round for [me], begun when the wipes were at [seen]: null when chat is signed in, else what to say. */
    private suspend fun signInRound(now: () -> Long, walk: Walk, me: ChatWho, seen: Int): String? {
        fun mine() = who() == me && ChatStore.wipes == seen
        val roots = roots() ?: return ChatSignInFailure.NOT_OPENED.sentence
        val key = cleanStoreKey(seen) ?: return ChatSignInFailure.NOT_OPENED.sentence
        // Looked at before the library makes the folder: false when an earlier store could not be deleted whole.
        val newStore = !ChatStore.dir(app).exists()
        val back = CompletableDeferred<String?>()
        val library = round(ChatStore.dir(app), key, roots)
        // Closed by the lock or a wipe too ([ChatAttempt.drop]): the walk is then not waited for.
        val attempt = object : ChatSignInRound by library {
            override fun close() {
                library.close()
                back.complete(null)
            }
        }
        var signed = false
        try {
            val address = try {
                attempt.address()
            } catch (e: Exception) {
                return ChatConnect.trouble(e.message) ?: ChatSignInFailure.NOT_OPENED.sentence
            }
            if (ChatAttempt.begin(address, now(), config, attempt) == null) return ChatSignInFailure.BAD_ADDRESS.sentence
            if (!Session.isOpen || !mine()) return ChatSignInFailure.NOT_OPENED.sentence
            val link = try {
                walk(address) { back.complete(it) }
                withTimeoutOrNull(ChatConnect.RETURN_WITHIN_MS) { back.await() }
            } catch (e: Exception) {
                null
            } ?: return ChatSignInFailure.NOT_OPENED.sentence
            // SF1, B3: locked, or somebody else's sign-in by now: the return is not used at all.
            if (!Session.isOpen || !mine()) return ChatSignInFailure.NOT_OPENED.sentence
            val used = when (val answer = ChatAttempt.returned(link, now(), config)) {
                is ChatReturned.Refused -> return answer.why.sentence
                is ChatReturned.Use -> answer.link
            }
            val session = try {
                attempt.finish(used)
            } catch (e: Exception) {
                return ChatConnect.trouble(e.message) ?: ChatSignInFailure.NOT_OPENED.sentence
            }
            val own = ChatConnect.isChatUser(me.chatName, session.user)
            signed = own && mine() && signedIn(session, seen, newStore)
            if (signed) return null
            ChatStore.end(session)
            return if (own) NOT_KEPT else ChatSignInFailure.NOT_OPENED.sentence
        } finally {
            ChatAttempt.forget()
            attempt.close()
            // SF1: a sign-in not kept leaves nothing behind; the next try starts on a clean store.
            if (!signed) ChatStore.roundGone(app, seen)
        }
    }

    /**
     * C4 (P392): the store's key for a chat sign-in, on an empty folder: without a session that reads, what a stopped
     * sign-in left there is another device's and only makes the next one fail. Null: not now ([storeKey]), a wipe came
     * since [seen], or chat is signed in: then nothing is deleted. The locks in [Session.lock]'s order, the key's first.
     */
    @Synchronized
    private fun cleanStoreKey(seen: Int): String? = Session.withKey {
        synchronized(ChatStore) {
            if (ChatStore.wipes != seen || ChatStore.client() != null || ChatStore.shutting() != null || ChatSession.parse(safe.get(ChatStore.SESSION)) != null) null
            else {
                safe.remove(ChatStore.SESSION) // one that does not read (C16)
                ChatStore.dir(app).deleteRecursively()
                storeKey()
            }
        }
    }

    fun actions(sign: (String, (Boolean, String?) -> Unit) -> Unit): ChatActions? = if (gate == ChatGate.RUN) ChatStore.client()?.actions(sign) else null

    /**
     * C20, S4: the store's key, before the chat sign-in's client opens the store ([MatrixSignIn] is given it): made
     * once, kept only in the safe. A folder without its key is deleted first. Null when none can be given: the app
     * locked, storage full, or a client still open or shutting down (the folder is never deleted under it).
     */
    @Synchronized
    fun storeKey(): String? {
        if (!Session.isOpen) return null
        safe.get(ChatStore.STORE_KEY)?.let { return it }
        if (ChatStore.client() != null || ChatStore.shutting() != null) return null
        ChatStore.dir(app).deleteRecursively()
        return SignIn.secret(random()).takeIf { safe.put(ChatStore.STORE_KEY, it) }
    }

    /**
     * C20: after a chat sign-in, the session into the safe. S4: the store's key was made before the sign-in opened
     * the store ([storeKey]); without it nothing is kept. False when nothing was kept (the app locked, storage full,
     * no key), or a wipe came since [seen] (B3: the store is the next person's): chat is not signed in then.
     * [newStore]: this sign-in made the store, so nothing can wait in it: 0 is noted ([ChatStore.note]), before any client
     * can open it. Else the number there, or that there is none, stays as it is.
     */
    @Synchronized
    fun signedIn(session: ChatSession, seen: Int = ChatStore.wipes, newStore: Boolean = false): Boolean {
        if (!Session.isOpen || safe.get(ChatStore.STORE_KEY) == null) return false
        // One lock with every wipe, taken after the key's, as [Session.lock] does.
        val kept = Session.withKey {
            synchronized(ChatStore) {
                (ChatStore.wipes == seen && safe.put(ChatStore.SESSION, session.sealed())).also { if (it && newStore) ChatStore.note(ChatStore.dir(app), 0) }
            }
        }
        if (kept != true) return false
        ended = false
        storageFull = false
        return true
    }

    /**
     * C11: the library renewed the token; written to the safe or chat pauses. Never written anywhere else. Matched
     * by [seen], the count of wipes when that client was opened: with another count nothing is written or paused.
     */
    @Synchronized
    fun renewed(session: ChatSession, seen: Int): Boolean {
        // The locks of [signedIn], in its order: the look at the count and the write are one step.
        val kept = Session.withKey { synchronized(ChatStore) { ChatStore.wipes == seen && safe.put(ChatStore.SESSION, session.sealed()) } }
        if (kept == true) return true
        synchronized(ChatStore) {
            if (ChatStore.wipes != seen) return false
            storageFull = true
            gate = ChatGate.PAUSED
            ChatStore.close()
        }
        return false
    }

    /** C10: the chat server refused the renewal: chat only is wiped; the rest of the app is untouched. [seen]: as [renewed]. */
    @Synchronized
    fun endedByServer(seen: Int) {
        if (ChatStore.forget(app, seen) == null) return
        ended = true
        gate = ChatGate.ENDED
    }

    companion object {
        /** Signed in at the chat sign-in service, but the phone could not keep it (locked meanwhile, or storage full). */
        const val NOT_KEPT = "Chat sign-in could not be kept on this phone. Sign in to chat again."

        /** C1: the four roots in `res/raw`, by the names of [ChatTrust.ROOTS]. */
        val ROOT_FILES = mapOf(
            "chat_root_isrg_yr" to R.raw.chat_root_isrg_yr, "chat_root_isrg_x1" to R.raw.chat_root_isrg_x1,
            "chat_root_isrg_x2" to R.raw.chat_root_isrg_x2, "chat_root_isrg_ye" to R.raw.chat_root_isrg_ye,
        )
    }
}
