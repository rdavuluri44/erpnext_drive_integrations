package com.example.erp.app

import com.example.erp.core.ChatConnect
import com.example.erp.core.ChatSession
import com.example.erp.core.ChatSignInConfig
import com.example.erp.core.ChatThread
import com.example.erp.core.Message
import com.example.erp.core.Room
import com.example.erp.core.RoomKind
import com.example.erp.core.SendResult
import com.example.erp.core.Space
import com.example.erp.core.TaskResult
import java.io.File
import java.lang.ref.Reference
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import kotlin.coroutines.cancellation.CancellationException
import kotlin.random.Random
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.matrix.rustcomponents.sdk.Client
import org.matrix.rustcomponents.sdk.ClientBuilder
import org.matrix.rustcomponents.sdk.ClientDelegate
import org.matrix.rustcomponents.sdk.ClientException
import org.matrix.rustcomponents.sdk.ClientSessionDelegate
import org.matrix.rustcomponents.sdk.DateDividerMode
import org.matrix.rustcomponents.sdk.EmbeddedEventDetails
import org.matrix.rustcomponents.sdk.EventOrTransactionId
import org.matrix.rustcomponents.sdk.EventSendState
import org.matrix.rustcomponents.sdk.EventTimelineItem
import org.matrix.rustcomponents.sdk.HttpPusherData
import org.matrix.rustcomponents.sdk.Membership
import org.matrix.rustcomponents.sdk.MessageType
import org.matrix.rustcomponents.sdk.MsgLikeKind
import org.matrix.rustcomponents.sdk.OAuthConfiguration
import org.matrix.rustcomponents.sdk.ProfileDetails
import org.matrix.rustcomponents.sdk.PushFormat
import org.matrix.rustcomponents.sdk.PusherIdentifiers
import org.matrix.rustcomponents.sdk.PusherKind
import org.matrix.rustcomponents.sdk.RoomMessageEventContentWithoutRelation
import org.matrix.rustcomponents.sdk.RoomSendQueueUpdate
import org.matrix.rustcomponents.sdk.RoomType
import org.matrix.rustcomponents.sdk.SendQueueRoomUpdateListener
import org.matrix.rustcomponents.sdk.SendTarget
import org.matrix.rustcomponents.sdk.Session
import org.matrix.rustcomponents.sdk.SlidingSyncVersion
import org.matrix.rustcomponents.sdk.SlidingSyncVersionBuilder
import org.matrix.rustcomponents.sdk.SpaceListUpdate
import org.matrix.rustcomponents.sdk.SpaceRoomList
import org.matrix.rustcomponents.sdk.SpaceRoomListEntriesListener
import org.matrix.rustcomponents.sdk.SpaceService
import org.matrix.rustcomponents.sdk.SpaceServiceJoinedSpacesListener
import org.matrix.rustcomponents.sdk.SqliteStoreBuilder
import org.matrix.rustcomponents.sdk.SyncService
import org.matrix.rustcomponents.sdk.TaskHandle
import org.matrix.rustcomponents.sdk.TextMessageContent
import org.matrix.rustcomponents.sdk.Timeline
import org.matrix.rustcomponents.sdk.TimelineConfiguration
import org.matrix.rustcomponents.sdk.TimelineDiff
import org.matrix.rustcomponents.sdk.TimelineFilter
import org.matrix.rustcomponents.sdk.TimelineFocus
import org.matrix.rustcomponents.sdk.TimelineItem
import org.matrix.rustcomponents.sdk.TimelineItemContent
import org.matrix.rustcomponents.sdk.TimelineListener
import org.matrix.rustcomponents.sdk.messageEventContentNew
import uniffi.matrix_sdk_common.BackgroundTaskFailureReason
import uniffi.matrix_sdk_ui.TimelineReadReceiptTracking
import org.matrix.rustcomponents.sdk.Room as LibraryRoom

/*
 * The one place in the app that touches the chat library (matrix-rust-sdk's Kotlin bindings, sdk-android 26.11.17): a
 * repository test refuses an import of it anywhere else. Chat phase 1: sign-in, then reading only (spaces, rooms,
 * conversations, messages), from the library's own sealed store when there is no signal.
 *
 * uniffi GHSA-mrxp-mvfr-53r7 (open in every release up to uniffi 0.32.2; cleanup row 2.85): an object handed into a
 * library call can be collected while the call still runs. The advisory's workaround is kept here throughout: every
 * object a call receives (its receiver included) is in a local or a field and fenced after the call ([held]);
 * callbacks return only values a field holds; listeners live in fields as long as their handles.
 *
 * Every native object the app is handed is closed by the app when it is done with it (S3): builders after the build,
 * a room, its power levels, a timeline and its listener's handle, a space list and the space service, each timeline
 * item and the event read from it. A failure half way closes what was made so far.
 */

/** Runs [call] and keeps [objects] reachable until it returned (the uniffi workaround). */
internal inline fun <T> held(vararg objects: Any?, call: () -> T): T = try {
    call()
} finally {
    for (o in objects) Reference.reachabilityFence(o)
}

/** Typed text the library has not queued yet (SF3): memory only, in [ChatStore.unsent]. */
class ChatUnsent(val roomId: String, val threadId: String?, val text: String, val at: LocalDateTime) {
    @Volatile var failed = false
}

