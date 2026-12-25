package com.example.erp.app

import android.content.Context
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.example.erp.core.ChatGate
import com.example.erp.core.ChatReturned
import com.example.erp.core.ChatSession
import com.example.erp.core.ChatSignInConfig
import com.example.erp.core.ChatSignInFailure
import com.example.erp.core.ChatThread
import com.example.erp.core.ChatTrust
import com.example.erp.core.Message
import com.example.erp.core.Room
import com.example.erp.core.RoomKind
import com.example.erp.core.SendResult
import com.example.erp.core.Space
import com.example.erp.core.TaskResult
import java.io.File
import java.time.LocalDateTime
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * The rows of core ChatConnect.kt that need the app's parts (the bundled roots, the safe, the store folder), against a
 * stand-in client (the library's own part: MatrixChatTest). Named by the row.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ChatLinkTest {
    private val appHost = "app.example.com"
    private val signInHost = "chat-signin.example.com"
    private val chatHost = "chat.example.com"
    @get:Rule
    val compose = createAndroidComposeRule<ComponentActivity>()

    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val config = ChatSignInConfig("https://$signInHost", "chat-app-client", "https://$appHost/chat-signed-in")
    private val modules = listOf("cockpit", "chat")
    private val name = "@a:chat.example.com"
    private val session = ChatSession(name, "DEVICE1", "access-1", "refresh-1", "https://$chatHost", null)
    private val now = LocalDateTime.of(2026, 12, 6, 12, 0)

    /** The stand-in client: one room, and what was asked of it. */
    private inner class Stand(val with: ChatOpen) : ChatClient {
        var closed = false

        /** Its shutting down; done at once unless a test holds it. */
        var shutting: kotlinx.coroutines.CompletableJob = kotlinx.coroutines.Job().apply { complete() }
        val pushers = mutableListOf<String?>()

        /** The library telling that something changed. */
        override val changes = kotlinx.coroutines.flow.MutableStateFlow(0L)

        override fun spaces() = if (empty) emptyList() else listOf(
            Space("site-a", "Site A", listOf(Room("r1", "Engineers", RoomKind.DEPARTMENT, member = true, mayPost = true, listOf(ChatThread("t1", listOf(Message("m1", "Engineer", false, "Concrete at 11:00", now.minusMinutes(5)))))))),
        )

        override fun actions(sign: (String, (Boolean, String?) -> Unit) -> Unit) = ChatActions(
            opened = {}, send = { _, _, _, _ -> SendResult.NotSent("stand-in") }, delete = {}, sign = sign, makeTask = { TaskResult.Saved(null, "stand-in") },
        )

        override fun pusher(address: String?): Boolean = pushers.add(address)

        override fun close(): kotlinx.coroutines.Job {
            closed = true
            return shutting
        }
    }

    private val made = mutableListOf<Stand>()
    private val told = java.util.concurrent.CopyOnWriteArrayList<Pair<ChatSession, String?>>()

    private fun link(abis: List<String> = listOf("arm64-v8a"), roots: Map<String, Int> = ChatLink.ROOT_FILES) =
        ChatLink(app, config, connect = { Stand(it).also(made::add) }, abis = abis, rootFiles = roots, random = { ByteArray(32) { 3 } })

    private fun start(link: ChatLink, open: Boolean = true, offlineDue: Boolean = false) = link.start(modules, name, open, offlineDue)

    private fun unlock() = Session.open(ByteArray(32) { 7 })

    /** The chat sign-in as the app does it: the store's key first (S4), the session after the return. */
    private fun signIn(chat: ChatLink, s: ChatSession = session) = chat.storeKey() != null && chat.signedIn(s)

    private val folder get() = ChatStore.dir(app)

    @Before
    fun clean() {
        Safe.wipe(app)
        ChatStore.forget(app)
        ChatStore.tell = { s, a -> told += s to a }
        unlock()
    }

    @After
    fun lock() {
        ChatStore.forget(app)
        ChatStore.tell = realTell
        Session.lock()
    }

    private val realTell = ChatStore.tell

    @Test
    fun c01TheBundledRootsAreExactlyTheFour() {
        val roots = link().roots()
        assertNotNull(roots)
        assertEquals(ChatTrust.ROOTS.values.toList(), roots!!.map(ChatTrust::sha256))
        assertEquals(ChatTrust.ROOTS.keys, ChatLink.ROOT_FILES.keys)
        // Exactly these four files are in res/raw for chat, no fifth.
        val raw = R.raw::class.java.fields.map { it.name }.filter { it.startsWith("chat_root") }.toSet()
        assertEquals(ChatTrust.ROOTS.keys, raw)
        // And the client gets them, in that order.
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        assertEquals(ChatTrust.ROOTS.values.toList(), made.single().with.roots.map(ChatTrust::sha256))
    }

    @Test
    fun c02ARootMissingOrWrongOpensNothing() {
        val missing = ChatLink.ROOT_FILES - "chat_root_isrg_ye"
        val wrong = ChatLink.ROOT_FILES + ("chat_root_isrg_ye" to R.raw.chat_root_isrg_x1)
        for (roots in listOf(missing, wrong)) {
            val chat = link(roots = roots)
            assertNull(chat.roots())
            assertTrue(signIn(chat))
            assertEquals(ChatGate.NOT_SAFE, start(chat))
        }
        assertTrue("nothing opened", made.isEmpty())
    }

    @Test
    fun c05AThirtyTwoBitPhoneOpensNothing() {
        val chat = link(abis = listOf("armeabi-v7a", "armeabi"))
        assertTrue(signIn(chat))
        assertEquals(ChatGate.OLD_PHONE, start(chat))
        assertTrue(made.isEmpty())
    }

    @Test
    fun c06LockedClosesTheClientAndKeepsTheStore() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("sealed by the library")
        Session.lock()
        chat.stop()
        assertTrue(made.single().closed)
        assertEquals(emptyList<Space>(), chat.spaces())
        assertNull(chat.actions { _, _ -> })
        assertEquals("locked: nothing read from the safe", ChatGate.LOCKED, start(chat, open = false))
        assertTrue("the store and what waits in it stay", File(folder, "store.sqlite3").exists())
        unlock()
        assertEquals(ChatGate.RUN, start(chat))
        assertEquals("opened again with the same key", made[0].with.passphrase, made[1].with.passphrase)
    }

    @Test
    fun c07PastTheOfflineHoursShowsNothingAndKeepsWhatWaits() {
        val chat = link()
        assertTrue(signIn(chat))
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("a message waiting to be sent")
        assertEquals(ChatGate.OFFLINE_TOO_LONG, start(chat, offlineDue = true))
        assertTrue(made.isEmpty())
        assertEquals(emptyList<Space>(), chat.spaces())
        assertTrue(File(folder, "store.sqlite3").exists())
        assertEquals(session, ChatSession.parse(Safe(app).get(ChatStore.SESSION)))
    }

    @Test
    fun c09NoHttpsReturnSignsNobodyIn() {
        val privateReturn = ChatLink(app, config.copy(returnLink = "com.example.erp:/chat-signed-in"), connect = { Stand(it) }, abis = listOf("arm64-v8a"))
        assertEquals(ChatGate.NOT_SET_UP, start(privateReturn))
        assertEquals(ChatGate.SIGN_IN, start(link()))
    }

    @Test
    fun c10TheChatServerEndingTheSignInWipesChatOnly() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        File(folder, "store.sqlite3").apply { parentFile!!.mkdirs(); writeText("x") }
        assertTrue(Safe(app).put(Account.TOKENS, "the ERP sign-in"))
        made.single().with.ended()
        assertTrue(made.single().closed)
        assertFalse(folder.exists())
        assertNull(Safe(app).get(ChatStore.SESSION))
        assertNull(Safe(app).get(ChatStore.STORE_KEY))
        assertEquals("the rest of the app is untouched", "the ERP sign-in", Safe(app).get(Account.TOKENS))
        assertEquals(ChatGate.ENDED, start(chat))
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
    }

    @Test
    fun c11ARenewalTheSafeCannotKeepPausesChat() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        val renewed = session.copy(access = "access-2-renewed")
        assertTrue(made.single().with.renewed(renewed))
        assertEquals(renewed, ChatSession.parse(Safe(app).get(ChatStore.SESSION)))
        // The safe takes nothing (here: the key is gone, as when it cannot write): chat pauses.
        Session.lock()
        assertFalse(made.single().with.renewed(session.copy(access = "access-3-never-kept")))
        assertEquals(ChatGate.PAUSED, chat.gate)
        assertTrue(made.single().closed)
        val raw = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).all.values.joinToString()
        assertFalse("never in the clear", "access-3-never-kept" in raw || "access-2-renewed" in raw)
        unlock()
        assertEquals("paused until the app is opened again", ChatGate.PAUSED, start(chat))
        chat.stop()
        assertEquals(ChatGate.RUN, start(chat))
    }

    @Test
    fun c16ADamagedSessionMeansSignInToChatAgain() {
        val chat = link()
        assertTrue(signIn(chat))
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("x")
        assertTrue(Safe(app).put(ChatStore.SESSION, "damaged"))
        assertEquals(ChatGate.SIGN_IN, start(chat))
        assertFalse("a store without a usable session is deleted", folder.exists())
        assertNull(Safe(app).get(ChatStore.STORE_KEY))
    }

    @Test
    fun c19TheWipeTakesEverythingOfChat() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        File(folder, "store.sqlite3").apply { parentFile!!.mkdirs(); writeText("x") }
        Session.lock() // works while locked
        ChatStore.forget(app)
        assertTrue(made.single().closed)
        assertFalse(folder.exists())
        val raw = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).all.keys
        assertFalse(ChatStore.SESSION in raw || ChatStore.STORE_KEY in raw)
        assertTrue("never in a backup", folder.path.startsWith(app.noBackupFilesDir.path))
    }

    @Test
    fun c19TheKeyForgottenTakesChatToo() {
        assertTrue(signIn(link()))
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("x")
        PhoneLock(app).forget()
        assertFalse(folder.exists())
        unlock()
        assertNull(Safe(app).get(ChatStore.SESSION))
    }

    @Test
    fun c20TheStoresKeyIsMadeOnceBeforeTheSignInAndOnlyInTheSafe() {
        File(folder.apply { mkdirs() }, "old.sqlite3").writeText("a store without its key")
        val chat = link()
        assertFalse("S4: no session is kept before the store's key exists", chat.signedIn(session))
        val key = chat.storeKey()
        assertFalse("a folder without its key is deleted first", File(folder, "old.sqlite3").exists())
        assertEquals(43, key?.length)
        assertEquals("the same key for the sign-in's client and later", key, Safe(app).get(ChatStore.STORE_KEY))
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("made by the sign-in's client")
        assertEquals("made once", key, chat.storeKey())
        assertTrue(chat.signedIn(session))
        assertTrue(chat.signedIn(session.copy(access = "access-2")))
        assertTrue("the store the sign-in made stays", File(folder, "store.sqlite3").exists())
        assertEquals(key, Safe(app).get(ChatStore.STORE_KEY))
        val raw = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).all.values.joinToString()
        assertFalse("sealed, never in the clear", key!! in raw)
        assertEquals(ChatGate.RUN, start(chat))
        assertEquals("the client opens the store with that key", key, made.single().with.passphrase)
        // Locked: nothing is kept and nothing deleted.
        ChatStore.close()
        Safe.wipe(app)
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("x")
        Session.lock()
        assertNull(chat.storeKey())
        assertFalse(chat.signedIn(session))
        assertTrue(File(folder, "store.sqlite3").exists())
    }

    /** Review B1: the store's key made for a chat sign-in under way is not damage; the browser's return still signs in. */
    @Test
    fun b1AKeyWithoutASessionIsASignInUnderWayAndStays() {
        val chat = link()
        val key = chat.storeKey()
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("opened by the sign-in's client")
        assertEquals(ChatGate.SIGN_IN, start(chat)) // back from the browser: the app comes in front again
        assertEquals(key, Safe(app).get(ChatStore.STORE_KEY))
        assertTrue(File(folder, "store.sqlite3").exists())
        assertTrue(chat.signedIn(session))
        assertEquals(ChatGate.RUN, start(chat))
        // A session text without its key, or one that does not read, is still damage (C16).
        ChatStore.close()
        Safe(app).remove(ChatStore.STORE_KEY)
        assertEquals(ChatGate.SIGN_IN, start(chat))
        assertNull(Safe(app).get(ChatStore.SESSION))
        assertFalse(folder.exists())
    }

    /** Review B1: a wipe closes the chat sign-in's own client before the folder goes. */
    @Test
    fun b1AWipeClosesTheSignInsClientFirst() {
        val events = mutableListOf<String>()
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("x")
        ChatStore.signingIn { events += if (folder.exists()) "closed, folder still there" else "closed after the folder went" }
        ChatStore.forget(app)
        assertEquals(listOf("closed, folder still there"), events)
        assertFalse(folder.exists())
    }

    /** Review F1: a client made while a wipe came is closed, never held. */
    @Test
    fun f1AClientMadeAcrossAWipeIsNotHeld() {
        val chat = ChatLink(app, config, connect = { open -> Stand(open).also { made += it; ChatStore.forget(app) } }, abis = listOf("arm64-v8a"), random = { ByteArray(32) { 3 } })
        assertTrue(signIn(chat))
        start(chat)
        assertTrue(made.single().closed)
        assertNull(ChatStore.client())
    }

    /** Re-check S-1: a start during a wipe never reads the wiped session; it waits for the wipe to end. */
    @Test
    fun s1AStartDuringAWipeConnectsNothing() {
        val chat = link()
        assertTrue(signIn(chat))
        val inside = java.util.concurrent.CountDownLatch(1)
        val release = java.util.concurrent.CountDownLatch(1)
        // Holds the wipe after its count went up and before the session leaves the safe.
        ChatStore.signingIn(AutoCloseable { inside.countDown(); release.await() })
        val wipe = Thread { ChatStore.forget(app) }.apply { start() }
        assertTrue(inside.await(5, java.util.concurrent.TimeUnit.SECONDS))
        val starting = Thread { start(chat) }.apply { start() }
        Thread.sleep(300)
        release.countDown()
        wipe.join(5_000)
        starting.join(5_000)
        assertTrue("nothing connected", made.isEmpty())
        assertNull(ChatStore.client())
    }

    @Test
    fun l3AFinishedSignInLeavesNothingForAWipeToClose() {
        var closed = 0
        val round = AutoCloseable { closed++ }
        ChatStore.signingIn(round)
        ChatStore.signingDone(round)
        ChatStore.forget(app)
        assertEquals(0, closed)
    }

    @Test
    fun s2TheWipeDeletesTheFolderOnlyOnceTheClientClosedIt() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        val client = made.single()
        client.shutting = kotlinx.coroutines.Job()
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("open in the library")
        ChatStore.forget(app)
        assertTrue(client.closed)
        assertNull("the keys go at once", Safe(app).get(ChatStore.STORE_KEY))
        assertTrue("not deleted under the open store", File(folder, "store.sqlite3").exists())
        assertNull("no new store while the old one shuts", chat.storeKey())
        client.shutting.complete()
        assertFalse("deleted once it closed", folder.exists())
        assertNotNull(chat.storeKey())
    }

    @Test
    fun s1AClientOpenedAgainWaitsForTheOneBeforeIt() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        made.single().shutting = kotlinx.coroutines.Job()
        chat.stop() // locked
        assertEquals(ChatGate.RUN, start(chat))
        assertEquals("told to wait for the last one", made[0].shutting, made[1].with.after)
        made[0].shutting.complete()
        ChatStore.close()
        assertEquals(ChatGate.RUN, start(chat))
        assertNull("nothing to wait for", made[2].with.after)
    }

    @Test
    fun c21ThePusherIsRegisteredWhileChatRuns() {
        val chat = link()
        ChatStore.alertsAt("address-1")
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        assertEquals("registered at start", listOf<String?>("address-1"), made.single().pushers)
        ChatStore.alertsAt("address-2")
        assertEquals("a new address from Google", listOf<String?>("address-1", "address-2"), made.single().pushers)
        // The network is back: this chat is asked again; with chat closed (the lock, a wipe) nobody is.
        ChatStore.registerAgain()
        assertEquals(listOf<String?>("address-1", "address-2", "address-2"), made.single().pushers)
        ChatStore.locked()
        ChatStore.registerAgain()
        assertEquals(3, made.single().pushers.size)
        assertEquals(ChatGate.RUN, start(chat))
        assertEquals(listOf<String?>("address-2"), made.last().pushers)
        // The address is the phone's: whoever signs in to chat next, after a wipe, is registered with it too.
        ChatStore.forget(app)
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        assertEquals(listOf<String?>("address-2"), made.last().pushers)
    }

    private fun until(what: String, check: () -> Boolean) {
        val end = System.currentTimeMillis() + 5_000
        while (!check()) {
            check(System.currentTimeMillis() < end) { "timed out: $what" }
            Thread.sleep(10)
        }
    }

    /** C24, C25: any wipe with the safe open tells the chat server once, with what the safe held; a locked one nothing. */
    @Test
    fun c24AWipeTellsTheChatServerOnceWithTheSessionReadBeforeIt() {
        val chat = link()
        ChatStore.alertsAt("address-1")
        assertTrue(signIn(chat))
        // The call hangs, as without signal: the wipe is done all the same, and the store is gone while it still hangs.
        val hang = java.util.concurrent.CountDownLatch(1)
        ChatStore.tell = { s, a -> hang.await(); told += s to a }
        assertTrue(ChatStore.forget(app))
        assertFalse(folder.exists())
        assertNull(Safe(app).get(ChatStore.SESSION))
        assertTrue(told.isEmpty())
        hang.countDown()
        until("told") { told.isNotEmpty() }
        assertEquals(listOf(session to "address-1"), told.toList())
        // A call that fails with an error of its own harms nothing.
        assertTrue(signIn(chat))
        ChatStore.tell = { _, _ -> error("no signal") }
        assertTrue(ChatStore.forget(app))
        // The chat server ended chat (C10): told too.
        told.clear()
        ChatStore.tell = { s, a -> told += s to a }
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        made.last().with.ended()
        until("told at the ending") { told.isNotEmpty() }
        // Nothing signed in to chat, or the app locked: nothing to tell with.
        told.clear()
        ChatStore.forget(app)
        assertTrue(signIn(chat))
        Session.lock()
        assertTrue(ChatStore.forget(app))
        Thread.sleep(200)
        assertTrue(told.isEmpty())
    }

    /**
     * C24: the lock holds the key's lock and then takes the chat store's; a wipe that held the store's while it waited for
     * the key's would stop both for good, with the lock on the main thread.
     */
    @Test
    fun c24AWipeWaitingForTheSafeNeverHoldsTheChatStore() {
        for ((what, wipe) in listOf<Pair<String, () -> Unit>>("goodbye" to { ChatStore.goodbye(app) }, "forget" to { ChatStore.forget(app) })) {
            assertTrue(signIn(link()))
            val held = java.util.concurrent.CountDownLatch(1)
            val go = java.util.concurrent.CountDownLatch(1)
            kotlin.concurrent.thread(isDaemon = true) { synchronized(Session) { held.countDown(); go.await() } }
            held.await()
            val wiping = kotlin.concurrent.thread(isDaemon = true) { wipe() }
            try {
                until("$what waits for the key") { wiping.stackTrace.any { it.methodName == "withKey" } }
                val other = kotlin.concurrent.thread(isDaemon = true) { ChatStore.client() }
                other.join(2_000)
                assertFalse("$what holds the chat store meanwhile", other.isAlive)
            } finally {
                go.countDown()
            }
            wiping.join(5_000)
            assertFalse(what, wiping.isAlive)
        }
        assertNull(Safe(app).get(ChatStore.SESSION))
    }

    /** C19: the wipe of chat is done, and said to be done, also when its alert could not be taken away. */
    @Test
    fun c19AnAlertThatCannotBeRemovedStopsNothing() {
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString("wrapped", "x").commit()
        try {
            assertTrue(signIn(link()))
            folder.mkdirs()
            var asked = 0
            val broken = object : android.content.ContextWrapper(app) {
                override fun getSharedPreferences(name: String, mode: Int) = if (name == "alerts") { asked++; error("broken") } else super.getSharedPreferences(name, mode)
            }
            assertTrue(ChatStore.forget(broken))
            assertEquals("the alert was tried", 1, asked)
            assertFalse(folder.exists())
            assertNull(Safe(app).get(ChatStore.SESSION))
        } finally {
            app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
        }
    }

    /** C24: on the wire: the pusher's removal with the session's token at the chat server, then the sign-in's revoke. */
    @Test
    fun c24TheRemovalAndTheRevokeAsTheyGoOut() {
        val asked = java.util.concurrent.CopyOnWriteArrayList<String>()
        java.net.ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1")).use { socket ->
            val worker = kotlin.concurrent.thread {
                runCatching {
                    while (true) socket.accept().use { c ->
                        val input = c.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                        val head = generateSequence { input.readLine()?.takeIf { it.isNotEmpty() } }.toList()
                        val length = head.first { it.startsWith("Content-Length:", true) }.substringAfter(":").trim().toInt()
                        val body = String(CharArray(length).also { var n = 0; while (n < length) n += input.read(it, n, length - n) })
                        asked += head.first() + "|" + head.firstOrNull { it.startsWith("Authorization:") } + "|" + body
                        // The first answer is a refusal: the second call goes out all the same.
                        c.getOutputStream().apply { write("HTTP/1.1 401 No\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}".toByteArray()); flush() }
                    }
                }
            }
            val base = "http" + "://127.0.0.1:" + socket.localPort
            tellChat(session.copy(homeserver = "$base/"), "address-1", app = "com.example.app", issuer = "$base/", client = "chat-app-client")
            assertEquals(2, asked.size)
            assertTrue(asked[0], asked[0].startsWith("POST /_matrix/client/v3/pushers/set HTTP/1.1|Authorization: Bearer access-1|"))
            val body = org.json.JSONObject(asked[0].substringAfterLast("|"))
            assertEquals(setOf("app_id", "pushkey", "kind"), body.keys().asSequence().toSet())
            assertTrue(body.isNull("kind"))
            assertEquals("address-1", body.getString("pushkey"))
            assertEquals("POST /oauth2/revoke HTTP/1.1|null|token=refresh-1&client_id=chat-app-client", asked[1])
            // A build without the values, or no address: the pusher is not asked about.
            asked.clear()
            tellChat(session.copy(homeserver = base), "address-1", app = "", issuer = "", client = "")
            tellChat(session.copy(homeserver = base), null, app = "com.example.app", issuer = "", client = "")
            assertTrue(asked.isEmpty())
            socket.close()
            worker.join(3_000)
        }
    }

    /** P73: a tapped alert's room opens once chat has read its rooms; one chat does not know leaves the list. */
    @Test
    fun p73TheTappedRoomWaitsForTheRooms() {
        var opened = 0
        val chat = link()
        assertTrue(signIn(chat))
        val asked = androidx.compose.runtime.mutableStateOf<String?>("r1")
        empty = true
        compose.setContent {
            ServerChatScreen(
                ChatHere(chat, 0, start = { start(chat) }, open = { true }),
                sign = { _, done -> done(true, null) }, settings = com.example.erp.core.AppSettings.DEFAULTS, asked = asked.value, onOpened = { opened++; asked.value = null },
            )
        }
        compose.waitUntil(5_000) { made.isNotEmpty() }
        compose.waitForIdle()
        assertEquals("kept while chat has no rooms yet", 0, opened)
        empty = false
        made.single().changes.value++
        compose.waitUntil(5_000) { opened == 1 }
        assertTrue("in the room", shows("Engineers"))
        assertTrue(shows("Concrete at 11:00"))
        compose.runOnIdle { asked.value = "!unknown" }
        compose.waitForIdle()
        assertEquals("asked once, then let go", 2, opened)
        assertTrue("where the person was", shows("Concrete at 11:00"))
    }

    /** P73: what a tapped chat alert asked for is Chat's alone: it never comes out in Inbox, nor later in Chat. */
    @Test
    fun p73TheTappedRoomIsForgottenWhenChatIsLeft() {
        val chat = link()
        assertTrue(signIn(chat))
        empty = true
        val here = ChatHere(chat, 0, start = { start(chat) }, open = { true })
        val wish = androidx.compose.runtime.mutableStateOf<InboxJump?>(InboxJump("payment")) // Inbox's stand-in knows this one
        compose.setContent {
            ErpTheme(com.example.erp.core.Palettes.LIGHT) {
                AppFrame(
                    FrameState(com.example.erp.core.Palettes.LIGHT, testBuild = true, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f, settings = STAND_IN_SETTINGS.settings, chat = here),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                    goTo = wish.value?.let { Place.CHAT }, goItem = wish.value, onWent = { wish.value = null },
                )
            }
        }
        fun place(place: Place) {
            compose.onNode(androidx.compose.ui.test.hasText(place.label) and androidx.compose.ui.test.isSelectable()).performClick()
            compose.waitForIdle()
        }
        compose.waitUntil(5_000) { made.isNotEmpty() }
        compose.waitForIdle()
        place(Place.INBOX)
        assertFalse("not opened in Inbox", shows("I have looked at everything above"))
        assertTrue("Inbox's own list", shows("Payment to a supplier"))
        compose.runOnIdle { wish.value = InboxJump("r1") }
        compose.waitForIdle()
        place(Place.INBOX)
        empty = false
        made.single().changes.value++
        place(Place.CHAT)
        assertFalse("left: not opened later either", shows("Concrete at 11:00"))
        compose.runOnIdle { wish.value = InboxJump("r1") }
        compose.waitUntil(5_000) { shows("Concrete at 11:00") }
    }

    /**
     * P387: the phone test's release is no test build, yet it shows the real Chat and Mail as soon as the activity hands
     * them in, each at its own sign-in; without them neither is there, and no stand-in stands in.
     */
    @Test
    fun p387ANumberedReleaseShowsTheRealChatAndMailAndNeverAStandIn() {
        val chat = link()
        val box = MailLink(app, com.example.erp.core.MailSignInConfig("https://$signInHost", "office-mail", appHost, "/mail-signed-in", "https://$appHost/jmap"), HttpTransport("https://$appHost", signIn = "https://$signInHost"), running = { 1_000L }, user = { "pm@example.com" })
        val chatHere = ChatHere(chat, 0, start = { start(chat) }, open = { true })
        val mailHere = MailHere(box, 0, gate = { box.gate(listOf("mail"), hasMailbox = true, open = Session.isOpen, offlineDue = false) }, mailboxes = listOf("office@example.com"), open = { true })
        val real = androidx.compose.runtime.mutableStateOf(false)
        val screens = androidx.compose.runtime.mutableStateOf<Set<com.example.erp.core.Screen>?>(null)
        val wish = androidx.compose.runtime.mutableStateOf<Pair<Place, Tool?>?>(null)
        compose.setContent {
            ErpTheme(com.example.erp.core.Palettes.LIGHT) {
                AppFrame(
                    FrameState(
                        com.example.erp.core.Palettes.LIGHT, testBuild = false, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f,
                        screens = screens.value, chat = chatHere.takeIf { real.value }, mail = mailHere.takeIf { real.value },
                    ),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                    goTo = wish.value?.first, goTool = wish.value?.second, onWent = { wish.value = null },
                )
            }
        }
        fun inBar(place: Place) = compose.onAllNodes(androidx.compose.ui.test.hasText(place.label) and androidx.compose.ui.test.isSelectable()).fetchSemanticsNodes().size
        fun ask(place: Place, tool: Tool? = null) {
            compose.runOnIdle { wish.value = place to tool }
            compose.waitForIdle()
        }
        // A production release: the activity hands in neither.
        assertEquals(0, inBar(Place.CHAT))
        assertFalse(shows(Tool.MAIL.title))
        ask(Place.CHAT)
        assertTrue(shows(NOT_IN_THIS_VERSION))
        compose.onNodeWithText("OK").performClick()
        // The phone test's release: both are there, real, at their own sign-in.
        compose.runOnIdle { real.value = true }
        compose.waitForIdle()
        assertEquals(1, inBar(Place.CHAT))
        assertTrue("the row under More", shows(Tool.MAIL.text))
        ask(Place.CHAT)
        compose.waitUntil(5_000) { shows(SIGN_IN_TO_CHAT) }
        ask(Place.MORE, Tool.MAIL)
        compose.waitUntil(5_000) { shows(SIGN_IN_TO_MAIL) }
        assertFalse("no stand-in", shows(MADE_UP))
        assertFalse("no group of the test builds", shows(Group.TEST.title))
        // Without a mailbox, or with chat switched off: not for this person, never an empty page.
        compose.runOnIdle { screens.value = com.example.erp.core.Access.PHONE_ONLY }
        compose.waitForIdle()
        assertEquals(0, inBar(Place.CHAT))
        ask(Place.MORE, Tool.MAIL)
        assertTrue(shows(NOT_FOR_YOU))
        assertFalse(shows(SIGN_IN_TO_MAIL))
    }

    /** The stand-in has read no rooms yet. */
    private var empty = false

    private val roundAddress get() = "https://$signInHost/authorize?response_type=code&client_id=chat-app-client&redirect_uri=" +
        java.net.URLEncoder.encode(config.returnLink, "UTF-8") + "&state=state-1&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM&code_challenge_method=S256"

    /** The library's half of a sign-in, as the stand-in: [address] made, [session] given back (or [fails]), its closings counted. */
    private inner class Round(val address: String, val fails: Boolean = false) : ChatSignInRound {
        @Volatile var closed = 0

        override suspend fun address() = address

        override suspend fun finish(link: String) = if (fails) throw IllegalStateException("refused") else session

        override fun close() {
            closed++
        }
    }

    private fun roundLink(round: Round) =
        ChatLink(app, config, connect = { Stand(it).also(made::add) }, round = { _, _, _ -> round }, abis = listOf("arm64-v8a"), random = { ByteArray(32) { 3 } })

    private fun waited(run: (() -> Unit) -> Unit) {
        val done = java.util.concurrent.CountDownLatch(1)
        run { done.countDown() }
        assertTrue(done.await(5, java.util.concurrent.TimeUnit.SECONDS))
    }

    /** P1b wiring: the round's address goes to the browser once believed; its return signs in, and chat runs. */
    @Test
    fun p1bASignInRoundOpensItsAddressAndItsReturnSignsIn() {
        val round = Round(roundAddress)
        val chat = roundLink(round)
        val opened = mutableListOf<String>()
        waited { done -> chat.signIn({ 1_000L }, { opened += it; true }, done) }
        assertEquals(listOf(roundAddress), opened)
        assertNull(chat.signInNote)
        waited { done -> chat.returned(config.returnLink + "?code=code-1&state=state-1", 2_000, done) }
        assertNull(chat.signInNote)
        assertTrue("the round ended once used", round.closed > 0)
        assertEquals(ChatGate.RUN, start(chat))
    }

    @Test
    fun p1bAnAddressNotBelievedOrNoBrowserOpensNothingAndEndsTheRound() {
        val bad = Round(roundAddress.replace("S256", "plain"))
        val opened = mutableListOf<String>()
        val first = roundLink(bad)
        waited { done -> first.signIn({ 1_000L }, { opened += it; true }, done) }
        assertTrue(opened.isEmpty())
        assertEquals(ChatSignInFailure.BAD_ADDRESS.sentence, first.signInNote)
        assertTrue(bad.closed > 0)
        val good = Round(roundAddress)
        val chat = roundLink(good)
        waited { done -> chat.signIn({ 1_000L }, { false }, done) }
        assertEquals(ChatLink.NO_BROWSER_FOR_CHAT, chat.signInNote)
        assertTrue("no attempt waits for a return", good.closed > 0)
        assertEquals(ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED), ChatAttempt.returned(config.returnLink + "?code=code-1&state=state-1", 2_000, config))
    }

    private val roundReturn get() = config.returnLink + "?code=code-1&state=state-1"

    /** Review SF1: a return while locked is not used; the round is closed and nothing is kept. */
    @Test
    fun sf1AReturnWhileLockedIsNotUsed() {
        val round = Round(roundAddress)
        val chat = roundLink(round)
        assertNotNull(chat.storeKey())
        Session.lock()
        assertEquals(roundAddress, ChatAttempt.begin(roundAddress, 1_000, config, round))
        waited { done -> chat.returned(roundReturn, 2_000, done) }
        assertEquals(ChatLink.NOT_KEPT, chat.signInNote)
        assertTrue(round.closed > 0)
        unlock()
        assertNull("no session kept", Safe(app).get(ChatStore.SESSION))
    }

    /** Review SF1: a finish whose session was not kept wipes chat, so the next try starts on a clean store. */
    @Test
    fun sf1ASignInNotKeptLeavesACleanStore() {
        val round = Round(roundAddress, fails = true)
        val chat = roundLink(round)
        waited { done -> chat.signIn({ 1_000L }, { true }, done) }
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("half made")
        waited { done -> chat.returned(roundReturn, 2_000, done) }
        assertEquals(ChatSignInFailure.PAGE_PROBLEM.sentence, chat.signInNote)
        assertNull("the store's key gone", Safe(app).get(ChatStore.STORE_KEY))
        assertFalse("the folder gone", folder.exists())
    }

    /** Review SF1: the lock closes chat's client and a chat sign-in under way; its return is then not expected. */
    @Test
    fun sf1TheLockClosesChatAndTheSignInUnderWay() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        val closedOn = java.util.concurrent.LinkedBlockingQueue<Thread>()
        val round = Round(roundAddress)
        ChatStore.signingIn(AutoCloseable { closedOn += Thread.currentThread() })
        ChatAttempt.begin(roundAddress, 1_000, config, round)
        Session.lock()
        assertTrue("the client closed", made.single().closed)
        assertNull(ChatStore.client())
        // The sign-in's client is closed off the thread that locked (no native close on the lock path).
        val on = closedOn.poll(5, java.util.concurrent.TimeUnit.SECONDS)
        assertNotNull("the sign-in's client closed", on)
        assertTrue("not on the locking thread", on !== Thread.currentThread())
        val until = System.currentTimeMillis() + 5_000
        while (round.closed == 0 && System.currentTimeMillis() < until) Thread.sleep(10)
        assertEquals("the attempt's round closed once", 1, round.closed)
        assertEquals(ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED), ChatAttempt.returned(roundReturn, 2_000, config))
    }

    /** Review SF4: a wipe right after a lock waits for the lock's closing of the sign-in's client before deleting the folder. */
    @Test
    fun sf4AWipeRightAfterALockWaitsForTheSignInsClientToClose() {
        val release = java.util.concurrent.CountDownLatch(1)
        ChatStore.signingIn(AutoCloseable { release.await() })
        Session.lock()
        unlock()
        File(folder.apply { mkdirs() }, "store.sqlite3").writeText("open in the library")
        ChatStore.forget(app)
        assertTrue("not deleted under the open client", File(folder, "store.sqlite3").exists())
        release.countDown()
        val until = System.currentTimeMillis() + 5_000
        while (folder.exists() && System.currentTimeMillis() < until) Thread.sleep(10)
        assertFalse("deleted once it closed", folder.exists())
    }

    /** Review SF3: a second tap closes the first attempt's client before a second one opens the store. */
    @Test
    fun sf3ASecondTapClosesTheFirstRound() {
        val first = Round(roundAddress)
        val second = Round(roundAddress)
        val rounds = mutableListOf(first, second)
        val chat = ChatLink(app, config, connect = { Stand(it).also(made::add) }, round = { _, _, _ -> rounds.removeAt(0) }, abis = listOf("arm64-v8a"), random = { ByteArray(32) { 3 } })
        waited { done -> chat.signIn({ 1_000L }, { true }, done) }
        assertEquals(0, first.closed)
        waited { done -> chat.signIn({ 1_100L }, { true }, done) }
        assertTrue("the first round closed", first.closed > 0)
        assertEquals(0, second.closed)
    }

    private fun showChat(chat: ChatLink, open: () -> Boolean = { Session.isOpen }, offline: () -> Boolean = { false }, hiddenIn: () -> Long = { Long.MAX_VALUE }) = compose.setContent {
        ServerChatScreen(
            ChatHere(chat, 0, start = { chat.start(modules, name, open(), offline()) }, open = { true }, hiddenIn = hiddenIn),
            sign = { _, done -> done(true, null) }, settings = com.example.erp.core.AppSettings.DEFAULTS, asked = null, onOpened = {},
        )
    }

    private fun shows(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()

    /** Review SF2: the server ending chat redraws the place to its sentence and the sign-in, with nothing of chat left. */
    @Test
    fun sf2AnEndingByTheServerRedrawsAtOnce() {
        val chat = link()
        assertTrue(signIn(chat))
        showChat(chat)
        compose.waitUntil(5_000) { shows("Site A") }
        made.single().with.ended()
        compose.waitForIdle()
        assertTrue(shows(ChatGate.ENDED.sentence!!))
        assertTrue(shows(SIGN_IN_TO_CHAT))
        assertFalse(shows("Site A"))
    }

    /** Review SF2: a renewal the safe could not keep pauses chat, and the place says so at once. */
    @Test
    fun sf2APauseRedrawsAtOnce() {
        val chat = link()
        assertTrue(signIn(chat))
        // The app stays open for chat's start; the safe is made unable to keep the renewal by locking it.
        showChat(chat, open = { true })
        compose.waitUntil(5_000) { shows("Site A") }
        Session.lock()
        assertFalse(made.single().with.renewed(session))
        compose.waitForIdle()
        assertTrue(shows(ChatGate.PAUSED.sentence!!))
        assertFalse(shows("Site A"))
    }

    /** Review SF2, rule 7: past the offline limit the next change hides chat and says why. */
    @Test
    fun sf2PastTheOfflineLimitNothingOfChatStays() {
        val chat = link()
        assertTrue(signIn(chat))
        var offline = false
        showChat(chat, offline = { offline })
        compose.waitUntil(5_000) { shows("Site A") }
        offline = true
        made.single().changes.value++
        compose.waitUntil(5_000) { shows(ChatGate.OFFLINE_TOO_LONG.sentence!!) }
        assertFalse(shows("Site A"))
    }

    /** b78 (review, rule 7): when the offline hours end while Chat is shown, with no word from the library, it hides then, not a minute later. */
    @Test
    fun theOfflineLimitHidesChatAtItsMoment() {
        val chat = link()
        assertTrue(signIn(chat))
        // As the account: the limit ends 5 seconds after it is first asked for once chat is seen, by the clock the page waits
        // on; once it has, there is nothing more to wait for. The question also comes back from an IO thread, so it counts
        // from its own moment.
        val seen = java.util.concurrent.atomic.AtomicBoolean()
        val ends = java.util.concurrent.atomic.AtomicLong(Long.MAX_VALUE)
        showChat(chat, offline = { compose.mainClock.currentTime >= ends.get() }, hiddenIn = {
            val now = compose.mainClock.currentTime
            if (seen.get()) ends.compareAndSet(Long.MAX_VALUE, now + 5_000)
            if (!seen.get() || now >= ends.get()) Long.MAX_VALUE else ends.get() - now
        })
        compose.waitUntil(5_000) { shows("Site A") }
        seen.set(true)
        made.single().changes.value++ // the page asks again
        hiddenSoonAfter(ends)
    }

    /** Chat goes soon after [ends] on the page's clock, not at its next look a minute later, and never before. The 30 seconds are room for a slow computer. */
    private fun hiddenSoonAfter(ends: java.util.concurrent.atomic.AtomicLong) {
        compose.waitUntil(30_000) {
            compose.mainClock.advanceTimeBy(50)
            shows(ChatGate.OFFLINE_TOO_LONG.sentence!!)
        }
        val late = compose.mainClock.currentTime - ends.get()
        assertTrue("hidden $late ms after the limit", late in 0..30_000)
        assertFalse(shows("Site A"))
    }

    /**
     * The limit ends just while the page asks how long until then, so the answer is already "nothing to wait for" (the
     * owner, 23 Dec 2026): before the gate's look, which then says so, or right after it ([afterTheGate]).
     */
    private fun theLimitEndsWhileItIsAskedFor(afterTheGate: Boolean) {
        val chat = link()
        assertTrue(signIn(chat))
        val seen = java.util.concurrent.atomic.AtomicBoolean()
        val gated = java.util.concurrent.atomic.AtomicBoolean()
        val ends = java.util.concurrent.atomic.AtomicLong(Long.MAX_VALUE)
        showChat(chat, offline = { gated.set(seen.get()); compose.mainClock.currentTime >= ends.get() }, hiddenIn = {
            val now = compose.mainClock.currentTime
            when {
                !seen.get() || now >= ends.get() -> Long.MAX_VALUE
                afterTheGate && !gated.get() -> 200 // nearly there
                else -> { ends.set(now); Long.MAX_VALUE }
            }
        })
        compose.waitUntil(5_000) { shows("Site A") }
        seen.set(true)
        made.single().changes.value++ // the page asks again
        hiddenSoonAfter(ends)
    }

    @Test
    fun chatIsHiddenAtOnceWhenTheLimitEndsWhileItIsAskedFor() = theLimitEndsWhileItIsAskedFor(afterTheGate = false)

    @Test
    fun chatIsHiddenAtOnceWhenTheLimitEndsRightAfterTheGate() = theLimitEndsWhileItIsAskedFor(afterTheGate = true)

    /**
     * Chat shown and waiting its minute, then another app in front and back again, with the page's clock standing still (as
     * while the phone sleeps); [away] is what happened meanwhile. One frame after the return the result can be read.
     */
    private fun backInFront(offline: () -> Boolean, hiddenIn: () -> Long, away: () -> Unit) {
        val chat = link()
        assertTrue(signIn(chat))
        val asked = java.util.concurrent.atomic.AtomicInteger()
        showChat(chat, offline = offline, hiddenIn = { hiddenIn().also { asked.incrementAndGet() } })
        compose.waitUntil(5_000) { shows("Site A") && asked.get() >= 2 }
        compose.waitForIdle()
        compose.mainClock.autoAdvance = false
        val before = compose.mainClock.currentTime
        compose.activityRule.scenario.moveToState(androidx.lifecycle.Lifecycle.State.CREATED)
        away()
        compose.activityRule.scenario.moveToState(androidx.lifecycle.Lifecycle.State.RESUMED)
        compose.mainClock.advanceTimeByFrame()
        assertTrue("the page's clock stood still", compose.mainClock.currentTime - before < 100)
    }

    /** The owner, 24 Dec 2026: the limit ended while the phone slept with Chat open: hidden at the return, before the page's own wait is over. */
    @Test
    fun chatIsHiddenAtTheReturnWhenTheLimitEndedMeanwhile() {
        val ended = java.util.concurrent.atomic.AtomicBoolean()
        backInFront(offline = ended::get, hiddenIn = { if (ended.get()) Long.MAX_VALUE else 600_000 }) { ended.set(true) }
        assertTrue(shows(ChatGate.OFFLINE_TOO_LONG.sentence!!))
        assertFalse(shows("Site A"))
        assertTrue("the store is closed", made.single().closed)
    }

    @Test
    fun aReturnBeforeTheLimitLeavesChatAsItWas() {
        backInFront(offline = { false }, hiddenIn = { 600_000 }) {}
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        assertTrue(shows("Site A"))
        assertFalse("the same client", made.single().closed)
    }

    /** The wait goes on where it stood when the phone fell asleep, so it is measured again at the return. */
    @Test
    fun chatIsHiddenAtTheLimitThatEndsSoonAfterTheReturn() {
        val ends = java.util.concurrent.atomic.AtomicLong(Long.MAX_VALUE)
        backInFront(
            offline = { compose.mainClock.currentTime >= ends.get() },
            hiddenIn = { if (compose.mainClock.currentTime >= ends.get()) Long.MAX_VALUE else ends.get() - compose.mainClock.currentTime },
        ) { ends.set(compose.mainClock.currentTime + 5_000) }
        assertTrue("not yet", shows("Site A"))
        hiddenSoonAfter(ends)
    }

    /** The owner and the MD, 24 Dec 2026: with the offline sentence shown, Chat looks again after each recovery pass, long before its own minute. */
    @Test
    fun chatHiddenByTheLimitLooksAgainAtAPass() {
        val chat = link()
        assertTrue(signIn(chat))
        val hidden = java.util.concurrent.atomic.AtomicBoolean(true)
        Recover.reset()
        try {
            showChat(chat, offline = hidden::get)
            compose.waitUntil(5_000) { shows(ChatGate.OFFLINE_TOO_LONG.sentence!!) }
            passNow()
            compose.waitForIdle()
            assertTrue("still past the hours", shows(ChatGate.OFFLINE_TOO_LONG.sentence!!))
            hidden.set(false)
            val before = compose.mainClock.currentTime
            passNow()
            compose.waitUntil(5_000) { shows("Site A") }
            assertTrue("not its own minute", compose.mainClock.currentTime - before < 30_000)
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    /** The owner, C2: the return on `/chat-signed-in` is chat's alone, and only this phone's own attempt's, once. */
    @Test
    fun c13TheChatReturnIsBelievedOnlyForThisPhonesOwnAttempt() {
        val good = config.returnLink + "?code=code-1&state=state-1"
        assertTrue(ChatAttempt.isChatReturn(good, config))
        assertFalse("the ERP's return is not chat's", ChatAttempt.isChatReturn("https://$appHost/signed-in?code=c&state=s", config))
        assertFalse(ChatAttempt.isChatReturn("com.example.erp:/chat-signed-in?code=c&state=s", config))
        assertEquals(ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED), ChatAttempt.returned(good, 2_000, config))
        val address = "https://$signInHost/authorize?response_type=code&client_id=chat-app-client&redirect_uri=" +
            java.net.URLEncoder.encode(config.returnLink, "UTF-8") + "&state=state-1&code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM&code_challenge_method=S256"
        assertEquals(address, ChatAttempt.begin(address, 1_000, config))
        assertEquals("a wrong link leaves the attempt", ChatReturned.Refused(ChatSignInFailure.WRONG_LINK), ChatAttempt.returned(config.returnLink + "?code=c&state=state-2", 1_500, config))
        assertEquals(ChatReturned.Use(good), ChatAttempt.returned(good, 2_000, config))
        assertEquals("used once", ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED), ChatAttempt.returned(good, 2_100, config))
        assertNull("an address the rules do not believe is not opened", ChatAttempt.begin(address.replace("S256", "plain"), 3_000, config))
        assertEquals(ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED), ChatAttempt.returned(good, 3_100, config))
        // A wipe ends an attempt in progress.
        ChatAttempt.begin(address, 4_000, config)
        ChatStore.forget(app)
        assertEquals(ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED), ChatAttempt.returned(good, 4_100, config))
    }

    @Test
    fun theLinkFeedsTheChatScreen() {
        val chat = link()
        assertTrue(signIn(chat))
        assertEquals(ChatGate.RUN, start(chat))
        val actions = chat.actions { _, _ -> }!!
        compose.setContent { ChatScreen(chat.spaces(), now, online = true, manager = false, people = emptyMap(), actions = actions) }
        compose.onNodeWithText("Site A").assertExists()
    }
}
