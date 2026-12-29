package com.example.erp.app

import com.example.erp.core.Cockpit
import com.example.erp.core.HrRead
import com.example.erp.core.OfflineCopies
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.Tasks
import com.example.erp.core.Transport
import java.util.concurrent.CopyOnWriteArrayList
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** The app's store of the copies (core OfflineCopies OC rows) against a pretend server: sealed, per user, capped, wiped. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class KeptCopiesTest {
    private val app: android.content.Context get() = RuntimeEnvironment.getApplication()

    @Volatile
    private var connected = true

    @Volatile
    private var who: String? = "ravi@example.com"

    @Volatile
    private var signIn = 1

    @Volatile
    private var hidden = false

    /** The account may use the app ([Account.signedIn]). */
    @Volatile
    private var allowed = true

    private var mine: Reply = Reply.Answer(200, fields = mapOf("ok" to "true", "today" to "2026-12-06", "server_now" to "2026-12-06 10:42:00"))
    private val calls = CopyOnWriteArrayList<String>()

    private val server = Transport { method, _, _ ->
        calls += method
        if (!connected) Reply.NoConnection("no route") else when (method) {
            Tasks.MINE -> mine
            HrRead.LIST -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "SS-1", "net_pay": 45000.5}]"""))
            Cockpit.GET_RESULT -> Reply.Answer(200, fields = mapOf("value" to figure))
            Requests.STATUS -> Reply.Answer(200, fields = mapOf("state" to "done"))
            else -> Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        }
    }

    /** What ERPNext answers for a Cockpit figure. */
    @Volatile
    private var figure = AMOUNT

    @Volatile
    private var clock = AS_OF

    private val store by lazy { KeptCopies(app, { who }, { signIn }, { allowed }, { hidden }, { clock }) }
    private val reader by lazy { store.around(server) }

    private fun read(method: String = Tasks.MINE, args: Map<String, String?> = emptyMap(), good: Boolean = true): KeptRead<Reply> =
        runBlocking { OfflineReads.read({ _: Reply -> good }) { reader.call(method, args, "t") } }

    private fun prefs() = app.getSharedPreferences(Safe.COPIES, android.content.Context.MODE_PRIVATE)

    @Before
    fun open() {
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
    }

    @After
    fun close() {
        Session.lock()
        Safe.wipe(app)
    }

    @Test
    fun oc1_oc3_aGoodReadIsKeptSealedAndShownWithoutAConnectionWithItsTime() {
        assertNull(read().asOf)
        connected = false
        val offline = read()
        assertEquals(AS_OF, offline.asOf)
        assertEquals("2026-12-06", (offline.value as Reply.Answer).fields["today"])
        // OC11: never the server's clock.
        assertFalse("server_now" in offline.value.fields)
        // Sealed: the file names nobody, holds nothing readable, and opens only with the data key.
        val raw = prefs().all.toString()
        // Only words with a character that Base64 has not: a short one ("ravi") may stand in sealed text by chance.
        assertFalse(raw, raw.contains("2026-12-06") || raw.contains("ravi@") || raw.contains("\"today\""))
        Session.lock()
        Session.open(ByteArray(32) { 8 })
        assertNull(read().asOf)
    }

    @Test
    fun oc2_anUnreadableOrPartReadIsNotKept() {
        assertNull(read(good = false).asOf)
        connected = false
        assertTrue(read().value is Reply.NoConnection)
        // A refusal is never kept either.
        connected = true
        assertTrue(read(Tasks.BOARD).value is Reply.Answer)
        connected = false
        assertTrue(read(Tasks.BOARD).value is Reply.NoConnection)
    }

    @Test
    fun oc2_outsideAScreensReadNothingIsKeptOrShown() {
        reader.call(Tasks.MINE, emptyMap(), "t")
        connected = false
        assertNull(read().asOf)
        connected = true
        read()
        connected = false
        assertTrue(reader.call(Tasks.MINE, emptyMap(), "t") is Reply.NoConnection)
    }

    @Test
    fun oc4_aRefusalIsShownAsItselfNeverAsTheCopy() {
        read()
        mine = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        val refused = read()
        assertNull(refused.asOf)
        assertEquals(403, (refused.value as Reply.Answer).status)
        mine = Reply.Answer(401)
        assertEquals(401, (read().value as Reply.Answer).status)
    }

    @Test
    fun oc5_oc6_pastTheOfflineHoursNothingIsShownUntilTheServerAnswersAgain() {
        read()
        connected = false
        hidden = true
        assertTrue(read().value is Reply.NoConnection)
        hidden = false // a fresh start answer: the hours count again
        assertEquals(AS_OF, read().asOf)
    }

    @Test
    fun oc7_theCopiesAreWipedWithTheSafeAndOnTheirOwn() {
        read()
        Safe.wipe(app) // sign-out, another person and the key's erase all empty the safe
        assertTrue(prefs().all.isEmpty())
        connected = false
        assertNull(read().asOf)
        connected = true
        read()
        KeptCopies.wipe(app) // the server's ending, a refused account
        connected = false
        assertNull(read().asOf)
    }

    /** P323 (Opus review of cfa697fe8, 5): the wipe deletes the copies' file, so a full phone gets its room back. */
    @Test
    fun p323_theWipeDeletesTheCopiesFile() {
        val file = java.io.File(app.dataDir, "shared_prefs/${Safe.COPIES}.xml")
        read()
        assertTrue(file.exists())
        assertTrue(KeptCopies.wipe(app))
        assertFalse(file.exists())
    }

    @Test
    fun oc7_aReadOfAnEarlierSignInIsNeverWritten() {
        val late = Transport { method, args, id -> server.call(method, args, id).also { signIn++ } }
        runBlocking { OfflineReads.read({ _: Reply -> true }) { store.around(late).call(Tasks.MINE, emptyMap(), "t") } }
        connected = false
        assertNull(read().asOf)
    }

    /** Second review of ff253f9a: a wipe that comes while a copy is being written waits for it, then takes it. */
    @Test
    fun oc7_aWipeDuringAWriteLeavesNothing() {
        var asked = 0
        var wiping: Thread? = null
        // The second question (the write's own check of the sign-in) is where the wipe comes, on another thread.
        val racing = KeptCopies(app, { who }, {
            signIn.also { if (++asked == 2) wiping = kotlin.concurrent.thread { KeptCopies.wipe(app) }.also { it.join(1_000) } }
        }, { allowed }, { hidden }, { clock })
        runBlocking { OfflineReads.read({ _: Reply -> true }) { racing.around(server).call(Tasks.MINE, emptyMap(), "t") } }
        wiping!!.join()
        assertTrue(prefs().all.isEmpty())
    }

    /** Second review of ff253f9a: the sign-in ends between the write's check and its write: the copy goes after all. */
    @Test
    fun oc7_aSignInThatEndsDuringTheWriteLeavesNothing() {
        var asked = 0
        val ending = KeptCopies(app, { who }, { if (++asked <= 2) 1 else 2 }, { allowed }, { hidden }, { clock })
        runBlocking { OfflineReads.read({ _: Reply -> true }) { ending.around(server).call(Tasks.MINE, emptyMap(), "t") } }
        assertTrue(prefs().all.isEmpty())
    }

    /** Re-check of 4e26dd2c: an account that may not use the app (refused, ended) has nothing written. */
    @Test
    fun oc7_nothingIsWrittenWhileTheAccountMayNotUseTheApp() {
        allowed = false
        read()
        assertTrue(prefs().all.isEmpty())
    }

    /** Second review of ff253f9a: refused now (403) or no longer there (404): the kept copy goes, also from the list. */
    @Test
    fun oc4_aRefusalOrAMissingAnswerTakesTheKeptCopy() {
        for (status in listOf(403, 404)) {
            connected = true
            mine = Reply.Answer(200, fields = mapOf("ok" to "true"))
            read()
            mine = Reply.Answer(status)
            read()
            connected = false
            assertNull("$status", read().asOf)
        }
        assertEquals(setOf("copies-list"), prefs().all.keys)
    }

    /** Second review of ff253f9a: anything in the copies' file outside their list goes at the first write of a start. */
    @Test
    fun oc9_aCopyOutsideTheListGoesAtTheFirstWrite() {
        read() // a copy and its list
        assertTrue(Safe(app, Safe.COPIES).put("copy-stray", "{}")) // outside the list (an older write cut short)
        // The app starts again: its first write takes the stray.
        val again = KeptCopies(app, { who }, { signIn }, { allowed }, { hidden }, { clock })
        runBlocking { OfflineReads.read({ _: Reply -> true }) { again.around(server).call(Tasks.MINE, mapOf("n" to "2"), "t") } }
        assertEquals(3, prefs().all.size) // two copies and their list
        assertFalse(prefs().contains("copy-stray"))
    }

    @Test
    fun oc8_anotherUsersCopyIsNeverShown() {
        read()
        connected = false
        who = "sita@example.com"
        assertNull(read().asOf)
        who = "RAVI@example.com"
        assertEquals(AS_OF, read().asOf)
        who = null
        assertTrue(read().value is Reply.NoConnection)
    }

    @Test
    fun oc9_aCopyTooLargeIsNotKeptAndTheOldestGoPastTheTotal() {
        read()
        mine = Reply.Answer(200, fields = mapOf("ok" to "true", "big" to "x".repeat(OfflineCopies.COPY_MAX)))
        read()
        connected = false
        // The newer answer was too large: neither it nor the older copy is shown.
        assertNull(read().asOf)
        connected = true
        // Past the total the oldest go: each task page below is about a ninth of it.
        val page = "y".repeat(OfflineCopies.TOTAL_MAX / 9)
        mine = Reply.Answer(200, fields = mapOf("ok" to "true", "page" to page))
        for (n in 1..12) {
            clock = AS_OF + n
            read(Tasks.MINE, mapOf("n" to "$n"))
        }
        connected = false
        assertNull(read(Tasks.MINE, mapOf("n" to "1")).asOf)
        assertEquals(AS_OF + 12, read(Tasks.MINE, mapOf("n" to "12")).asOf)
        val total = prefs().all.values.sumOf { (it as String).length }
        assertTrue("$total", total < OfflineCopies.TOTAL_MAX * 3 / 2) // sealed in base64: a third larger than the text
    }

    @Test
    fun oc10_payslipsAndRequestStatesAreNeverKept() {
        read(HrRead.LIST, mapOf("doctype" to "Salary Slip"))
        read(Requests.STATUS, mapOf("request_id" to "r1"))
        assertTrue(prefs().all.isEmpty())
        connected = false
        assertTrue(read(HrRead.LIST, mapOf("doctype" to "Salary Slip")).value is Reply.NoConnection)
        assertTrue(read(Requests.STATUS, mapOf("request_id" to "r1")).value is Reply.NoConnection)
    }

    /** A figure as `ServerCockpit.figure` asks it: the card's `doc` and filters, each as JSON. */
    private fun card(function: String?): Map<String, String?> = mapOf(
        "doc" to org.json.JSONObject().put("document_type", "Payment Entry").apply { function?.let { put("function", it) } }.toString(),
        "filters" to """[["Payment Entry", "docstatus", "=", 1]]""",
    )

    /** Every text in the copies' file, opened. */
    private fun kept(): Map<String, String?> = Safe(app, Safe.COPIES).let { safe -> safe.names().associateWith { safe.get(it) } }

    /** OC13 (owner, 1 Dec 2026: "the phone's stored copy carry no amounts"): a figure that is no count is never written. */
    @Test
    fun oc13_noAmountIsEverWrittenToTheStore() {
        val asked = listOf("Sum", "Average", "Minimum", "Maximum", "count", "Something new", null).map(::card) +
            listOf<Map<String, String?>>(mapOf("doc" to "not JSON"), mapOf("doc" to """{"function": ["Count"]}"""), mapOf("doc" to null), emptyMap())
        for (args in asked) assertEquals(AMOUNT, (read(Cockpit.GET_RESULT, args).value as Reply.Answer).fields["value"])
        read() // something else is kept, so the file is not simply empty
        assertEquals(2, kept().size)
        assertFalse(kept().toString(), kept().values.any { it == null || AMOUNT in it })
        connected = false
        for (args in asked) assertTrue("$args", read(Cockpit.GET_RESULT, args).value is Reply.NoConnection)
    }

    @Test
    fun oc13_aCountIsStillKeptAndShownWithoutAConnection() {
        figure = "7"
        read(Cockpit.GET_RESULT, card("Count"))
        connected = false
        val offline = read(Cockpit.GET_RESULT, card("Count"))
        assertEquals("7", (offline.value as Reply.Answer).fields["value"])
        assertEquals(AS_OF, offline.asOf)
    }

    /** The copies' file as the app before P141's fix left it: an amount, a count and a list of tasks, with the old list. */
    private fun oldFile() {
        fun text(vararg fields: Pair<String, String>) = org.json.JSONObject().put("at", AS_OF).put("fields", org.json.JSONObject(fields.toMap())).toString()
        val copies = mapOf(
            OfflineCopies.name(who!!, Cockpit.GET_RESULT, card("Sum")) to text("value" to AMOUNT),
            OfflineCopies.name(who!!, Cockpit.GET_RESULT, card("Count")) to text("value" to "7"),
            OfflineCopies.name(who!!, Tasks.MINE, emptyMap()) to text("ok" to "true", "today" to "2026-12-05"),
            OfflineCopies.name(who!!, Tasks.PEOPLE, emptyMap()) to text("value" to "[]"),
        )
        val list = org.json.JSONObject(copies.mapValues { org.json.JSONObject().put("at", AS_OF).put("size", it.value.length) })
        assertTrue(Safe(app, Safe.COPIES).put(copies + ("copies-index" to list.toString())))
        assertTrue(kept().values.any { AMOUNT in it!! })
    }

    private fun onlyTheOtherCopiesAreLeft() {
        val names = listOf(Tasks.MINE, Tasks.PEOPLE).map { OfflineCopies.name(who!!, it, emptyMap()) }
        assertEquals(names.toSet() + "copies-list", prefs().all.keys)
        assertEquals(names.toSet(), org.json.JSONObject(kept()["copies-list"]!!).keys().asSequence().toSet())
        assertFalse(kept().values.any { AMOUNT in it!! })
    }

    /** OC13: the first reading after the update, without a connection: the figures go, every other copy and the unsent work stay. */
    @Test
    fun oc13_theOldFiguresGoAtTheFirstStartAndTheRestStays() {
        oldFile()
        assertTrue(Safe(app).put("unsent", "a check-in"))
        connected = false
        assertTrue(read(Cockpit.GET_RESULT, card("Sum")).value is Reply.NoConnection)
        onlyTheOtherCopiesAreLeft()
        assertEquals("2026-12-05", (read().value as Reply.Answer).fields["today"])
        assertEquals("a check-in", Safe(app).get("unsent"))
        // Once: a count kept since then stays at the next start.
        connected = true
        figure = "8"
        read(Cockpit.GET_RESULT, card("Count"))
        connected = false
        val again = KeptCopies(app, { who }, { signIn }, { allowed }, { hidden }, { clock }).around(server)
        val shown = runBlocking { OfflineReads.read({ _: Reply -> true }) { again.call(Cockpit.GET_RESULT, card("Count"), "t") } }
        assertEquals("8", (shown.value as Reply.Answer).fields["value"])
    }

    /** OC13: the phone could not write (storage full) or the app is locked: nothing is lost, and it is tried again. */
    @Test
    fun oc13_aRemovalThatFailsIsTriedAgain() {
        oldFile()
        val before = prefs().all.toMap()
        connected = false
        // A phone that cannot write: every write to the file fails and changes nothing on it.
        val full = object : android.content.ContextWrapper(app) {
            override fun getApplicationContext(): android.content.Context = this
            override fun getSharedPreferences(name: String, mode: Int): android.content.SharedPreferences {
                val real = super.getSharedPreferences(name, mode)
                return object : android.content.SharedPreferences by real {
                    override fun edit() = object : android.content.SharedPreferences.Editor by real.edit() {
                        override fun commit() = false
                    }
                }
            }
        }
        KeptCopies(full, { who }, { signIn }, { allowed }, { hidden }, { clock }).around(server).call(Tasks.BOARD, emptyMap(), "t")
        assertEquals(before, prefs().all)
        // Locked: nothing can be opened, so nothing goes.
        Session.lock()
        reader.call(Tasks.BOARD, emptyMap(), "t")
        assertEquals(before, prefs().all)
        Session.open(ByteArray(32) { 7 })
        // The next start.
        reader.call(Tasks.BOARD, emptyMap(), "t")
        onlyTheOtherCopiesAreLeft()
    }

    /** OC13: unlocked only while the first read was on its way: its write takes the old figures and keeps the other copies. */
    @Test
    fun oc13_anUnlockDuringTheFirstReadLosesNoOtherCopy() {
        oldFile()
        Session.lock()
        val unlocking = Transport { method, args, id -> server.call(method, args, id).also { Session.open(ByteArray(32) { 7 }) } }
        runBlocking { OfflineReads.read({ _: Reply -> true }) { store.around(unlocking).call(Tasks.MINE, emptyMap(), "t") } }
        onlyTheOtherCopiesAreLeft()
    }

    @Test
    fun aCopyIsNoSyncWithTheServer() {
        // T26, X8 (b38): the sync limit counts only from a complete `face_sync` (PhoneFaces.syncFresh), never from a
        // start answer; a kept one is shown as a copy, which My team treats as no connection.
        val boot = Reply.Answer(200, fields = mapOf("user" to "ravi@example.com", "employee" to "E1", "sites" to "[]"))
        val attendance = ServerAttendance(store.around { method, _, _ -> if (!connected) Reply.NoConnection("x") else if (method == ServerAttendance.BOOTSTRAP) boot else Reply.Answer(200, fields = mapOf("value" to "[]")) }, server, com.example.erp.core.Tracer())
        val live = runBlocking { OfflineReads.read({ f: com.example.erp.core.TeamFacts -> f.online }) { attendance.team() } }
        assertNull(live.asOf)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofMinutes(5))
        connected = false
        val kept = runBlocking { OfflineReads.read({ f: com.example.erp.core.TeamFacts -> f.online }) { attendance.team() } }
        assertEquals(AS_OF, kept.asOf)
        // The copy gives My team its sites and workers without signal (b38: marking from the faces held on the phone).
        assertEquals(live.value.sites, kept.value.sites)
        assertEquals(live.value.user, kept.value.user)
    }

    private companion object {
        const val AS_OF = 1_765_000_000_000L
        const val AMOUNT = "1234567.89"
    }
}