private fun session(s: ChatSession) = Session(s.access, s.refresh, s.user, s.device, s.homeserver, s.oauth, SlidingSyncVersion.NATIVE)

private fun session(s: Session) = ChatSession(s.userId, s.deviceId, s.accessToken, s.refreshToken, s.homeserverUrl, s.oauthData)

/**
 * A client on the store in [dir], opened with [passphrase] (the safe's 32 random bytes), trusting only [roots] (CH3; the
 * phone's own store off, so no authority added to a phone can read chat). No backups, no cross-signing, no crash reporting.
 */
private suspend fun build(dir: File, passphrase: String, homeserver: String, roots: List<ByteArray>, delegate: ClientSessionDelegate?): Client {
    val keep = mutableListOf<Any>(roots)
    fun <T : Any> k(x: T): T = x.also { keep += it }
    try {
        val base = k(SqliteStoreBuilder(File(dir, "data").also { it.mkdirs() }.path, File(dir, "cache").also { it.mkdirs() }.path))
        val store = k(base.passphrase(passphrase))
        var b = k(ClientBuilder())
        b = k(b.homeserverUrl(homeserver))
        b = k(b.sqliteStore(store))
        b = k(b.addRootCertificates(roots))
        check(com.example.erp.core.ChatTrust.BUILT_IN_ROOTS_OFF)
        b = k(b.disableBuiltInRootCertificates())
        b = k(b.slidingSyncVersionBuilder(SlidingSyncVersionBuilder.NATIVE))
        b = k(b.threadsEnabled(true, false))
        b = k(b.autoEnableBackups(false))
        b = k(b.autoEnableCrossSigning(false))
        if (delegate != null) b = k(b.setSessionDelegate(k(delegate)))
        return b.build()
    } finally {
        for (o in keep) Reference.reachabilityFence(o)
        // S3: each builder step handed back a new native object; the client built holds what it needs.
        for (o in keep) if (o is ClientBuilder) o.close() else if (o is SqliteStoreBuilder) o.close()
    }
}

/** A library call that may fail without ending chat: a failure is null (and [failed] hears it); a cancel goes on. */
internal inline fun <T> tried(failed: (Exception) -> Unit, call: () -> T): T? = try {
    call()
} catch (e: CancellationException) {
    throw e
} catch (e: Exception) {
    failed(e)
    null
}

/**
 * The chat sign-in's library half (C12-C15): the address from the library's own PKCE round, and the session from the
 * return. The same client must make the address and take the return (it keeps the verifier), so one lives here per
 * attempt; [close] ends it. The store under [dir] is the one the session will use, opened with its key already.
 */
class MatrixSignIn(
    private val dir: File, private val passphrase: String, private val homeserver: String, private val roots: List<ByteArray>,
    private val config: ChatSignInConfig, private val clientUri: String,
) : ChatSignInRound {
    private var client: Client? = null

    /** The sign-in address for the phone's browser; [ChatAttempt.begin] judges it before anything opens it. */
    override suspend fun address(): String {
        close()
        // L-1: a wipe while the client is built is seen after it (as F1): the client made is closed, never kept.
        val seen = synchronized(ChatStore) { ChatStore.wipes }
        val c = build(dir, passphrase, homeserver, roots, null)
        synchronized(ChatStore) {
            if (ChatStore.wipes != seen) {
                c.close()
                throw IllegalStateException("chat was wiped while its sign-in began")
            }
            client = c
            ChatStore.signingIn(this) // B1: a wipe closes this client before it deletes the folder
        }
        val oauth = OAuthConfiguration(
            clientName = "ERP", redirectUri = config.returnLink, clientUri = clientUri, logoUri = null, tosUri = null, policyUri = null,
            staticRegistrations = mapOf(config.issuer to config.clientId),
        )
        val data = held(c, oauth) { c.urlForOauth(oauth, null, null, null, null) }
        try {
            return held(data) { data.loginUrl() }
        } finally {
            data.close()
        }
    }

    /** [link] is a return [ChatAttempt.returned] let through; the session it gives goes only into the safe. */
    override suspend fun finish(link: String): ChatSession {
        val c = checkNotNull(client) { "no chat sign-in in progress" }
        try {
            held(c) { c.loginWithOauthCallback(link) }
            return session(held(c) { c.session() })
        } finally {
            close() // used once, whatever the answer (the return was used once too)
            ChatStore.signingDone(this) // L-3: a later wipe has nothing of this round to close
        }
    }

    @Synchronized
    override fun close() {
        client?.close()
        client = null
    }
}

