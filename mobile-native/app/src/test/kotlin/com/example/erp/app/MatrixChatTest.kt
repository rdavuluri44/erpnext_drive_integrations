package com.example.erp.app

import com.example.erp.core.ChatConnect
import com.example.erp.core.ChatGate
import com.example.erp.core.ChatSession
import com.example.erp.core.CLOCK_WRONG
import com.example.erp.core.Message
import com.example.erp.core.RoomRead
import com.example.erp.core.SendResult
import java.io.File
import java.time.LocalDateTime
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.matrix.rustcomponents.sdk.Client
import org.matrix.rustcomponents.sdk.ClientDelegate
import org.matrix.rustcomponents.sdk.ClientException
import org.matrix.rustcomponents.sdk.ClientSessionDelegate
import org.matrix.rustcomponents.sdk.EventOrTransactionId
import org.matrix.rustcomponents.sdk.EventSendState
import org.matrix.rustcomponents.sdk.EventTimelineItem
import org.matrix.rustcomponents.sdk.JoinRule
import org.matrix.rustcomponents.sdk.Membership
import org.matrix.rustcomponents.sdk.NoHandle
import org.matrix.rustcomponents.sdk.QueueWedgeError
import org.matrix.rustcomponents.sdk.RoomPowerLevels
import org.matrix.rustcomponents.sdk.RoomPowerLevelsValues
import org.matrix.rustcomponents.sdk.PusherIdentifiers
import org.matrix.rustcomponents.sdk.PusherKind
import org.matrix.rustcomponents.sdk.RoomMessageEventContentWithoutRelation
import org.matrix.rustcomponents.sdk.RoomSendQueueUpdate
import org.matrix.rustcomponents.sdk.RoomType
import org.matrix.rustcomponents.sdk.SendHandle
import org.matrix.rustcomponents.sdk.SendQueueRoomUpdateListener
import org.matrix.rustcomponents.sdk.SendTarget
import org.matrix.rustcomponents.sdk.Session
import org.matrix.rustcomponents.sdk.SpaceRoom
import org.matrix.rustcomponents.sdk.SpaceRoomList
import org.matrix.rustcomponents.sdk.SpaceRoomListEntriesListener
import org.matrix.rustcomponents.sdk.SpaceService
import org.matrix.rustcomponents.sdk.SpaceServiceJoinedSpacesListener
import org.matrix.rustcomponents.sdk.SyncService
import org.matrix.rustcomponents.sdk.SyncServiceBuilder
import org.matrix.rustcomponents.sdk.SyncServiceState
import org.matrix.rustcomponents.sdk.SyncServiceStateObserver
import org.matrix.rustcomponents.sdk.TaskHandle
import org.matrix.rustcomponents.sdk.Timeline
import org.matrix.rustcomponents.sdk.TimelineConfiguration
import org.matrix.rustcomponents.sdk.TimelineDiff
import org.matrix.rustcomponents.sdk.TimelineItem
import org.matrix.rustcomponents.sdk.TimelineListener
import org.matrix.rustcomponents.sdk.Room as LibraryRoom

/**
 * MatrixChat (S5) against stand-ins of the library's own classes, made with the bindings' `NoHandle` constructor: no
 * native code runs, and every object the app was handed can be checked for being closed. The library itself (its
 * native part) cannot run on this computer; a phone round records its real errors (cleanup list).
 */
class MatrixChatTest {
    private val chatHost = "chat.example.com"
    private val session = ChatSession("@a:$chatHost", "DEVICE1", "access-1", null, "https://$chatHost", null)

    /**
     * Every stand-in made, and how often each was closed. The library's threads add to it while the test thread reads
     * it (it was a plain list: a ConcurrentModificationException now and then, and lost entries), so a list safe for both.
     */
    private val made = java.util.concurrent.CopyOnWriteArrayList<Pair<String, AtomicInteger>>()

    private fun closer(what: String) = AtomicInteger().also { made += what to it }

    private fun unclosed() = made.filter { it.second.get() == 0 }.map { it.first }

    private fun space(id: String, type: RoomType = RoomType.Space, state: Membership = Membership.JOINED) =
        SpaceRoom(id, null, "Name of $id", null, null, null, type, 1uL, JoinRule.Public, null, false, null, 0uL, state, emptyList(), emptyList(), null)

    private inner class Handle : TaskHandle(NoHandle) {
        val closed = closer("handle")
        var cancelled = false

        override fun cancel() {
            cancelled = true
        }

        override fun close() {
            closed.incrementAndGet()
        }
    }

    /** What a timeline answers from its first page on; null: the start is reached at once. */
    @Volatile private var freshPage: (suspend (FakeTimeline) -> Boolean)? = null

    /** [failListener]: it cannot be listened to, so the app cannot use it. */
    private inner class FakeTimeline(val room: String, private val failListener: Boolean) : Timeline(NoHandle) {
        val closed = closer("timeline")
        var listener: TimelineListener? = null
        val sent = java.util.concurrent.CopyOnWriteArrayList<RoomMessageEventContentWithoutRelation>()

        /** The library refuses to queue now; [hold]: queuing waits for it. */
        @Volatile var refuse = false
        @Volatile var hold: CompletableDeferred<Unit>? = null
        val sending = CompletableDeferred<Unit>()

        /** The moment a message reaches the library, before it has it. */
        @Volatile var reached: () -> Unit = {}
        val retried = java.util.concurrent.CopyOnWriteArrayList<String>()
        val aborted = java.util.concurrent.CopyOnWriteArrayList<String>()

        override suspend fun send(msg: RoomMessageEventContentWithoutRelation): SendHandle {
            reached()
            sending.complete(Unit)
            hold?.await()
            if (refuse) throw ClientException.Generic("refused", null)
            return handle(msg)
        }

        private fun handle(msg: RoomMessageEventContentWithoutRelation): SendHandle = object : SendHandle(NoHandle) {
            val closed = closer("send handle")

            override fun close() {
                closed.incrementAndGet()
            }
        }.also { sent += msg }

        override suspend fun retrySend(itemId: EventOrTransactionId, target: SendTarget): Boolean =
            true.also { retried += (itemId as EventOrTransactionId.TransactionId).transactionId }

        override suspend fun abortSend(itemId: EventOrTransactionId, target: SendTarget): Boolean =
            true.also { aborted += (itemId as EventOrTransactionId.TransactionId).transactionId }

        override suspend fun addListener(listener: TimelineListener): TaskHandle {
            if (failListener) throw ClientException.Generic("no signal", null)
            return Handle().also { this.listener = listener }
        }

        /** How often older messages were asked for, and the library's answer: the start of the room was reached. */
        val pages = AtomicInteger()
        @Volatile var page: suspend () -> Boolean = { freshPage?.invoke(this) ?: true }

        override suspend fun paginateBackwards(numEvents: UShort): Boolean {
            pages.incrementAndGet()
            return page()
        }

        override fun close() {
            closed.incrementAndGet()
        }
    }

    private inner class FakeRoom(val id: String, private val failListener: Boolean = false, private val posts: Boolean = true) : LibraryRoom(NoHandle) {
        val closed = closer("room $id")
        val timelines = java.util.concurrent.CopyOnWriteArrayList<FakeTimeline>()

        override suspend fun getPowerLevels(): RoomPowerLevels = object : RoomPowerLevels(NoHandle) {
            val closed = closer("levels $id")

            override fun values() = RoomPowerLevelsValues(50, 50, 50, 50, 0, 50, 0, 50, 50, 50, 50, 50, 50)

            override fun userPowerLevels(): Map<String, Long> = if (posts) emptyMap() else mapOf(session.user to -1L)

            override fun close() {
                closed.incrementAndGet()
            }
        }

        override suspend fun timelineWithConfiguration(configuration: TimelineConfiguration): Timeline = FakeTimeline(id, failListener).also { timelines += it }

        override fun close() {
            closed.incrementAndGet()
        }
    }