/**
 * The real [ChatClient]. Opens the store with the safe's key, restores the session (renewals go back to the safe
 * through [ChatOpen.renewed]; a refused renewal is [ChatOpen.ended]) and keeps the sync running while the app is open.
 * [spaces] is a snapshot made off the main thread: the spaces the person is in and their rooms (the server's
 * hierarchy), each room's conversations from its live timeline (threads hidden, so each top-level message is a
 * conversation, with its latest reply), and an opened conversation in full. P2 of the peak design: no timer asks the
 * server. The snapshot is made again when the library says something changed (its spaces, a space's rooms, a
 * timeline), and [changes] tells the screen. Only a read that failed is tried again on a timer, and only while the
 * Chat screen is in front ([front]), after [retryMs] (30 to 60 s, a random spread so phones do not ask together).
 * Text is sent through the library's send queue where the room lets the person write ([send]); no task is made from a
 * message yet. This phone's alert address is told to the chat server by a job of its own ([pusher]).
 *
 * Its life (S1): one job makes everything (the client, the sync, the timelines) and, when chat closes, takes it all
 * down again in its own `finally`, so nothing made can outlive [close], however late it was made. A conversation
 * opened meanwhile is made under [guard], which the take-down holds too. M1: a read that fails (one space, one room,
 * the whole hierarchy) is skipped this round and the last structure kept; only the client itself failing to open
 * ends the job.
 * @param make the client, opened on the store with its key (the library's own in a real build; a stand-in in tests).
 * @param alertsUrl the alert gateway the chat server sends to, and [alertsApp] this app's ID there: private build
 *   values. Either empty: no pusher, nothing fails (C27).
 */