    /** The server's spaces and rooms as the stand-in hands them out; [failing] spaces cannot be read now. */
    private inner class Server {
        // Read by the library's threads while the test changes or reads them: collections safe for both.
        val spaces = java.util.concurrent.CopyOnWriteArrayList(listOf("site-a", "site-b"))
        val children = java.util.concurrent.ConcurrentHashMap(mapOf("site-a" to listOf("a-eng"), "site-b" to listOf("b-eng")))
        val failing: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()
        @Volatile var serviceFails = false

        /** Rooms the space names and the library does not have yet. */
        val unknown: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()
        val rooms = java.util.concurrent.ConcurrentHashMap<String, FakeRoom>()
        @Volatile var started = 0
        @Volatile var stopped = 0

        /** What the chat server was asked about pushers, in order; [pusherGate] holds or fails a call. */
        val pushers = java.util.concurrent.CopyOnWriteArrayList<String>()
        @Volatile var pusherGate: suspend () -> Unit = {}

        /** P370: what the library's send queue holds when it is asked, then its listener; [queueFails]: it cannot be read. */
        val queue = java.util.concurrent.CopyOnWriteArrayList<String>()
        @Volatile var queueFails = false
        @Volatile var queueTold: SendQueueRoomUpdateListener? = null

        /** The sync's listener and its handle; [syncFails]: the library does not take one. */
        @Volatile var syncTold: SyncServiceStateObserver? = null
        @Volatile var syncHandle: Handle? = null
        @Volatile var syncFails = false

        /** The listener was closed already when the sync was stopped. */
        @Volatile var toldNothingAtTheStop = false

        /** The library's listeners for the spaces and for each space's rooms. */
        val told = java.util.concurrent.CopyOnWriteArrayList<() -> Unit>()

        /** The library telling that something changed. */
        fun tell() = told.forEach { it() }
    }

    private inner class FakeClient(private val server: Server) : Client(NoHandle) {
        val closed = closer("client")

        override fun setDelegate(delegate: ClientDelegate?): TaskHandle = Handle()

        override suspend fun restoreSession(session: Session) = Unit

        override suspend fun subscribeToSendQueueUpdates(listener: SendQueueRoomUpdateListener): TaskHandle {
            if (server.queueFails) throw ClientException.Generic("no store", null)
            for (id in server.queue) listener.onUpdate("a-eng", RoomSendQueueUpdate.NewLocalEvent(id))
            server.queueTold = listener
            return Handle()
        }

        override suspend fun setPusher(identifiers: PusherIdentifiers, kind: PusherKind, appDisplayName: String, deviceDisplayName: String, profileTag: String?, lang: String, append: Boolean) {
            val http = (kind as PusherKind.Http).data
            server.pushers += "set ${identifiers.pushkey} ${identifiers.appId} ${http.url} ${http.format} ${http.defaultPayload} $appDisplayName $deviceDisplayName $profileTag $append"
            server.pusherGate()
        }

        override suspend fun deletePusher(identifiers: PusherIdentifiers) {
            server.pushers += "delete ${identifiers.pushkey} ${identifiers.appId}"
        }

        override fun syncService(): SyncServiceBuilder = object : SyncServiceBuilder(NoHandle) {
            val closed = closer("sync builder")

            override fun withOfflineMode(): SyncServiceBuilder = this

            override suspend fun finish(): SyncService = object : SyncService(NoHandle) {
                val closed = closer("sync")

                // As the library: the state it has now at once, then each change.
                override fun state(listener: SyncServiceStateObserver): TaskHandle {
                    if (server.syncFails) throw ClientException.Generic("no listener", null)
                    server.syncTold = listener
                    listener.onUpdate(SyncServiceState.IDLE)
                    return Handle().also { server.syncHandle = it }
                }

                override suspend fun start() {
                    server.started++
                    server.syncTold?.onUpdate(SyncServiceState.RUNNING)
                }

                override suspend fun stop() {
                    server.toldNothingAtTheStop = server.syncHandle?.let { it.cancelled && it.closed.get() == 1 } == true
                    server.stopped++
                }

                override fun close() {
                    closed.incrementAndGet()
                }
            }

            override fun close() {
                closed.incrementAndGet()
            }
        }

        override suspend fun spaceService(): SpaceService {
            if (server.serviceFails) throw ClientException.Generic("no signal", null)
            return object : SpaceService(NoHandle) {
                val closed = closer("space service")

                override suspend fun topLevelJoinedSpaces(): List<SpaceRoom> = if (server.serviceFails) throw ClientException.Generic("no signal", null) else server.spaces.map { space(it) }

                override suspend fun subscribeToTopLevelJoinedSpaces(listener: SpaceServiceJoinedSpacesListener): TaskHandle =
                    Handle().also { server.told += { listener.onUpdate(emptyList()) } }

                override suspend fun spaceRoomList(spaceId: String): SpaceRoomList = object : SpaceRoomList(NoHandle) {
                    val closed = closer("space list $spaceId")

                    override suspend fun paginate() = Unit

                    override suspend fun subscribeToRoomUpdate(listener: SpaceRoomListEntriesListener): TaskHandle =
                        Handle().also { server.told += { listener.onUpdate(emptyList()) } }

                    override suspend fun rooms(): List<SpaceRoom> {
                        if (spaceId in server.failing) throw ClientException.Generic("error sending request", "a 502")
                        return server.children[spaceId].orEmpty().map { space(it, RoomType.Room) } + space("$spaceId-left", RoomType.Room, Membership.LEFT)
                    }

                    override fun close() {
                        closed.incrementAndGet()
                    }
                }

                override fun close() {
                    closed.incrementAndGet()
                }
            }
        }

        override fun getRoom(roomId: String): LibraryRoom? =
            if (roomId in server.unknown) null else server.rooms.getOrPut(roomId) { FakeRoom(roomId, failListener = roomId.startsWith("bad"), posts = !roomId.startsWith("notices")) }

        override fun close() {
            closed.incrementAndGet()
        }
    }

    /** The store's folder; not there unless a test makes it. */
    private var dir = File("unused")

    private fun open(after: kotlinx.coroutines.Job? = null) = ChatOpen(dir, "key", session, emptyList(), renewed = { true }, ended = {}, after = after)

    /** Chat on the stand-in [server]; [front]: the Chat screen in front, so a failed read is tried again (after 10 ms). */
    /** The message content the app hands the library, as a stand-in (the real one is made natively); [text] kept to check. */
    private inner class Content(val text: String) : RoomMessageEventContentWithoutRelation(NoHandle) {
        val closed = closer("content")

        override fun close() {
            closed.incrementAndGet()
        }
    }

    private fun chat(server: Server, after: kotlinx.coroutines.Job? = null, front: Boolean = true, retryMs: Long = 10, alertsUrl: String = gateway, alertsApp: String = "com.example.app", pageMs: Long = 60_000, settleMs: Long = 0) =
        MatrixChat(open(after), { _, _: ClientSessionDelegate -> FakeClient(server) }, retryMs = { retryMs }, content = { Content(it) }, alertsUrl = alertsUrl, alertsApp = alertsApp, pageMs = pageMs, settleMs = settleMs).also { if (front) it.front(true) }

    /** A made-up alert gateway. */
    private val gatewayHost = "gateway.example.com"
    private val gateway = "http://$gatewayHost:5000/_matrix/push/v1/notify"

    private fun set(address: String) = "set $address com.example.app $gateway EVENT_ID_ONLY null ERP Phone null false"

    /** C21: the address is registered as an `http` pusher with IDs only; a new one replaces it, null removes it. */
    @Test
    fun c21ThePusherIsSetReplacedAndRemoved() {
        val server = Server()
        val chat = chat(server)
        assertTrue(chat.pusher("address-1"))
        waitFor("the first") { server.pushers.size == 1 }
        assertTrue(chat.pusher("address-2"))
        waitFor("the second") { server.pushers.size == 3 }
        assertTrue(chat.pusher(null))
        waitFor("removed") { server.pushers.size == 4 }
        assertEquals(listOf(set("address-1"), "delete address-1 com.example.app", set("address-2"), "delete address-2 com.example.app"), server.pushers.toList())
        runBlocking { chat.close().join() }
        assertFalse("chat closed: the next start tells it", chat.pusher("address-3"))
        assertEquals(4, server.pushers.size)
    }

    /** P370, the owner's C3 of 23 Dec 2026, point 4: the library's own queue is counted: what an earlier run left, what comes and what goes; the same message in a room counts once. */
    @Test
    fun p370_c3_theUnsentMessagesInTheLibrarysQueueAreCounted() {
        val server = Server()
        server.queue += listOf("txn-1", "txn-2")
        val chat = chat(server)
        waitFor("the rooms") { rooms(chat).size == 2 && server.rooms["a-eng"]?.timelines?.isNotEmpty() == true }
        assertEquals("left by an earlier run", 2, chat.queued)
        val told = server.queueTold!!
        told.onUpdate("b-eng", RoomSendQueueUpdate.NewLocalEvent("txn-3"))
        assertEquals(3, chat.queued)
        told.onUpdate("a-eng", RoomSendQueueUpdate.SentEvent("txn-1", "event-1"))
        told.onUpdate("b-eng", RoomSendQueueUpdate.CancelledLocalEvent("txn-3"))
        assertEquals(1, chat.queued)
        fun shown(id: String, waiting: Boolean) = Message(id, "A", true, "text", java.time.LocalDateTime.now(), waiting, null, id)
        chat.shownForTest("a-eng", shown("txn-2", waiting = true))
        assertEquals("the same one", 1, chat.queued)
        chat.shownForTest("a-eng", shown("txn-4", waiting = true))
        chat.shownForTest("a-eng", shown("txn-5", waiting = false))
        assertEquals("only what is not sent", 2, chat.queued)
        runBlocking { withTimeout(5_000) { chat.close().join() } }
        assertEquals("the queue's handle is closed too", emptyList<String>(), unclosed())
        // The library cannot say: not known, never 0; chat itself goes on.
        val deaf = Server().also { it.queueFails = true }
        val second = chat(deaf)
        waitFor("the rooms") { rooms(second).size == 2 }
        assertNull(second.queued)
        runBlocking { withTimeout(5_000) { second.close().join() } }
    }

    /**
     * P370, point 4: the number kept on the phone for the sign-out question: put right when chat opens, written before the
     * library has a message (an app stopped there says one too many, never one too few), also from two rooms at once, lowered
     * when one was sent or not taken, and never written again once chat is closed.
     */
    @Test
    fun p370_c3_theNumberKeptOnThePhoneIsNeverTooLow() {
        dir = java.nio.file.Files.createTempDirectory("chat").toFile()
        val file = File(dir, "unsent")
        fun says(what: String, n: String) = waitFor("$what: $n, it says ${file.takeIf { it.exists() }?.readText()}") { file.exists() && file.readText() == n }
        try {
            file.writeText("7") // left too high by an app stopped in between
            val server = Server()
            server.queue += "txn-1"
            val chat = chat(server)
            waitFor("rooms") { rooms(chat).size == 2 && server.rooms.size == 2 && server.rooms.values.all { it.timelines.isNotEmpty() } }
            says("counted anew", "1")
            val a = timeline(server, "a-eng")
            a.hold = CompletableDeferred()
            var before = ""
            a.reached = { before = file.readText() } // read there: later the reading of the rooms writes the number too
            actions(chat).send("a-eng", null, "One", "c1")
            runBlocking { withTimeout(5_000) { a.sending.await() } }
            assertEquals("before the library has it", "2", before)
            a.reached = {}
            // From two rooms at once: only now, so the first is surely the one on its way (it had been left to chance).
            actions(chat).send("b-eng", null, "Two", "c2")
            a.hold!!.complete(Unit)
            says("both on their way", "3")
            waitFor("both queued") { ChatStore.unsent.isEmpty() }
            val told = server.queueTold!!
            told.onUpdate("a-eng", RoomSendQueueUpdate.NewLocalEvent("txn-2"))
            told.onUpdate("b-eng", RoomSendQueueUpdate.NewLocalEvent("txn-3"))
            told.onUpdate("a-eng", RoomSendQueueUpdate.SentEvent("txn-1", "event-1"))
            says("one sent, each counted once", "2")
            a.refuse = true
            actions(chat).send("a-eng", null, "Three", "c3")
            waitFor("not taken") { ChatStore.unsent["c3"]?.failed == true }
            told.onUpdate("a-eng", RoomSendQueueUpdate.CancelledLocalEvent("txn-2"))
            says("one removed, one not taken", "1")
            runBlocking { withTimeout(5_000) { chat.close().join() } }
            assertEquals("1", file.readText())
            told.onUpdate("b-eng", RoomSendQueueUpdate.SentEvent("txn-3", "event-3"))
            Thread.sleep(100)
            assertEquals("closed: nothing is written any more", "1", file.readText())
        } finally {
            dir.deleteRecursively()
        }
    }

    /**
     * P370, point 4: chat closes (the app locks) while a message is handed over: the library may have stored it without a
     * word, so it stays counted, also closed so again; the next opening counts what the library really has.
     */
    @Test
    fun p370_c3_aMessageHandedOverWhileChatClosesStaysCounted() {
        dir = java.nio.file.Files.createTempDirectory("chat").toFile()
        val file = File(dir, "unsent")
        try {
            for (round in 1..2) {
                val server = Server()
                server.queue += "txn-1"
                val chat = chat(server)
                waitFor("rooms") { rooms(chat).size == 2 && server.rooms.size == 2 && server.rooms.values.all { it.timelines.isNotEmpty() } }
                waitFor("round $round: counted anew") { file.exists() && file.readText() == "1" }
                val a = timeline(server, "a-eng")
                a.hold = CompletableDeferred()
                actions(chat).send("a-eng", null, "One", "c$round")
                runBlocking { withTimeout(5_000) { a.sending.await() } }
                runBlocking { withTimeout(5_000) { chat.close().join() } }
                assertEquals("round $round: never too low", "2", file.readText())
                ChatStore.locked() // the typed text goes with the lock, so nothing else names it
                assertTrue(ChatStore.unsent.isEmpty())
            }
        } finally {
            dir.deleteRecursively()
        }
    }

    /** The library cannot tell its queue: an earlier run's number stands until something is sent; then the number is not known. */
    @Test
    fun p370_c3_anUncountedQueueIsNeverKeptAsANumber() {
        dir = java.nio.file.Files.createTempDirectory("chat").toFile()
        try {
            File(dir, "unsent").writeText("0")
            val server = Server().also { it.queueFails = true }
            val chat = chat(server)
            waitFor("rooms") { rooms(chat).size == 2 && server.rooms["a-eng"]?.timelines?.isNotEmpty() == true }
            assertEquals("0", File(dir, "unsent").readText())
            actions(chat).send("a-eng", null, "One", "c1")
            waitFor("queued") { timeline(server, "a-eng").sent.size == 1 }
            assertNull(File(dir, "unsent").readText().toIntOrNull())
            runBlocking { withTimeout(5_000) { chat.close().join() } }
        } finally {
            dir.deleteRecursively()
        }
    }

    /** C21: no signal, or a call that never ends, holds up neither the rooms nor the closing. */
    @Test
    fun c21APusherCallWithoutAnAnswerHoldsNothingUp() {
        val server = Server()
        server.pusherGate = { throw ClientException.Generic("no signal", null) }
        val chat = chat(server)
        assertTrue(chat.pusher("address-1"))
        waitFor("the failed call") { server.pushers.isNotEmpty() }
        server.pusherGate = { kotlinx.coroutines.awaitCancellation() }
        assertTrue(chat.pusher("address-2"))
        waitFor("a call that hangs") { server.pushers.size >= 2 }
        waitFor("the rooms") { rooms(chat).size == 2 }
        assertEquals("a failed registration is no trouble the person reads", null, chat.trouble)
        runBlocking { kotlinx.coroutines.withTimeout(5_000) { chat.close().join() } }
        assertEquals("everything closed", emptyList<String>(), unclosed())
    }

    /** C21: a registration that failed is made again while chat runs, a few times only; a new address starts again. */
    @Test
    fun c21AFailedRegistrationIsMadeAgainAFewTimes() {
        val server = Server()
        server.pusherGate = { if (server.pushers.size < 3) throw ClientException.Generic("no signal", null) }
        val chat = chat(server)
        chat.pusher("address-1")
        waitFor("the third call worked") { server.pushers.size == 3 }
        server.pusherGate = { throw ClientException.Generic("no signal", null) }
        chat.pusher("address-2")
        var all = List(3) { set("address-1") } + "delete address-1 com.example.app" + List(1 + MatrixChat.PUSHER_RETRIES) { set("address-2") }
        waitFor("the last try") { server.pushers.size == all.size }
        Thread.sleep(700) // the next pause would be 320 ms
        assertEquals("no more after the last", all, server.pushers.toList())
        // "Try again", or the network back: a new round for the same address; one that is registered is not asked about.
        chat.pusher("address-2")
        all += List(1 + MatrixChat.PUSHER_RETRIES) { set("address-2") }
        waitFor("the second round") { server.pushers.size == all.size }
        Thread.sleep(700)
        assertEquals("one round more, not two", all, server.pushers.toList())
        server.pusherGate = {}
        chat.pusher("address-3")
        waitFor("a new address starts again, nothing to delete") { server.pushers.toList() == all + set("address-3") }
        chat.pusher("address-3")
        Thread.sleep(200)
        assertEquals("registered: nothing is asked again", all + set("address-3"), server.pushers.toList())
        runBlocking { chat.close().join() }
    }