class MatrixChat internal constructor(
    private val open: ChatOpen,
    private val make: suspend (ChatOpen, ClientSessionDelegate) -> Client,
    private val retryMs: () -> Long,
    private val content: (String) -> RoomMessageEventContentWithoutRelation = ::plainText,
    private val alertsUrl: String = BuildConfig.CHAT_ALERTS_URL,
    private val alertsApp: String = BuildConfig.CHAT_ALERTS_APP,
) : ChatClient {
    constructor(open: ChatOpen) : this(open, { o, d -> build(o.dir, o.passphrase, o.session.homeserver, o.roots, d) }, { RETRY_MS + Random.nextLong(RETRY_MS) })

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    @Volatile private var closed = false

    @Volatile private var snapshot: List<Space> = emptyList()

    /** Something the library told changed: the main job makes the snapshot again (one wake-up for many changes). */
    private val changed = Channel<Unit>(Channel.CONFLATED)

    private fun poke() {
        changed.trySend(Unit)
    }

    /**
     * C21: the address to register, the newest only (null: none, and one registered here is removed), with the number of
     * the round: the same address given again starts a new round of tries.
     */
    private val asked = MutableStateFlow<Pair<String?, Int>>(null to 0)

    /** [pushers]' own job: a call without an answer must hold up neither the reads nor a send ([guard]). */
    private var pushing: Job? = null

    private val version = MutableStateFlow(0L)

    override val changes: StateFlow<Long> get() = version

    @Volatile private var inFront = false

    override fun front(shown: Boolean) {
        inFront = shown
        poke()
    }

    /** The library's word that the spaces, or a space's rooms, changed; returns nothing to it (uniffi workaround). */
    private val spacesChanged = object : SpaceServiceJoinedSpacesListener {
        override fun onUpdate(roomUpdates: List<SpaceListUpdate>) = poke()
    }

    private val roomsChanged = object : SpaceRoomListEntriesListener {
        override fun onUpdate(rooms: List<SpaceListUpdate>) = poke()
    }

    @Volatile private var troubleNow: String? = null

    override val trouble: String? get() = troubleNow

    /** The session the library asks for again (the delegate returns only what this field holds). */
    @Volatile private var current: Session = session(open.session)

    private val sessions = object : ClientSessionDelegate {
        override fun retrieveSessionFromKeychain(userId: String): Session = current

        override fun saveSessionInKeychain(session: Session) {
            current = session
            open.renewed(session(session))
        }
    }

    /** P370: the transactions of the library's send queue that the chat server does not have yet, from every room. */
    private val waiting = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    /** The library handed over its whole queue ([waiting]); before that nothing is known. */
    @Volatile private var counted = false

    /** The library's word on its send queue: first what waits in the store, then each change; returns nothing to it (uniffi workaround). */
    private val queueChanges = object : SendQueueRoomUpdateListener {
        override fun onUpdate(roomId: String, update: RoomSendQueueUpdate) {
            when (update) {
                is RoomSendQueueUpdate.NewLocalEvent -> {
                    waiting += update.transactionId // first here, then no longer on its way: never counted too few
                    entered()
                }
                is RoomSendQueueUpdate.SentEvent -> waiting -= update.transactionId
                is RoomSendQueueUpdate.CancelledLocalEvent -> waiting -= update.transactionId
                else -> return // given up, tried again, changed: still not sent
            }
            scope.launch { note() } // never on the library's own thread
        }
    }

    /** P370: messages handed to the library ([queue]) that it has not named in [waiting] yet. */
    private val entering = java.util.concurrent.atomic.AtomicInteger()

    private fun entered() = entering.updateAndGet { maxOf(0, it - 1) }

    /** What [note] wrote last; [noteDone]: the take-down wrote the last one, nothing follows it into a folder of someone else. */
    private var noted: String? = null
    private var noteDone = false

    /**
     * P370: the number of unsent messages kept on the phone ([ChatStore.note]), written before a message enters the
     * library's queue and again when one leaves. An app stopped in between, or chat closed while a message is handed over,
     * leaves it too high, never too low; chat's next opening counts anew. Nothing known and nothing sent: an earlier run's number stands. Writes a small file: never on
     * the main thread.
     */
    private fun note(last: Boolean = false): Unit = synchronized(entering) {
        if (noteDone) return
        noteDone = last
        val coming = entering.get() // before [queued]: a message named meanwhile is then counted twice, never left out
        val now = queued?.plus(coming)
        if ((now == null && coming == 0) || now.toString() == noted) return
        noted = now.toString().takeIf { ChatStore.note(open.dir, now) }
    }

    private var queueHandle: TaskHandle? = null

    /** The queue and what the timelines still show as not sent: the same transaction counts once. */
    override val queued: Int? get() = if (!counted) null else (
        waiting + (rooms.values + threads.values).flatMap { w -> synchronized(w.items) { w.items.mapNotNull { it?.message?.takeIf { m -> m.mine && !m.sent }?.clientId } } }
        ).size

    private val errors = object : ClientDelegate {
        override fun didReceiveAuthError(isSoftLogout: Boolean) = open.ended()

        override fun onBackgroundTaskErrorReport(taskName: String, error: BackgroundTaskFailureReason) = Unit
    }

    /** Held by the take-down and by whatever makes a native object outside the main job. */
    private val guard = Mutex()

    /** Set once by the take-down, under [guard]: nothing is made after it. */
    private var down = false

    private var client: Client? = null
    private var sync: SyncService? = null
    private var delegateHandle: TaskHandle? = null
    private var service: SpaceService? = null
    private var spacesHandle: TaskHandle? = null

    /** Per space: its room list, kept open with its listener's handle while the space is shown. */
    private class Listed(val list: SpaceRoomList, val handle: TaskHandle?) {
        fun close() {
            handle?.let {
                it.cancel()
                it.close()
            }
            list.close()
        }
    }

    private val lists = java.util.concurrent.ConcurrentHashMap<String, Listed>()

    /** A timeline with its listener and what it showed, as plain data (a message, or null for anything else). */
    private class Watched(val room: LibraryRoom, val ownsRoom: Boolean, val timeline: Timeline, val listener: TimelineListener, val items: MutableList<Shown?>) {
        var handle: TaskHandle? = null

        fun close() {
            handle?.let {
                it.cancel()
                it.close()
            }
            timeline.close()
            if (ownsRoom) room.close()
        }
    }

    private class Shown(val message: Message, val latest: Message?)

    /** Per room ID: its space structure entry; per room ID and per opened conversation: their timelines. */
    @Volatile private var structure: List<Pair<Space, List<Pair<String, String>>>> = emptyList()
    private val rooms = java.util.concurrent.ConcurrentHashMap<String, Watched>()
    private val threads = java.util.concurrent.ConcurrentHashMap<String, Watched>()
    private val kinds = java.util.concurrent.ConcurrentHashMap<String, RoomKind>()

    /** Per room ID: the person may write in it (the room's power levels, the server's own rule). */
    private val posts = java.util.concurrent.ConcurrentHashMap<String, Boolean>()

    /** A failed read: only the connection's safety is said (C22); anything else is tried again. */
    private fun failed(e: Exception) {
        ChatConnect.trouble(e.message)?.let { troubleNow = it }
    }

    // B2: ATOMIC, so a close before the job starts still runs its `finally` (waits for the client before it).
    private val main: Job = scope.launch(start = CoroutineStart.ATOMIC) {
        try {
            open.after?.join() // S1: the client before this one has closed the store
            live()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (!closed) troubleNow = ChatConnect.trouble(e.message)
        } finally {
            // B2: the client before this one too; this job ends only once the store is closed by both.
            withContext(NonCancellable) {
                open.after?.join()
                takeDown()
            }
        }
    }

    private suspend fun live() {
        val c = make(open, sessions)
        client = c
        currentCoroutineContext().ensureActive() // S1: a native open ends even after a close; the take-down closes it
        delegateHandle = held(c, errors) { c.setDelegate(errors) }
        val restore = current
        held(c, restore) { c.restoreSession(restore) }
        // Before the sync: what an earlier run left in the queue is counted before it can go. Not told: chat goes on, uncounted.
        tried({}) {
            queueHandle = held(c, queueChanges) { c.subscribeToSendQueueUpdates(queueChanges) }
            counted = true
            note() // puts right what an app stopped in between left
        }
        pushing = scope.launch { pushers(c) }
        val builder = held(c) { c.syncService() }
        val s = try {
            val offline = held(builder) { builder.withOfflineMode() }
            try {
                held(builder, offline) { offline.finish() }
            } finally {
                if (offline !== builder) offline.close()
            }
        } finally {
            builder.close()
        }
        sync = s
        currentCoroutineContext().ensureActive() // S1: chat closed while it opened: no sync starts
        held(s) { s.start() }
        while (true) {
            val ok = readStructure(c)
            val next = assemble()
            if (next != snapshot) {
                snapshot = next
                version.value++
            }
            note()
            // M1: what failed is tried again only while the Chat screen is in front; otherwise at the next change.
            if (ok || !inFront) changed.receive() else withTimeoutOrNull(retryMs()) { changed.receive() }
        }
    }

    /** M1: the spaces and their rooms; true when every read worked. A failure keeps what was shown (a space keeps its rooms). */
    private suspend fun readStructure(c: Client): Boolean {
        var ok = true
        val skip = { e: Exception ->
            failed(e)
            ok = false
        }
        val service = this.service ?: tried(skip) { spaceService(c) } ?: return false
        val spaces = tried(skip) { held(service) { service.topLevelJoinedSpaces() } } ?: return false
        for (gone in lists.keys - spaces.map { it.roomId }.toSet()) lists.remove(gone)?.close()
        val last = structure.associateBy { it.first.id }
        structure = spaces.mapNotNull { space ->
            tried(skip) { readSpace(service, space.roomId, space.displayName) } ?: last[space.roomId]
        }
        for ((_, children) in structure) for ((id, _) in children) tried(skip) { watch(c, id) }
        // L-b: a room no longer shown (left, or its space gone) is closed now, with its opened conversations.
        val shown = structure.flatMap { (_, children) -> children.map { it.first } }.toSet()
        guard.withLock {
            for (gone in rooms.keys - shown) rooms.remove(gone)?.let { w ->
                for ((id, t) in threads.entries.filter { it.value.room === w.room }) {
                    threads.remove(id)
                    t.close()
                }
                w.close()
            }
        }
        if (ok) troubleNow = null // F3: a round where every read worked
        return ok
    }

    /** The space service, once, with the library telling when the person's spaces change. */
    private suspend fun spaceService(c: Client): SpaceService {
        val made = held(c) { c.spaceService() }
        try {
            spacesHandle = held(made, spacesChanged) { made.subscribeToTopLevelJoinedSpaces(spacesChanged) }
        } catch (e: Throwable) {
            made.close()
            throw e
        }
        service = made
        return made
    }

    /** A space's joined rooms. Its list is opened once, with a listener and its first page; then read as it stands. */
    private suspend fun readSpace(service: SpaceService, id: String, name: String): Pair<Space, List<Pair<String, String>>> {
        val listed = lists[id] ?: run {
            val list = held(service) { service.spaceRoomList(id) }
            var handle: TaskHandle? = null
            try {
                handle = held(list, roomsChanged) { list.subscribeToRoomUpdate(roomsChanged) }
                // ponytail: one page of a space's rooms (a site has a handful); page on when a space has more.
                held(list) { list.paginate() }
            } catch (e: Throwable) {
                Listed(list, handle).close()
                throw e
            }
            Listed(list, handle).also { lists[id] = it }
        }
        val children = held(listed.list) { listed.list.rooms() }.filter { it.state == Membership.JOINED && it.roomType == RoomType.Room }
        return Space(id, name, emptyList()) to children.map { it.roomId to it.displayName }
    }

    /** The room's live timeline, once: threads hidden, so its top-level messages are its conversations. */
    private suspend fun watch(c: Client, roomId: String) {
        if (rooms.containsKey(roomId)) return
        val room = held(c) { c.getRoom(roomId) } ?: return
        try {
            val levels = held(room) { room.getPowerLevels() }
            val values = try {
                val mine = held(levels) { levels.userPowerLevels() }[current.userId]
                // ponytail: the room's default level for messages; a level set for text messages alone is not read yet.
                held(levels) { levels.values() }.also { v -> posts[roomId] = (mine ?: v.usersDefault) >= v.eventsDefault }
            } finally {
                levels.close()
            }
            // ponytail: an announcements room is one whose default level may not post (the server's read-only rooms);
            // a field of the server's own when it sends one.
            kinds[roomId] = if (values.eventsDefault > values.usersDefault) RoomKind.ANNOUNCEMENTS else RoomKind.DEPARTMENT
            rooms[roomId] = timeline(room, ownsRoom = true, TimelineFocus.Live(hideThreadedEvents = true))
        } catch (e: Throwable) {
            room.close()
            throw e
        }
    }

    /** A timeline on [room] with its listener and first page; on a failure everything it made is closed (not the room). */
    private suspend fun timeline(room: LibraryRoom, ownsRoom: Boolean, focus: TimelineFocus): Watched {
        val config = TimelineConfiguration(
            focus = focus, filter = TimelineFilter.All, internalIdPrefix = null, dateDividerMode = DateDividerMode.DAILY,
            trackReadReceipts = TimelineReadReceiptTracking.DISABLED, reportUtds = false,
        )
        val timeline = held(room, config) { room.timelineWithConfiguration(config) }
        val items = mutableListOf<Shown?>()
        val listener = object : TimelineListener {
            override fun onUpdate(diff: List<TimelineDiff>) {
                synchronized(items) { for (d in diff) apply(items, d, current.userId) }
                poke()
            }
        }
        val watched = Watched(room, ownsRoom, timeline, listener, items)
        try {
            watched.handle = held(timeline, listener) { timeline.addListener(listener) }
            held(timeline) { timeline.paginateBackwards(PAGE) }
        } catch (e: Throwable) {
            // The room is the caller's to close.
            Watched(room, false, timeline, listener, items).also { it.handle = watched.handle }.close()
            throw e
        }
        return watched
    }

    private fun assemble(): List<Space> = structure.map { (space, children) ->
        space.copy(rooms = children.map { (id, name) ->
            val shown = rooms[id]?.let { w -> synchronized(w.items) { w.items.filterNotNull() } }.orEmpty()
            val conversations = shown.map { root ->
                val full = threads[root.message.id]?.let { w -> synchronized(w.items) { w.items.filterNotNull().map { it.message } } }
                val replies = full?.filter { it.id != root.message.id } ?: listOfNotNull(root.latest)
                ChatThread(root.message.id, listOf(root.message) + replies)
            }
            // SF3: what the person typed and the library has not queued yet, as their own waiting (or not sent) messages.
            val unsent = ChatStore.unsent.entries.filter { it.value.roomId == id }.sortedBy { it.value.at }
            fun message(e: Map.Entry<String, ChatUnsent>) = Message(e.key, YOU, true, e.value.text, e.value.at, !e.value.failed, NOT_GONE_THROUGH.takeIf { e.value.failed }, e.key)
            val withReplies = conversations.map { t -> t.copy(messages = t.messages + unsent.filter { it.value.threadId == t.id }.map(::message)) }
            val started = unsent.filter { it.value.threadId == null }.map { ChatThread(it.key, listOf(message(it))) }
            Room(id, name, kinds[id] ?: RoomKind.DEPARTMENT, member = true, mayPost = posts[id] == true, threads = withReplies + started)
        })
    }

    override fun spaces(): List<Space> = if (closed) emptyList() else snapshot

    override fun actions(sign: (what: String, done: (signed: Boolean, trouble: String?) -> Unit) -> Unit): ChatActions = ChatActions(
        opened = { threadId -> scope.launch { openThread(threadId) } },
        send = ::send,
        delete = ::delete,
        sign = sign,
        makeTask = { TaskResult.Lost(TASK_LATER) },
    )

    /** Composer IDs this client queued, and transactions taken out with Delete: never sent fresh again (SF2). */
    private val used = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()
    private val deleted = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    /** The timeline that shows the message with [clientId], in any room or conversation, and that message. */
    private fun holding(clientId: String): Pair<Watched, Message>? = (rooms.values + threads.values).firstNotNullOfOrNull { w ->
        synchronized(w.items) { w.items.firstOrNull { it?.message?.clientId == clientId } }?.let { w to it.message }
    }

    /**
     * Phase 2 of the chat plan: text through the library's send queue (kept in the sealed store, sent by itself when
     * the signal is back). A new conversation is a message on the room's timeline; a reply goes on the conversation's
     * own timeline, which the library makes a thread reply. The library's transaction ID is the message's `clientId`.
     * A [clientId] the library or this client already knows is never sent fresh (SF2): a message the library gave up on
     * is retried as that same transaction (SF1: in whichever room or conversation shows it), anything else is left as
     * it is. Only a composer's new ID is queued, and its text is kept as the person's own waiting message until the
     * library has queued it; if queuing fails or chat closes first it stays as "Not sent" with Try again (SF3).
     */
    private fun send(roomId: String, threadId: String?, text: String, clientId: String): SendResult {
        if (closed) return SendResult.NotSent(NOT_READY)
        if (posts[roomId] != true) return SendResult.NotSent(CANNOT_WRITE)
        val waiting = SendResult.Waiting(threadId ?: clientId)
        if (clientId in deleted) return waiting
        ChatStore.unsent[clientId]?.let { kept ->
            if (kept.failed) queue(clientId, kept)
            return waiting
        }
        holding(clientId)?.let { (w, message) ->
            if (message.notSent != null) later { held(w.timeline) { w.timeline.retrySend(EventOrTransactionId.TransactionId(clientId), SendTarget.Event) } }
            return waiting
        }
        if (clientId in used) return waiting
        if ((if (threadId == null) rooms[roomId] else threads[threadId]) == null) return SendResult.NotSent(NOT_READY)
        val kept = ChatUnsent(roomId, threadId, text, LocalDateTime.now())
        ChatStore.unsent[clientId] = kept
        used += clientId
        queue(clientId, kept)
        return waiting
    }

    /** [kept] into the library's queue; once it is there, the library's own echo shows it (SF3). */
    private fun queue(clientId: String, kept: ChatUnsent) {
        kept.failed = false
        poke()
        scope.launch {
            guard.withLock {
                val target = if (kept.threadId == null) rooms[kept.roomId] else threads[kept.threadId]
                val queued = !down && target != null && tried(::failed) {
                    val made = content(kept.text)
                    entering.incrementAndGet()
                    note() // P370: before the library has it; not written: the message goes all the same
                    try {
                        held(target.timeline, made) { target.timeline.send(made) }.close()
                    } catch (e: ClientException) {
                        entered() // refused: it stays in [ChatStore.unsent]. Any other end (chat closes now): the library may have stored it, so it stays counted
                        throw e
                    } finally {
                        made.close()
                    }
                } != null
                if (queued) ChatStore.unsent.remove(clientId) else kept.failed = true
            }
            poke()
        }
    }

    /** A library call on a message, off the main thread and never after the take-down. */
    private fun later(call: suspend () -> Unit) {
        scope.launch {
            guard.withLock { if (!down) tried(::failed) { call() } }
            poke()
        }
    }

    /** "Delete" on the person's own message that was not sent: kept text goes; a library's transaction leaves the queue. */
    private fun delete(clientId: String) {
        deleted += clientId
        if (ChatStore.unsent.remove(clientId) != null) return poke()
        val (w, _) = holding(clientId) ?: return
        later { held(w.timeline) { w.timeline.abortSend(EventOrTransactionId.TransactionId(clientId), SendTarget.Event) } }
    }

    /** For the tests: [message] as if a room's timeline showed it. */
    internal fun shownForTest(roomId: String, message: Message) {
        rooms[roomId]?.let { w -> synchronized(w.items) { w.items += Shown(message, null) } }
    }

    /** An opened conversation: its own timeline, kept until chat closes; never made after the take-down (S1). */
    private suspend fun openThread(threadId: String) {
        guard.withLock {
            if (down || threads.containsKey(threadId)) return
            val room = rooms.values.firstOrNull { w -> synchronized(w.items) { w.items.any { it?.message?.id == threadId } } }?.room ?: return
            tried(::failed) { threads[threadId] = timeline(room, ownsRoom = false, TimelineFocus.Thread(threadId)) }
        }
        poke()
    }

    /**
     * C21: hands [address] to [pushers] and returns at once. False: chat closes, or this build has no alert gateway
     * (C27).
     */
    override fun pusher(address: String?): Boolean {
        if (closed || alertsUrl.isEmpty() || alertsApp.isEmpty()) return false
        asked.update { address to it.second + 1 }
        return true
    }

    /**
     * Registers each address as this phone's pusher, one after the other, once the session is there. The gateway gets IDs
     * only (`event_id_only`). `append` is false, so the chat server drops the same phone's pusher of anyone else: until
     * this call arrived, that person's messages still reach this phone. So one that fails is made again while chat runs,
     * [PUSHER_RETRIES] times, after [retryMs] and each time twice as long (never all phones together, no storm at weak
     * signal); then in a new round: a new address, "Try again" on the Alerts screen, the network back, or chat's next
     * start. A round finds a registered address done and asks nothing. The two names are for the person's own list of
     * devices at the chat server: fixed words, nothing about the phone.
     */
    private suspend fun pushers(c: Client) {
        var registered: String? = null
        var last = asked.value
        var failures = 0
        while (true) {
            val round = asked.value
            if (round != last) failures = 0
            last = round
            val now = round.first
            registered?.takeIf { it != now }?.let { old ->
                val id = PusherIdentifiers(old, alertsApp)
                tried(::failed) { held(c, id) { c.deletePusher(id) } }
                registered = null
            }
            if (now != null && registered == null) {
                val id = PusherIdentifiers(now, alertsApp)
                val kind = PusherKind.Http(HttpPusherData(alertsUrl, PushFormat.EVENT_ID_ONLY, null))
                tried(::failed) { held(c, id, kind) { c.setPusher(id, kind, "ERP", "Phone", null, "en", false) } }?.let { registered = now }
            }
            if (registered == now || failures == PUSHER_RETRIES) asked.first { it != round }
            else withTimeoutOrNull(retryMs() shl failures++) { asked.first { it != round } }
        }
    }

    /** S1, S2: everything made is closed by the main job's take-down; the job returned ends when the store is closed. */
    override fun close(): Job {
        closed = true
        snapshot = emptyList()
        scope.cancel()
        return main
    }

    /** In the main job's `finally`: the sync stopped, every timeline, room and handle closed, the client last. */
    private suspend fun takeDown(): Unit = guard.withLock {
        down = true
        note(last = true) // P370: while the rooms still show what is not sent
        pushing?.cancelAndJoin() // before the client closes
        // SF3: text not queued yet stays as "Not sent" for the next client (memory only; gone with the lock and every wipe).
        for (kept in ChatStore.unsent.values) kept.failed = true
        snapshot = emptyList()
        sync?.let { s ->
            tried({}) { withTimeoutOrNull(STOP_MS) { held(s) { s.stop() } } } // F2: never waits for ever
            s.close()
        }
        for (w in threads.values) w.close()
        for (w in rooms.values) w.close()
        threads.clear()
        rooms.clear()
        for (l in lists.values) l.close()
        lists.clear()
        spacesHandle?.let {
            it.cancel()
            it.close()
        }
        service?.close()
        queueHandle?.let {
            it.cancel()
            it.close()
        }
        queueHandle = null
        spacesHandle = null
        service = null
        delegateHandle?.let {
            it.cancel()
            it.close()
        }
        client?.close()
        sync = null
        delegateHandle = null
        client = null
    }

    companion object {
        /** The sender shown on the person's own message the library has not queued yet. */
        const val YOU = "You"

        // TODO(R23 chat): making a task from a chat message in the app; it waits for the production chat (P146).
        const val TASK_LATER = "Making a task from chat comes with a later version of the app."

        /** A send refused at once: the room's rules do not let the person write in it (chat plan, row 3). */
        const val CANNOT_WRITE = "you cannot write in this room."

        /** A send before the conversation was opened here, or while chat closes. */
        const val NOT_READY = "chat is not ready yet. Try again in a moment."

        /** The library gave up on a message (chat plan, row 4); "Try again" sends that same message again. */
        const val NOT_GONE_THROUGH = "the message did not go through."

        /** A failed read is tried again after this, plus up to as much again at random (only while Chat is in front). */
        const val RETRY_MS = 30_000L

        /** C21: how often a failed pusher call is made again, after 1, 2, 4, 8 and 16 times [retryMs]: over about 15 to 30 minutes. */
        const val PUSHER_RETRIES = 5

        /** The longest the take-down waits for the sync to stop (it closes the store either way). */
        const val STOP_MS = 10_000L
        private val PAGE: UShort = 50u

        private fun at(ms: ULong): LocalDateTime = LocalDateTime.ofInstant(Instant.ofEpochMilli(ms.toLong()), ZoneId.systemDefault())

        private fun name(sender: String, profile: ProfileDetails): String = (profile as? ProfileDetails.Ready)?.displayName?.takeIf { it.isNotBlank() } ?: sender

        private fun id(of: EventOrTransactionId): String = when (of) {
            is EventOrTransactionId.EventId -> of.eventId
            is EventOrTransactionId.TransactionId -> of.transactionId
        }

        /**
         * The library's word on a message of the person's own still on the phone: waiting (not sent yet, or a failure
         * the library tries again by itself once the signal is back), or not sent (it gave up: Try again / Delete).
         */
        internal fun sendState(state: EventSendState?): Pair<Boolean, String?> = when (state) {
            is EventSendState.NotSentYet -> true to null
            is EventSendState.SendingFailed -> if (state.isRecoverable) true to null else false to NOT_GONE_THROUGH
            is EventSendState.Sent, null -> false to null
        }

        /** The person's words as they typed them: plain text, nothing read as formatting. */
        private fun plainText(text: String): RoomMessageEventContentWithoutRelation = messageEventContentNew(MessageType.Text(TextMessageContent(text, null)))

        /** A text message as core's [Message]; anything else (a state change, an unreadable event) is null. */
        private fun shown(e: EventTimelineItem, me: String): Shown? {
            val like = (e.content as? TimelineItemContent.MsgLike)?.content ?: return null
            val text = (like.kind as? MsgLikeKind.Message)?.content?.body ?: return null
            val (waiting, notSent) = sendState(e.localSendState)
            val clientId = (e.eventOrTransactionId as? EventOrTransactionId.TransactionId)?.transactionId
            val message = Message(id(e.eventOrTransactionId), name(e.sender, e.senderProfile), e.isOwn, text, at(e.timestamp), waiting, notSent, clientId)
            val latest = like.threadSummary?.let { summary -> held(summary) { summary.latestEvent() } }?.let { details ->
                try {
                    (details as? EmbeddedEventDetails.Ready)?.let { r ->
                        val body = ((r.content as? TimelineItemContent.MsgLike)?.content?.kind as? MsgLikeKind.Message)?.content?.body
                        body?.let { Message(id(r.eventOrTransactionId), name(r.sender, r.senderProfile), r.sender == me, it, at(r.timestamp)) }
                    }
                } finally {
                    details.destroy()
                }
            }
            return Shown(message, latest)
        }

        /** S3: the item, and the event read from it (with every native object inside), closed once read. */
        private fun shown(item: TimelineItem, me: String): Shown? = try {
            held(item) { item.asEvent() }?.let { event ->
                try {
                    shown(event, me)
                } finally {
                    event.destroy()
                }
            }
        } finally {
            item.close()
        }

        /** One change of a timeline applied to what it showed; every item handed over is closed, also one out of range. */
        private fun apply(items: MutableList<Shown?>, d: TimelineDiff, me: String) {
            fun shown(item: TimelineItem): Shown? = shown(item, me)
            when (d) {
                is TimelineDiff.Append -> items += d.values.map { shown(it) }
                is TimelineDiff.Clear -> items.clear()
                is TimelineDiff.PushFront -> items.add(0, shown(d.value))
                is TimelineDiff.PushBack -> items += shown(d.value)
                is TimelineDiff.PopFront -> if (items.isNotEmpty()) items.removeAt(0)
                is TimelineDiff.PopBack -> if (items.isNotEmpty()) items.removeAt(items.size - 1)
                is TimelineDiff.Insert -> items.add(d.index.toInt().coerceIn(0, items.size), shown(d.value))
                is TimelineDiff.Set -> shown(d.value).let { if (d.index.toInt() in items.indices) items[d.index.toInt()] = it }
                is TimelineDiff.Remove -> if (d.index.toInt() in items.indices) items.removeAt(d.index.toInt())
                is TimelineDiff.Truncate -> while (items.size > d.length.toInt()) items.removeAt(items.size - 1)
                is TimelineDiff.Reset -> {
                    items.clear()
                    items += d.values.map { shown(it) }
                }
            }
        }

        /** For the tests: [apply] over plain lists, so a stand-in item's closing can be checked. */
        internal fun applied(items: MutableList<Message?>, diffs: List<TimelineDiff>, me: String) {
            val shown = items.map { m -> m?.let { Shown(it, null) } }.toMutableList()
            for (d in diffs) apply(shown, d, me)
            items.clear()
            items += shown.map { it?.message }
        }
    }
}