    /** C21: the lock, a sign-out or a wipe closes chat in the middle of a pause: no call follows. */
    @Test
    fun c21ChatClosedDuringAPauseRegistersNothingMore() {
        val server = Server()
        server.pusherGate = { throw ClientException.Generic("no signal", null) }
        val chat = chat(server, retryMs = 300)
        chat.pusher("address-1")
        waitFor("the failed call") { server.pushers.isNotEmpty() }
        runBlocking { chat.close().join() }
        assertFalse(chat.pusher("address-1"))
        val then = server.pushers.toList()
        Thread.sleep(1_000)
        assertEquals(then, server.pushers.toList())
    }

    /** C27: a build without the gateway's address or the app's ID there sets no pusher, and chat runs as before. */
    @Test
    fun c27WithoutTheGatewaysValuesNothingIsSet() {
        for ((url, app) in listOf("" to "com.example.app", gateway to "", "" to "")) {
            val server = Server()
            val chat = chat(server, alertsUrl = url, alertsApp = app)
            assertFalse(chat.pusher("address-1"))
            waitFor("the rooms") { rooms(chat).size == 2 }
            assertEquals(emptyList<String>(), server.pushers.toList())
            runBlocking { chat.close().join() }
        }
    }

    private fun actions(chat: MatrixChat) = chat.actions { _, done -> done(true, null) }

    private fun timeline(server: Server, room: String) = server.rooms.getValue(room).timelines.last()

    /** Chat plan phase 2: a new conversation goes into the room's send queue as typed; everything handed over is closed. */
    @Test
    fun p3ANewConversationGoesIntoTheSendQueue() {
        val server = Server()
        val chat = chat(server)
        waitFor("rooms") { rooms(chat).size == 2 && server.rooms.size == 2 }
        assertTrue("the room lets the person write", chat.spaces().flatMap { it.rooms }.first { it.id == "a-eng" }.mayPost)
        assertEquals(SendResult.Waiting("c1"), actions(chat).send("a-eng", null, "Concrete at 11:00", "c1"))
        waitFor("queued") { timeline(server, "a-eng").sent.size == 1 }
        waitFor("the library's echo shows it now") { ChatStore.unsent.isEmpty() }
        assertEquals("the same ID never queued twice", SendResult.Waiting("c1"), actions(chat).send("a-eng", null, "Concrete at 11:00", "c1"))
        Thread.sleep(100)
        assertEquals(1, timeline(server, "a-eng").sent.size)
        assertEquals("Concrete at 11:00", (timeline(server, "a-eng").sent.single() as Content).text)
        runBlocking { withTimeout(5_000) { chat.close().join() } }
        assertEquals("the content and the send handle closed too", emptyList<String>(), unclosed())
    }

    /** Chat plan row 3: a room the person may not write in refuses at once; nothing is queued, the text stays. */
    @Test
    fun p3ARoomThePersonMayNotWriteInRefusesAtOnce() {
        val server = Server()
        server.children["site-a"] = listOf("notices-a")
        val chat = chat(server)
        waitFor("rooms") { rooms(chat)["site-a"] == listOf("notices-a") && server.rooms.containsKey("notices-a") }
        assertFalse(chat.spaces().flatMap { it.rooms }.first { it.id == "notices-a" }.mayPost)
        assertEquals(SendResult.NotSent(MatrixChat.CANNOT_WRITE), actions(chat).send("notices-a", null, "Hello", "c1"))
        Thread.sleep(100)
        assertTrue(timeline(server, "notices-a").sent.isEmpty())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** Chat plan row 4: "Try again" on a message the library gave up on retries that transaction; "Delete" takes it out. */
    @Test
    fun p3TryAgainRetriesTheSameTransactionAndDeleteTakesItOut() {
        val server = Server()
        val chat = chat(server)
        waitFor("rooms") { rooms(chat).size == 2 && server.rooms.size == 2 }
        chat.shownForTest("a-eng", Message("txn-1", "Me", true, "Concrete at 11:00", LocalDateTime.of(2026, 12, 9, 9, 0), notSent = MatrixChat.NOT_GONE_THROUGH, clientId = "txn-1"))
        actions(chat).send("a-eng", null, "Concrete at 11:00", "txn-1")
        waitFor("retried") { timeline(server, "a-eng").retried == listOf("txn-1") }
        assertTrue("never a second message", timeline(server, "a-eng").sent.isEmpty())
        actions(chat).delete("txn-1")
        waitFor("taken out") { timeline(server, "a-eng").aborted == listOf("txn-1") }
        // Review SF2: Try again after Delete sends nothing, neither fresh nor as a retry.
        actions(chat).send("a-eng", null, "Concrete at 11:00", "txn-1")
        Thread.sleep(100)
        assertTrue(timeline(server, "a-eng").sent.isEmpty())
        assertEquals(listOf("txn-1"), timeline(server, "a-eng").retried)
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** Review SF1: Try again on a new conversation whose first message failed (its ID is the conversation's) retries it. */
    @Test
    fun sf1TryAgainOnANewConversationsFirstMessageRetriesIt() {
        val server = Server()
        val chat = chat(server)
        waitFor("rooms") { rooms(chat).size == 2 && server.rooms.size == 2 }
        chat.shownForTest("a-eng", Message("txn-9", "Me", true, "Pour tomorrow", LocalDateTime.of(2026, 12, 9, 9, 0), notSent = MatrixChat.NOT_GONE_THROUGH, clientId = "txn-9"))
        actions(chat).send("a-eng", "txn-9", "Pour tomorrow", "txn-9")
        waitFor("retried") { timeline(server, "a-eng").retried == listOf("txn-9") }
        assertTrue(timeline(server, "a-eng").sent.isEmpty())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    private fun mine(chat: MatrixChat, id: String) = chat.spaces().flatMap { it.rooms }.flatMap { it.threads }.flatMap { it.messages }.firstOrNull { it.clientId == id }

    /** Review SF3: text the library would not queue stays as the person's own "Not sent", and Try again queues it. */
    @Test
    fun sf3TextTheLibraryWouldNotQueueStaysAndTryAgainQueuesIt() {
        val server = Server()
        val chat = chat(server)
        waitFor("rooms") { rooms(chat).size == 2 && server.rooms.size == 2 }
        timeline(server, "a-eng").refuse = true
        assertEquals(SendResult.Waiting("c2"), actions(chat).send("a-eng", null, "Concrete at 11:00", "c2"))
        waitFor("kept as not sent") { mine(chat, "c2")?.notSent == MatrixChat.NOT_GONE_THROUGH }
        assertEquals("Concrete at 11:00", mine(chat, "c2")?.text)
        timeline(server, "a-eng").refuse = false
        actions(chat).send("a-eng", "c2", "Concrete at 11:00", "c2")
        waitFor("queued") { timeline(server, "a-eng").sent.size == 1 && ChatStore.unsent.isEmpty() }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** Review SF3: chat closing while the text is being queued keeps it as "Not sent" for the next client. */
    @Test
    fun sf3ChatClosingBeforeTheQueueKeepsTheText() {
        val server = Server()
        val chat = chat(server)
        waitFor("rooms") { rooms(chat).size == 2 && server.rooms.size == 2 }
        val line = timeline(server, "a-eng")
        line.hold = CompletableDeferred()
        actions(chat).send("a-eng", null, "Concrete at 11:00", "c3")
        runBlocking { withTimeout(5_000) { line.sending.await() } }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
        val kept = ChatStore.unsent.getValue("c3")
        assertTrue(kept.failed)
        assertEquals("Concrete at 11:00", kept.text)
    }

    /** The library's send states in the app's words: waiting (also a failure it retries by itself), or not sent. */
    @Test
    fun p3TheLibrarysSendStatesInTheAppsWords() {
        assertEquals(true to null, MatrixChat.sendState(EventSendState.NotSentYet(null)))
        assertEquals(true to null, MatrixChat.sendState(EventSendState.SendingFailed(QueueWedgeError.GenericApiError("no signal"), isRecoverable = true)))
        assertEquals(false to MatrixChat.NOT_GONE_THROUGH, MatrixChat.sendState(EventSendState.SendingFailed(QueueWedgeError.GenericApiError("refused"), isRecoverable = false)))
        assertEquals(false to null, MatrixChat.sendState(EventSendState.Sent("\$event")))
        assertEquals(false to null, MatrixChat.sendState(null))
    }

    private fun waitFor(what: String, check: () -> Boolean) {
        val until = System.currentTimeMillis() + 5_000
        while (!check()) {
            check(System.currentTimeMillis() < until) { "timed out: $what" }
            Thread.sleep(10)
        }
    }

    private fun rooms(chat: MatrixChat) = chat.spaces().associate { it.id to it.rooms.map { r -> r.id } }

    @org.junit.Before
    fun clean() = ChatStore.unsent.clear()

    @Test
    fun m1OneSpaceThatCannotBeReadKeepsWhatItHadAndTheReadsGoOn() {
        val server = Server()
        val chat = chat(server)
        waitFor("both spaces") { rooms(chat) == mapOf("site-a" to listOf("a-eng"), "site-b" to listOf("b-eng")) }
        // Site B cannot be read for a while, and Site A gets a new room meanwhile: A is read again, B keeps its room.
        server.failing += "site-b"
        server.children["site-a"] = listOf("a-eng", "a-store")
        server.tell()
        waitFor("the new room of A") { rooms(chat)["site-a"] == listOf("a-eng", "a-store") }
        assertEquals(listOf("b-eng"), rooms(chat)["site-b"])
        // The whole hierarchy cannot be read: everything shown stays.
        server.serviceFails = true
        server.tell()
        Thread.sleep(100)
        assertEquals(mapOf("site-a" to listOf("a-eng", "a-store"), "site-b" to listOf("b-eng")), rooms(chat))
        // Back: the reads never stopped.
        server.serviceFails = false
        server.failing.clear()
        server.children["site-b"] = listOf("b-eng", "b-hr")
        waitFor("B read again") { rooms(chat)["site-b"] == listOf("b-eng", "b-hr") }
        assertNull("no signal is never a safety problem", chat.trouble)
        // A space the person left goes, and its rooms' timelines are closed at once (review L-b).
        server.spaces -= "site-a"
        server.tell()
        waitFor("A gone") { rooms(chat).keys == setOf("site-b") }
        waitFor("A's rooms closed") { listOf("a-eng", "a-store").all { server.rooms.getValue(it).closed.get() > 0 } }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P2 of the peak design: no timer asks the server; what the library tells is shown, and the screen hears of it. */
    @Test
    fun p2AChangeTheLibraryTellsIsShownWithoutATimer() {
        val server = Server()
        val chat = chat(server, front = false)
        waitFor("both spaces") { rooms(chat).size == 2 }
        val seen = chat.changes.value
        server.children["site-b"] = listOf("b-eng", "b-hr")
        Thread.sleep(100)
        assertEquals("nothing read without a word from the library", listOf("b-eng"), rooms(chat)["site-b"])
        server.tell()
        waitFor("told") { rooms(chat)["site-b"] == listOf("b-eng", "b-hr") }
        assertTrue("the screen is told", chat.changes.value > seen)
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: the state of the library's sync reaches the client, each change redraws, and its listener is closed once, before the sync stops. */
    @Test
    fun p406TheSyncsStateIsTold() {
        val server = Server()
        val chat = chat(server)
        waitFor("running") { chat.syncing && rooms(chat).size == 2 }
        for (state in SyncServiceState.entries - SyncServiceState.RUNNING) {
            var seen = chat.changes.value
            server.syncTold!!.onUpdate(state)
            assertFalse("$state", chat.syncing)
            assertTrue("the screen is told: $state", chat.changes.value > seen)
            seen = chat.changes.value
            server.syncTold!!.onUpdate(SyncServiceState.RUNNING)
            assertTrue("running after $state", chat.syncing)
            assertTrue("the screen is told: running", chat.changes.value > seen)
        }
        val shut = chat.close()
        assertFalse("closed", chat.syncing)
        runBlocking { withTimeout(5_000) { shut.join() } }
        assertTrue("closed before the stop", server.toldNothingAtTheStop)
        assertEquals("once", 1, server.syncHandle!!.closed.get())
        assertEquals(emptyList<String>(), unclosed())
    }

    /** P406: without the library's word on its sync chat works as before. */
    @Test
    fun p406ChatGoesOnWithoutTheSyncsState() {
        val server = Server().apply { syncFails = true }
        val chat = chat(server)
        waitFor("rooms") { rooms(chat).size == 2 }
        assertFalse(chat.syncing)
        assertEquals(1, server.started)
        runBlocking { withTimeout(5_000) { chat.close().join() } }
        assertEquals(emptyList<String>(), unclosed())
    }

    /** A failed read is tried again only while the Chat screen is in front. */
    @Test
    fun p2AFailedReadWaitsWhileChatIsNotInFront() {
        val server = Server()
        server.children["site-a"] = listOf("bad-room")
        val chat = chat(server, front = false)
        waitFor("tried once") { (server.rooms["bad-room"]?.timelines?.size ?: 0) == 1 }
        Thread.sleep(150)
        assertEquals("not tried again out of sight", 1, server.rooms.getValue("bad-room").timelines.size)
        chat.front(true)
        waitFor("tried again in front") { server.rooms.getValue("bad-room").timelines.size >= 2 }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    @Test
    fun m1ARoomWhoseTimelineFailsIsTriedAgainAndClosedEachTime() {
        val server = Server()
        server.children["site-a"] = listOf("a-eng", "bad-room")
        val chat = chat(server)
        waitFor("tried more than once") { (server.rooms["bad-room"]?.timelines?.size ?: 0) >= 2 }
        assertEquals(listOf("a-eng", "bad-room"), rooms(chat)["site-a"])
        val bad = server.rooms.getValue("bad-room")
        assertTrue("each failed timeline closed", bad.timelines.all { it.closed.get() > 0 })
        assertTrue("the room closed each time", bad.closed.get() >= 2)
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    private fun said(id: String) = Message(id, "A", false, "Text of $id", LocalDateTime.of(2026, 12, 27, 9, 0))

    private fun room(chat: MatrixChat, id: String) = chat.spaces().flatMap { it.rooms }.first { it.id == id }

    private fun read(chat: MatrixChat, id: String) = room(chat, id).read

    private fun conversations(chat: MatrixChat, id: String) = room(chat, id).threads.map { it.id }.toSet()

    private fun FakeTimeline.restart(diff: TimelineDiff = TimelineDiff.Clear) = listener!!.onUpdate(listOf(diff))

    /** Chat with both rooms read once, to their start. */
    private fun readChat(server: Server, front: Boolean = true, retryMs: Long = 10, pageMs: Long = 60_000, settleMs: Long = 0) = chat(server, front = front, retryMs = retryMs, pageMs = pageMs, settleMs = settleMs).also { chat ->
        waitFor("both rooms read") { chat.spaces().flatMap { it.rooms }.let { r -> r.size == 2 && r.all { it.read == RoomRead.WHOLE } } }
    }

    /** P406: after a gap the library clears the room and sends only what is new: the older messages are read back. */
    @Test
    fun p406AClearedRoomIsReadBack() {
        val server = Server()
        val chat = readChat(server)
        val line = timeline(server, "a-eng")
        line.page = { chat.shownForTest("a-eng", said("old")); true }
        line.restart()
        chat.shownForTest("a-eng", said("new"))
        server.tell()
        waitFor("the older one is back beside the new one") { conversations(chat, "a-eng") == setOf("old", "new") && read(chat, "a-eng") == RoomRead.WHOLE }
        assertEquals("one page was enough", 2, line.pages.get())
        assertEquals("the other room was not asked", 1, timeline(server, "b-eng").pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: only an answer came, which the room hides: the room says it is being read, never that it is empty. */
    @Test
    fun p406AResetWithoutAConversationSaysReadingUntilItIsBack() {
        val server = Server()
        val chat = readChat(server)
        val line = timeline(server, "a-eng")
        val gate = CompletableDeferred<Unit>()
        line.page = { gate.await(); chat.shownForTest("a-eng", said("old")); true }
        line.restart(TimelineDiff.Reset(emptyList()))
        waitFor("being read") { line.pages.get() == 2 && read(chat, "a-eng") == RoomRead.READING }
        assertEquals(emptySet<String>(), conversations(chat, "a-eng"))
        gate.complete(Unit)
        waitFor("back") { conversations(chat, "a-eng") == setOf("old") && read(chat, "a-eng") == RoomRead.WHOLE }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a read without an answer stops neither the other rooms, nor sending, nor the closing. */
    @Test
    fun p406AReadWithoutAnAnswerHoldsNothingUp() {
        val server = Server()
        val chat = readChat(server)
        val line = timeline(server, "a-eng")
        val timelineOpen = CompletableDeferred<Boolean>()
        line.page = {
            try {
                kotlinx.coroutines.awaitCancellation()
            } finally {
                withContext(NonCancellable) { kotlinx.coroutines.delay(200) } // a take-down that does not wait closes the timeline meanwhile
                timelineOpen.complete(line.closed.get() == 0)
            }
        }
        line.restart()
        waitFor("a read that hangs") { line.pages.get() == 2 }
        server.children["site-b"] = listOf("b-eng", "b-hr")
        server.tell()
        waitFor("the other rooms go on") { rooms(chat)["site-b"] == listOf("b-eng", "b-hr") }
        actions(chat).send("a-eng", null, "Concrete at 11:00", "c1")
        waitFor("sent all the same") { line.sent.size == 1 && ChatStore.unsent.isEmpty() }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
        assertTrue("the read ended before its timeline was closed", runBlocking { withTimeout(5_000) { timelineOpen.await() } })
        assertEquals("everything closed", emptyList<String>(), unclosed())
    }

    /** P406: a room whose read never answers gives way to the next room; it is then "not read yet", and read again at the next pass. */
    @Test
    fun p406ARoomThatHangsDoesNotBlockTheOthersReadBack() {
        val server = Server()
        val chat = readChat(server, pageMs = 50)
        val a = timeline(server, "a-eng")
        val b = timeline(server, "b-eng")
        a.page = { kotlinx.coroutines.awaitCancellation() }
        a.restart()
        waitFor("A hangs") { a.pages.get() >= 2 }
        b.page = { chat.shownForTest("b-eng", said("old")); true }
        b.restart()
        waitFor("B is back") { conversations(chat, "b-eng") == setOf("old") && read(chat, "b-eng") == RoomRead.WHOLE }
        waitFor("A could not be read") { read(chat, "a-eng") == RoomRead.NOT_YET }
        a.page = { chat.shownForTest("a-eng", said("old")); true }
        actions(chat).opened("a-eng")
        waitFor("A is back at the next pass") { conversations(chat, "a-eng") == setOf("old") }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: beside an unsent message the library takes the older ones out one by one, without a Clear: read back too, once. */
    @Test
    fun p406OlderMessagesTakenOutOneByOneAreReadBack() {
        val server = Server()
        val chat = readChat(server)
        val line = timeline(server, "a-eng")
        chat.shownForTest("a-eng", said("old"))
        chat.shownForTest("a-eng", Message("txn-1", "Me", true, "Mine", LocalDateTime.of(2026, 12, 27, 9, 5), waiting = true, clientId = "txn-1"))
        line.page = { chat.shownForTest("a-eng", said("old")); true }
        line.restart(TimelineDiff.Remove(0u))
        waitFor("read back") { conversations(chat, "a-eng") == setOf("old", "txn-1") && read(chat, "a-eng") == RoomRead.WHOLE && line.pages.get() == 2 }
        // The person's own unsent message leaves (sent, or deleted): nothing of the server's is missing.
        line.restart(TimelineDiff.Remove(0u))
        waitFor("gone") { conversations(chat, "a-eng") == setOf("old") }
        Thread.sleep(100)
        assertEquals("no read for it, and no endless reading", 2, line.pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a room restarted during each of its reads waits for the next pass; Chat in front, said again after every change, reads once. */
    @Test
    fun p406ComingToTheFrontStartsNoTightLoop() {
        val server = Server()
        val chat = readChat(server, front = false, retryMs = 60_000)
        val line = timeline(server, "a-eng")
        line.page = { line.restart(); true }
        line.restart()
        waitFor("the first read") { line.pages.get() == 2 && read(chat, "a-eng") == RoomRead.NOT_YET }
        chat.front(true)
        waitFor("read once more") { line.pages.get() == 3 && read(chat, "a-eng") == RoomRead.NOT_YET }
        repeat(5) { chat.front(true) }
        Thread.sleep(300)
        assertEquals("no more by itself", 3, line.pages.get())
        actions(chat).opened("a-eng")
        waitFor("once at the next pass") { line.pages.get() == 4 && read(chat, "a-eng") == RoomRead.NOT_YET }
        Thread.sleep(100)
        assertEquals(4, line.pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a restart just after a read ended waits for the next pass too, however many come. */
    @Test
    fun p406ARestartJustAfterAReadStartsNoTightLoop() {
        val server = Server()
        val chat = readChat(server, retryMs = 60_000)
        val line = timeline(server, "a-eng")
        line.restart()
        waitFor("read back") { line.pages.get() == 2 && read(chat, "a-eng") == RoomRead.WHOLE }
        repeat(5) {
            line.restart()
            Thread.sleep(30)
        }
        waitFor("waits") { read(chat, "a-eng") == RoomRead.NOT_YET }
        assertEquals("not read at once", 2, line.pages.get())
        actions(chat).opened("a-eng")
        waitFor("read at the next pass") { line.pages.get() == 3 && read(chat, "a-eng") == RoomRead.WHOLE }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a fresh start whose newest pages hold only answers reads on until a conversation shows. */
    @Test
    fun p406AFreshStartWhoseNewestEventsAreAllAnswersReadsOn() {
        val server = Server()
        server.spaces -= "site-b"
        val made = CompletableDeferred<MatrixChat>()
        freshPage = { line ->
            if (line.pages.get() < 3) false
            else {
                made.await().shownForTest("a-eng", said("old"))
                true
            }
        }
        val chat = chat(server)
        made.complete(chat)
        waitFor("read on") { rooms(chat).size == 1 && conversations(chat, "a-eng") == setOf("old") && read(chat, "a-eng") == RoomRead.WHOLE }
        assertEquals(3, timeline(server, "a-eng").pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a room's very first page without an answer ends too: the rooms are there, said as not read yet. */
    @Test
    fun p406AFirstPageWithoutAnAnswerDoesNotKeepTheRoomsAway() {
        val server = Server()
        freshPage = { kotlinx.coroutines.awaitCancellation() }
        val chat = chat(server, pageMs = 50)
        waitFor("both rooms, not read yet") { chat.spaces().flatMap { it.rooms }.let { r -> r.size == 2 && r.all { it.read == RoomRead.NOT_YET } } }
        freshPage = null
        for (id in listOf("a-eng", "b-eng")) actions(chat).opened(id)
        waitFor("read at the next pass") { chat.spaces().flatMap { it.rooms }.all { it.read == RoomRead.WHOLE } }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: at a fresh start a room whose first page never answers keeps no other room, nor what the phone has of it, off the screen. */
    @Test
    fun p406AFreshStartWithOneRoomThatHangsShowsTheOthers() {
        val server = Server()
        freshPage = { line -> if (line.room == "a-eng") kotlinx.coroutines.awaitCancellation() else true }
        val chat = chat(server)
        waitFor("both rooms") { rooms(chat).size == 2 && server.rooms["b-eng"]?.timelines?.isNotEmpty() == true }
        chat.shownForTest("b-eng", said("old"))
        server.tell()
        waitFor("the other room shows what it has") { conversations(chat, "b-eng") == setOf("old") }
        assertEquals(RoomRead.READING, read(chat, "a-eng"))
        runBlocking { withTimeout(5_000) { chat.close().join() } }
        assertEquals("everything closed", emptyList<String>(), unclosed())
    }

    /** P406: a conversation whose first page never answers stops sending in no room. */
    @Test
    fun p406AConversationThatHangsStopsNoSending() {
        val server = Server()
        val chat = readChat(server)
        freshPage = { kotlinx.coroutines.awaitCancellation() }
        chat.shownForTest("a-eng", said("t1"))
        actions(chat).opened("t1")
        val lines = server.rooms.getValue("a-eng").timelines
        waitFor("a first page that hangs") { lines.size == 2 && lines[1].pages.get() == 1 }
        actions(chat).send("b-eng", null, "Concrete at 11:00", "c1")
        waitFor("sent in the other room") { timeline(server, "b-eng").sent.size == 1 && ChatStore.unsent.isEmpty() }
        actions(chat).send("a-eng", "t1", "Yes", "c2")
        waitFor("and in this conversation") { lines[1].sent.size == 1 && ChatStore.unsent.isEmpty() }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a conversation opened while the rooms are being read is read next, before the rooms that wait. */
    @Test
    fun p406AnOpenedConversationIsReadBeforeTheRoomsThatWait() {
        val server = Server()
        val chat = readChat(server, retryMs = 0)
        val a = timeline(server, "a-eng")
        val b = timeline(server, "b-eng")
        val order = java.util.concurrent.CopyOnWriteArrayList<String>()
        val gate = kotlinx.coroutines.CompletableDeferred<Boolean>()
        freshPage = { order += "conversation"; true }
        a.page = { gate.await() }
        b.page = { order += "room"; true }
        a.restart()
        waitFor("A is being read") { a.pages.get() == 2 }
        b.restart()
        chat.shownForTest("a-eng", said("t1"))
        actions(chat).opened("t1")
        waitFor("the conversation is being made") { server.rooms.getValue("a-eng").timelines.size == 2 }
        // A send waits for the same lock: once it is out, the opened conversation is known.
        actions(chat).send("b-eng", null, "Concrete at 11:00", "c1")
        waitFor("sent") { b.sent.size == 1 && ChatStore.unsent.isEmpty() }
        gate.complete(true)
        waitFor("both read") { order.size == 2 }
        assertEquals(listOf("conversation", "room"), order.toList())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: without a signal an answer in a conversation not opened before is taken; only that conversation is read again at a pass. */
    @Test
    fun p406AnAnswerWithoutASignalInAConversationNotOpenedBeforeIsTaken() {
        val server = Server()
        val chat = readChat(server)
        freshPage = { throw ClientException.Generic("no signal", null) }
        chat.shownForTest("a-eng", said("t1"))
        actions(chat).opened("t1")
        waitFor("not read") { room(chat, "a-eng").failed == setOf("t1") }
        assertEquals("the room itself is read", RoomRead.WHOLE, read(chat, "a-eng"))
        assertEquals("it still shows", setOf("t1"), conversations(chat, "a-eng"))
        val lines = server.rooms.getValue("a-eng").timelines
        assertEquals(SendResult.Waiting("t1"), actions(chat).send("a-eng", "t1", "Yes", "c1"))
        waitFor("taken") { lines[1].sent.size == 1 && ChatStore.unsent.isEmpty() }
        freshPage = null
        actions(chat).opened("t1")
        waitFor("read at the next pass") { room(chat, "a-eng").failed.isEmpty() && lines[1].pages.get() == 2 }
        assertEquals("the room was not asked", 1, lines[0].pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: the library's own restart of a new list, during its first read, is no failure: read again at once. */
    @Test
    fun p406ARestartDuringTheFirstReadIsReadAgainAtOnce() {
        val server = Server()
        freshPage = { line ->
            if (line.pages.get() == 1) line.restart(TimelineDiff.Reset(emptyList()))
            true
        }
        val chat = readChat(server, retryMs = 60_000)
        assertEquals(2, timeline(server, "a-eng").pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a page's messages come after its answer and after other news: until then the room is not "read to its start". */
    @Test
    fun p406ARoomIsReadOnlyOnceItsPagesMessagesAreThere() {
        val server = Server()
        val chat = readChat(server, settleMs = 1_000)
        val line = timeline(server, "a-eng")
        chat.shownForTest("a-eng", said("first"))
        server.tell()
        waitFor("shown") { conversations(chat, "a-eng") == setOf("first") }
        line.page = {
            line.restart(TimelineDiff.PushBack(Item())) // other news
            kotlin.concurrent.thread {
                Thread.sleep(100)
                chat.shownForTest("a-eng", said("old"))
                line.restart(TimelineDiff.PushBack(Item()))
            }
            true
        }
        line.restart()
        waitFor("read") {
            val now = room(chat, "a-eng")
            assertFalse("never empty and read to its start", now.read == RoomRead.WHOLE && now.threads.isEmpty())
            now.read == RoomRead.WHOLE && now.threads.map { it.id } == listOf("old")
        }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: an opened conversation the restarted list does not have is still told, and one deleted at the server is named. */
    @Test
    fun p406AnOpenedConversationIsToldWhileTheListLacksIt() {
        val server = Server()
        val chat = readChat(server)
        val line = timeline(server, "a-eng")
        chat.shownForTest("a-eng", said("t1"))
        actions(chat).opened("t1")
        waitFor("opened") { server.rooms.getValue("a-eng").timelines.size == 2 }
        line.page = { false }
        line.restart()
        waitFor("not in the list, still told") { conversations(chat, "a-eng").isEmpty() && room(chat, "a-eng").open.map { it.id } == listOf("t1") && read(chat, "a-eng") == RoomRead.NOT_YET }
        assertEquals("only gone from the list", emptySet<String>(), room(chat, "a-eng").gone)
        chat.shownForTest("a-eng", said("t1"))
        line.restart(TimelineDiff.Set(0u, Item()))
        waitFor("deleted at the server") { room(chat, "a-eng").gone == setOf("t1") }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: a room the library does not have yet is a failed read: asked for again by itself. */
    @Test
    fun p406ARoomTheLibraryDoesNotHaveYetIsTriedAgain() {
        val server = Server()
        server.unknown += "a-eng"
        val chat = chat(server)
        waitFor("not read yet") { rooms(chat).size == 2 && read(chat, "a-eng") == RoomRead.NOT_YET }
        server.unknown.clear()
        waitFor("read without a word from the library") { read(chat, "a-eng") == RoomRead.WHOLE }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: after a failure the room is "not read yet", never "being read", until the next pass; out of sight nothing is asked. */
    @Test
    fun p406AFailedReadIsNotYetReadAndTriedAgainAtTheNextPass() {
        val server = Server()
        val chat = readChat(server, front = false)
        val line = timeline(server, "a-eng")
        line.page = { throw ClientException.Generic("no signal", null) }
        line.restart()
        waitFor("tried once") { line.pages.get() == 2 && read(chat, "a-eng") == RoomRead.NOT_YET }
        Thread.sleep(150)
        assertEquals("not tried again out of sight", 2, line.pages.get())
        chat.front(true)
        waitFor("tried again in front") { line.pages.get() == 3 && read(chat, "a-eng") == RoomRead.NOT_YET }
        line.page = { chat.shownForTest("a-eng", said("old")); true }
        actions(chat).opened("a-eng")
        waitFor("back") { conversations(chat, "a-eng") == setOf("old") && read(chat, "a-eng") == RoomRead.WHOLE }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: pages of only answers stop at the limit, "not read yet"; the next pass goes on from there on the same timeline, and a room read to its start is asked nothing. */
    @Test
    fun p406TheLimitGoesOnWhereItStopped() {
        val server = Server()
        val chat = readChat(server)
        val line = timeline(server, "a-eng")
        val all = 1 + MatrixChat.PAGES
        line.page = { if (line.pages.get() < all + 2) false else true.also { chat.shownForTest("a-eng", said("old")) } }
        line.restart()
        waitFor("the limit") { line.pages.get() == all && read(chat, "a-eng") == RoomRead.NOT_YET }
        Thread.sleep(100)
        assertEquals("no more until the next pass", all, line.pages.get())
        actions(chat).opened("a-eng")
        waitFor("read on") { conversations(chat, "a-eng") == setOf("old") && read(chat, "a-eng") == RoomRead.WHOLE }
        assertEquals("two pages more, none twice", all + 2, line.pages.get())
        assertEquals("the same timeline", 1, server.rooms.getValue("a-eng").timelines.size)
        actions(chat).opened("a-eng")
        actions(chat).opened("b-eng")
        Thread.sleep(100)
        assertEquals("read to its start: nothing is asked", all + 2, line.pages.get())
        assertEquals(1, timeline(server, "b-eng").pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: restarts during a read are not lost, and never give two reads of one room at once. */
    @Test
    fun p406RestartsDuringAReadAreReadOnceMore() {
        val server = Server()
        val chat = readChat(server)
        val line = timeline(server, "a-eng")
        val gate = CompletableDeferred<Unit>()
        val running = AtomicInteger()
        val most = AtomicInteger()
        line.page = {
            val now = running.incrementAndGet()
            most.updateAndGet { maxOf(it, now) }
            gate.await()
            running.decrementAndGet()
            true
        }
        line.restart()
        waitFor("the first read") { line.pages.get() == 2 }
        line.restart()
        line.restart()
        gate.complete(Unit)
        waitFor("not lost") { line.pages.get() == 2 && read(chat, "a-eng") == RoomRead.NOT_YET }
        actions(chat).opened("a-eng")
        waitFor("read once more") { line.pages.get() == 3 && read(chat, "a-eng") == RoomRead.WHOLE }
        Thread.sleep(100)
        assertEquals("one read for both", 3, line.pages.get())
        assertEquals("never two at once", 1, most.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** P406: an opened conversation is read back the same way. */
    @Test
    fun p406AnOpenedConversationIsReadBackToo() {
        val server = Server()
        val chat = readChat(server)
        chat.shownForTest("a-eng", said("t1"))
        actions(chat).opened("t1")
        val lines = server.rooms.getValue("a-eng").timelines
        waitFor("opened") { lines.size == 2 && lines[1].pages.get() == 1 }
        Thread.sleep(100) // its first read has ended
        lines[1].restart()
        waitFor("read back") { lines[1].pages.get() == 2 }
        assertEquals("the room itself was not asked", 1, lines[0].pages.get())
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    @Test
    fun s1ChatClosedWhileTheClientOpensStartsNoSyncAndClosesTheClient() {
        val server = Server()
        val gate = CompletableDeferred<Unit>()
        val opening = CompletableDeferred<Unit>()
        // Like the library's native open: once begun it ends, a close or not.
        val chat = MatrixChat(open(), { _, _: ClientSessionDelegate ->
            opening.complete(Unit)
            withContext(NonCancellable) { gate.await() }
            FakeClient(server)
        }, retryMs = { 10 }).also { it.front(true) }
        runBlocking { withTimeout(5_000) { opening.await() } }
        val shut = chat.close()
        assertFalse("still opening", shut.isCompleted)
        gate.complete(Unit)
        runBlocking { withTimeout(5_000) { shut.join() } }
        assertEquals("no sync was started", 0, server.started)
        assertEquals(emptyList<String>(), unclosed())
        assertEquals(emptyList<Any>(), chat.spaces())
    }

    @Test
    fun s1TheNextClientOpensOnlyAfterTheLastOneClosed() {
        val server = Server()
        val before = kotlinx.coroutines.Job()
        val chat = chat(server, after = before)
        Thread.sleep(100)
        assertEquals("waits for the client before it", 0, server.started)
        before.complete()
        waitFor("started") { server.started == 1 }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    /** Review B2: B closed while it still waits for A: B's shutting down ends only once A closed the store. */
    @Test
    fun b2AClientClosedWhileWaitingEndsOnlyAfterTheOneBeforeIt() {
        val server = Server()
        val a = kotlinx.coroutines.Job()
        val b = chat(server, after = a)
        val shut = b.close()
        Thread.sleep(100)
        assertFalse("A still holds the store", shut.isCompleted)
        a.complete()
        runBlocking { withTimeout(5_000) { shut.join() } }
        assertEquals(0, server.started)
    }

    /** Review F3: the trouble line goes once a round of reads works again. */
    @Test
    fun f3TheTroubleLineGoesWhenTheReadsWorkAgain() {
        val server = Server()
        var refuse = true
        val chat = MatrixChat(open(), { _, _ ->
            object : Client(NoHandle) {
                val real = FakeClient(server)
                override fun setDelegate(delegate: ClientDelegate?): TaskHandle = Handle()
                override suspend fun restoreSession(session: Session) = Unit
                override suspend fun subscribeToSendQueueUpdates(listener: SendQueueRoomUpdateListener): TaskHandle = Handle()
                override fun syncService(): SyncServiceBuilder = real.syncService()
                override suspend fun spaceService(): SpaceService = if (refuse) throw ClientException.Generic("x", "InvalidCertificate(UnknownIssuer)") else real.spaceService()
                override fun getRoom(roomId: String): LibraryRoom? = real.getRoom(roomId)
                override fun close() = Unit
            }
        }, retryMs = { 10 }).also { it.front(true) }
        waitFor("trouble") { chat.trouble == ChatGate.NOT_SAFE.sentence }
        refuse = false
        waitFor("trouble gone") { chat.trouble == null && rooms(chat).isNotEmpty() }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }

    @Test
    fun s3EverythingMadeIsClosedWhenChatCloses() {
        val server = Server()
        val chat = chat(server)
        waitFor("rooms watched") { server.rooms.values.all { it.timelines.isNotEmpty() } && server.rooms.size == 2 && rooms(chat).size == 2 }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
        assertEquals(1, server.stopped)
        assertEquals("nothing the library handed over stays open", emptyList<String>(), unclosed())
        assertTrue("the sync stopped before the client closed", server.stopped == 1)
    }

    /** A timeline item that is not an event (a date line): only its closing matters. */
    private inner class Item : TimelineItem(NoHandle) {
        val closed = closer("item")

        override fun asEvent(): EventTimelineItem? = null

        override fun close() {
            closed.incrementAndGet()
        }
    }

    @Test
    fun s3EveryTimelineItemIsClosedAlsoOneOutOfRange() {
        val shown = mutableListOf<Message?>(Message("m1", "A", false, "x", LocalDateTime.of(2026, 12, 8, 9, 0)))
        MatrixChat.applied(
            shown,
            listOf(TimelineDiff.Append(listOf(Item(), Item())), TimelineDiff.Set(9u, Item()), TimelineDiff.PushBack(Item()), TimelineDiff.Remove(0u)),
            "@a:chat.example.com",
        )
        assertEquals(listOf<Message?>(null, null, null), shown)
        assertEquals(emptyList<String>(), unclosed())
    }

    /**
     * M2: the library's own error class, shaped as matrix-rust-sdk 26.11.17 makes it (`ClientError::from_err`: the
     * error's display as `msg`, its debug form with the cause chain as `details`): a refused certificate, its dates,
     * and no signal.
     */
    @Test
    fun m2TheLibrarysCertificateRefusalIsReadFromItsOwnError() {
        val url = "https://$chatHost/_matrix/client/v3/sync"
        fun refused(why: String) = ClientException.Generic(
            "error sending request for url ($url)",
            "Reqwest(reqwest::Error { kind: Request, url: \"$url\", source: hyper_util::client::legacy::Error(Connect, Custom { kind: InvalidData, error: InvalidCertificate($why) }) })",
        )
        assertEquals(ChatGate.NOT_SAFE.sentence, ChatConnect.trouble(refused("UnknownIssuer").message))
        assertEquals(ChatGate.NOT_SAFE.sentence, ChatConnect.trouble(refused("NotValidForNameContext { expected: DnsName(\"chat.example.com\"), presented: [] }").message))
        assertEquals(CLOCK_WRONG, ChatConnect.trouble(refused("ExpiredContext { time: UnixTime(1765180800), not_after: UnixTime(1765000000) }").message))
        assertEquals(CLOCK_WRONG, ChatConnect.trouble(refused("NotValidYetContext { time: UnixTime(1765000000), not_before: UnixTime(1765180800) }").message))
        val noSignal = ClientException.Generic(
            "error sending request for url ($url)",
            "Reqwest(reqwest::Error { kind: Request, url: \"$url\", source: hyper_util::client::legacy::Error(Connect, ConnectError(\"dns error\", Custom { kind: Uncategorized, error: \"failed to lookup address information\" })) })",
        )
        assertNull(ChatConnect.trouble(noSignal.message))
        // And a read that fails so reaches the screen's trouble line, without ending the reads.
        val server = Server()
        val chat = MatrixChat(open(), { _, _ ->
            object : Client(NoHandle) {
                override fun setDelegate(delegate: ClientDelegate?): TaskHandle = Handle()
                override suspend fun restoreSession(session: Session) = Unit
                override suspend fun subscribeToSendQueueUpdates(listener: SendQueueRoomUpdateListener): TaskHandle = Handle()
                override fun syncService(): SyncServiceBuilder = FakeClient(server).syncService()
                override suspend fun spaceService(): SpaceService = throw refused("UnknownIssuer")
                override fun close() = Unit
            }
        }, retryMs = { 10 }).also { it.front(true) }
        waitFor("trouble") { chat.trouble == ChatGate.NOT_SAFE.sentence }
        runBlocking { withTimeout(5_000) { chat.close().join() } }
    }
}
