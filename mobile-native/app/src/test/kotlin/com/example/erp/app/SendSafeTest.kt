package com.example.erp.app

import android.content.Context
import androidx.core.content.edit
import com.example.erp.core.Attendance
import com.example.erp.core.JobAnswer
import com.example.erp.core.Outcome
import com.example.erp.core.Pending
import com.example.erp.core.SendToken
import com.example.erp.core.SignInConfig
import com.example.erp.core.Tracer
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

/** The chip of the second safe, played (the test phone has no key store): it locks by a fixed pattern while its key lives. */
internal class PlayedChip(private val makes: Boolean = true, private val says: SendSafe.Made = SendSafe.Made(true, 256, false)) : SendSafe.Chip {
    /** False once made: the key store does not answer now. */
    var made = false
    /** The key store clearly says that the key is lost. */
    var gone = false
    var forgot = 0
    var strongBoxAsked: Boolean? = null

    override fun make(strongBox: Boolean): SendSafe.Made? {
        strongBoxAsked = strongBox
        made = makes
        gone = false
        return says.takeIf { makes }
    }

    override fun wrap(plain: ByteArray): ByteArray? = if (made) plain.map { (it.toInt() xor 0x5a).toByte() }.toByteArray() else null
    /** Called at every opening (a test locks the app there, to make the outbox's next write fail). */
    var onUnwrap: () -> Unit = {}

    override fun unwrap(locked: ByteArray): ByteArray? = onUnwrap().let { if (gone) throw SendSafe.KeyGone() else if (made) locked.map { (it.toInt() xor 0x5a).toByte() }.toByteArray() else null }
    /** P323: false plays a chip that does not let the key go. */
    var lets = true

    override fun forget(): Boolean {
        if (lets) made = false
        forgot++
        return lets
    }
}

/** The second safe (BG-1 plan rows K1-K10, S1): made by the open app, sealed, emptied with every wipe. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SendSafeTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private lateinit var chip: PlayedChip
    private val me = "a@example.com"

    private fun item(id: String = "req-0000000000000001") =
        Pending(id, Attendance.CHECK_IN, mapOf("payload" to "{\"offline\":true}"), "Check in at Site A", "own|SITE-A|2026-12-06", "in", me, 1_800_000_000_000L)

    private lateinit var chipBefore: SendSafe.Chip

    @Before
    fun setUp() {
        chipBefore = SendSafe.chip
        chip = PlayedChip()
        SendSafe.chip = chip
    }

    @After
    fun tearDown() {
        // The chip as it was before this test, also when the wipe throws: a played chip left behind changes later classes.
        try {
            SendSafe.wipe(app)
        } finally {
            SendSafe.chip = chipBefore
        }
    }

    private fun token() = assertTrue(SendBox.keepToken(app, SendToken("A".repeat(43), me, 1L)))

    private fun filled() {
        assertTrue(SendSafe.ready(app))
        token()
        assertTrue(SendBox.keep(app, item()))
        assertTrue(SendBox.keepOffset(app, 5))
    }

    private fun empty() {
        assertTrue("the file is empty", app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
        assertFalse("the key is gone", chip.made)
        assertFalse("the copies are gone", java.io.File(app.noBackupFilesDir, "send-items").exists())
    }

    /** P323: a key the chip does not let go of: the wipe says it is not whole; the file and the copies go all the same. */
    @Test
    fun p323_aKeyTheChipKeepsIsNotAWholeWipe() {
        filled()
        chip.lets = false
        assertFalse(SendSafe.wipe(app))
        assertTrue(app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
        assertFalse(java.io.File(app.noBackupFilesDir, "send-items").exists())
        chip.lets = true
        assertTrue(SendSafe.wipe(app))
        empty()
    }

    @Test
    fun k1_madeOnceAndSealed() {
        assertTrue(SendSafe.ready(app))
        assertTrue(SendSafe.ready(app))
        assertEquals("one key", 0, chip.forgot)
        assertFalse("no token held: no copy (B1)", SendBox.keep(app, item()))
        token()
        assertFalse("another person's: no copy", SendBox.keep(app, item().copy(user = "other@example.com")))
        assertTrue(SendBox.keep(app, item()))
        val raw = app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).getString(SendSafe.ITEMS, null)!!
        assertFalse("sealed: nothing readable in the file", raw.contains("SITE-A") || raw.contains(me))
        assertEquals(listOf("req-0000000000000001"), SendBox.items(app)!!.items.map { it.id })
        assertEquals("never the words a screen shows", "", SendBox.items(app)!!.items.single().what)
        assertTrue("kept once", SendBox.keep(app, item()))
        assertEquals(1, SendBox.items(app)!!.items.size)
    }

    @Test
    fun k2_strongBoxIsAskedForWhereThePhoneHasIt() {
        assertTrue(SendSafe.ready(app))
        assertEquals("the test phone says it has none", false, chip.strongBoxAsked)
    }

    @Test
    fun k3_aKeyThePhoneCannotMakeAsAskedMeansNoBackgroundSending() {
        SendSafe.chip = PlayedChip(makes = false)
        assertFalse(SendSafe.ready(app))
        assertFalse("nothing is kept without the key", SendBox.keep(app, item()))
        assertTrue(app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
    }

    /** K3 (Opus review of dec9cbf7): a key the chip made in software, with a fingerprint or not AES-256 is deleted. */
    @Test
    fun k3b_aKeyNotMadeAsAskedIsDeletedAndNothingIsKept() {
        for (says in listOf(SendSafe.Made(false, 256, false), SendSafe.Made(true, 128, false), SendSafe.Made(true, 256, true))) {
            val weak = PlayedChip(says = says)
            SendSafe.chip = weak
            assertFalse(says.toString(), SendSafe.ready(app))
            assertEquals("$says: deleted", 1, weak.forgot)
            assertFalse("$says: no send copy without the key", SendBox.keep(app, item()))
            assertTrue(app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
        }
        assertTrue(SendSafe.asAsked(true, 256, false))
    }

    /**
     * J0: the storage of the copies: each kept whole, photos included, in its own sealed file; gone the moment it is
     * removed, and every wipe takes all of them. Which items are copied at all: SendJobTest b1b3.
     */
    @Test
    fun j0_everyWaitingItemIsCopiedWholeAndGoesWhenSettledOrWiped() {
        assertTrue(SendSafe.ready(app))
        token()
        val photo = "data:image/jpeg;base64,AAAA"
        val capture = item("req-c").copy(args = mapOf("payload" to "{\"offline\":true,\"photo\":\"$photo\",\"employee\":\"EMP-1\"}"))
        val sync = item("req-s").copy(method = com.example.erp.core.TeamOffline.SYNC, args = mapOf("device_id" to "d", "captures" to "[{\"photo\":\"$photo\"}]"))
        val other = item("req-t")
        val online = item("req-o")
        for (each in listOf(capture, sync, other, online)) assertTrue(each.method, SendBox.keep(app, each))
        assertEquals(listOf("req-c", "req-s", "req-t", "req-o"), SendBox.items(app)!!.items.map { it.id })
        assertEquals("exactly what it sends", capture.args, SendBox.items(app)!!.items.first().args)
        val folder = java.io.File(app.noBackupFilesDir, "send-items")
        assertEquals("one sealed file each", 4, folder.list()!!.size)
        assertFalse("sealed: no photo or person readable", folder.listFiles()!!.any { String(it.readBytes(), Charsets.ISO_8859_1).let { t -> "EMP-1" in t || "AAAA" in t || me in t } })
        assertTrue(SendBox.remove(app, "req-c"))
        assertEquals("settled: gone with its photo", 3, folder.list()!!.size)
        assertFalse(SendBox.items(app)!!.items.any { it.id == "req-c" })
        // A file left without its list entry (a stop in between) goes at the next tidy.
        assertTrue(SendSafe.putItem(app, "req-stray", "{}"))
        SendBox.tidy(app, setOf("req-s", "req-t", "req-o"))
        assertEquals(3, folder.list()!!.size)
        SendSafe.wipe(app)
        assertFalse("every wipe takes them all", folder.exists())
    }

    @Test
    fun k4_signOutEmptiesIt() {
        filled()
        Account(app, SignInConfig("", "", "", ""), "0.1.0", PhoneLock(app), Tracer()).signOut()
        empty()
    }

    @Test
    fun k6_theMissesThatEraseTheKeyEmptyIt() {
        filled()
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        val lock = PhoneLock(app)
        while (!lock.countMiss()) Unit
        empty()
    }

    @Test
    fun k6b_forgettingTheLockEmptiesIt() {
        filled()
        PhoneLock(app).forget()
        empty()
    }

    @Test
    fun k9_theServerEndingTheSignInTakesOnlyTheToken() {
        filled()
        SendBox.forgetToken(app)
        assertNull(SendBox.token(app))
        assertTrue("B1: copies exist only while a token is held", SendBox.items(app)!!.items.isEmpty())
        assertFalse(java.io.File(app.noBackupFilesDir, "send-items").listFiles().orEmpty().isNotEmpty())
        assertEquals(5L, SendBox.offset(app))
    }

    /** R1 (recheck of 04e0ff7d): a copy dropped for good is never kept again until its item is settled, token or not. */
    @Test
    fun r1_aCopyDroppedForGoodStaysOutUntilItsItemIsSettled() {
        filled()
        assertTrue(SendBox.drop(app, item().id, forGood = true))
        assertFalse("dropped for good: not copied again", SendBox.keep(app, item()))
        SendBox.forgetToken(app)
        token()
        assertFalse("a new token does not bring it back", SendBox.keep(app, item()))
        SendBox.tidy(app, setOf(item().id))
        assertFalse("still kept by the open app: still out", SendBox.keep(app, item()))
        assertTrue("settled: the mark goes", SendBox.remove(app, item().id))
        assertTrue(SendBox.keep(app, item()))
        assertTrue(SendBox.drop(app, item().id, forGood = false))
        assertTrue("not for good (J11): copied again", SendBox.keep(app, item()))
        assertTrue(SendBox.drop(app, item().id, forGood = true))
        SendBox.tidy(app, emptySet())
        assertTrue("its item gone: the mark goes at the next tidy", SendBox.keep(app, item()))
    }

    /** Recheck of 04e0ff7d: a copy and the token's end at once never leave a copy without its token. */
    @Test
    fun b1_aCopyRacingTheTokensEndLeavesNoCopyBehind() {
        assertTrue(SendSafe.ready(app))
        repeat(40) { i ->
            token()
            val forget = kotlin.concurrent.thread { SendBox.forgetToken(app) }
            SendBox.keep(app, item("req-${1_000_000_000_000_000L + i}"))
            forget.join()
            assertNull(SendBox.token(app))
            assertTrue("round $i: no copy without a token", SendBox.ids(app)!!.isEmpty())
            assertTrue(java.io.File(app.noBackupFilesDir, "send-items").listFiles().orEmpty().isEmpty())
        }
    }

    /** Third check of 04e0ff7d: the copies (list and files) go before the token, so a stop between leaves no copy alone. */
    @Test
    fun b1_forgetTokenTakesTheCopiesBeforeTheToken() {
        filled()
        val folder = java.io.File(app.noBackupFilesDir, "send-items")
        val seen = mutableListOf<String>()
        val prefs = app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE)
        val listener = android.content.SharedPreferences.OnSharedPreferenceChangeListener { p, key ->
            if (key == SendSafe.TOKEN && !p.contains(SendSafe.TOKEN)) {
                seen += "token"
                assertTrue("no copy file left when the token goes", folder.listFiles().orEmpty().isEmpty())
                assertTrue("no copy listed when the token goes", SendBox.ids(app).orEmpty().isEmpty())
            }
            if (key == SendSafe.ITEMS) seen += "list"
        }
        prefs.registerOnSharedPreferenceChangeListener(listener)
        try {
            SendBox.forgetToken(app)
            org.robolectric.shadows.ShadowLooper.idleMainLooper()
        } finally {
            prefs.unregisterOnSharedPreferenceChangeListener(listener)
        }
        assertEquals(listOf("list", "token"), seen)
    }

    /** Third check of 04e0ff7d: keep reads the token under the box's lock: a token taken while it waits for it means no copy. */
    @Test
    fun b1_keepReadsTheTokenUnderTheBoxLock() {
        filled()
        var kept: Boolean? = null
        val other = item("req-0000000000000002")
        val t: Thread
        synchronized(SendBox) {
            t = kotlin.concurrent.thread { kept = SendBox.keep(app, other) }
            Thread.sleep(300)
            assertTrue("keep waits for the lock", t.isAlive)
            SendSafe.remove(app, SendSafe.TOKEN)
        }
        t.join()
        assertEquals(false, kept)
        assertFalse(SendBox.ids(app)!!.any { it.first == other.id })
    }

    /** Lost only when the store clearly says so at two looks, as for the lock's key (P399); every other error is a passing fault. */
    @Test
    fun aLostKeyIsToldFromAStoreThatDoesNotAnswer() {
        val key = byteArrayOf(1)
        val lost = listOf<() -> ByteArray?>(
            { null },
            { throw java.security.UnrecoverableKeyException("destroyed") },
            { throw android.security.keystore.KeyPermanentlyInvalidatedException() },
            { throw javax.crypto.AEADBadTagException() },
        )
        val passing = listOf<() -> ByteArray?>(
            { throw java.security.UnrecoverableKeyException("busy").apply { initCause(IllegalStateException("the store")) } },
            { throw java.security.KeyStoreException("no answer") },
            { throw java.security.ProviderException("no answer") },
            { throw java.security.InvalidKeyException("no answer") },
        )
        /** The looks answer in turn; what came of it, and how many there were. */
        fun looked(vararg looks: () -> ByteArray?): Pair<Result<ByteArray?>, Int> {
            var n = 0
            return runCatching { SendSafe.opened(pause = {}) { looks[n++]() } } to n
        }
        for (a in lost) {
            for (b in lost) looked(a, b).let { (got, n) -> assertTrue(got.exceptionOrNull() is SendSafe.KeyGone); assertEquals(2, n) }
            for (b in passing) assertEquals("not sure at the second look", Result.success(null) to 2, looked(a, b))
            assertEquals("there at the second look", key, looked(a, { key }).first.getOrThrow())
        }
        for (a in passing) assertEquals("one look: nothing final follows", Result.success(null) to 1, looked(a))
        assertEquals(Result.success(key) to 1, looked({ key }))
        // The count of the openings without an answer: not for a lost key.
        filled()
        val before = SendSafe.silences
        chip.gone = true
        assertNull(SendSafe.read(app, SendSafe.TOKEN))
        assertEquals(before, SendSafe.silences)
        chip.gone = false
        chip.made = false
        assertNull(SendSafe.read(app, SendSafe.TOKEN))
        assertEquals(before + 1, SendSafe.silences)
        chip.made = true
    }

    @Test
    fun s1_onlyTheFourValues() {
        filled()
        assertTrue(SendBox.answer(app, JobAnswer("req-0000000000000001", JobAnswer.Kind.ANSWERED, Outcome.SAVED, "saved")))
        val names = app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.keys
        assertEquals(setOf("wrapped", SendSafe.ITEMS, SendSafe.CLOCK, SendSafe.TOKEN, SendSafe.ANSWERS), names)
        assertTrue("answered: the item goes", SendBox.items(app)!!.items.isEmpty())
        assertEquals(listOf("req-0000000000000001"), SendBox.answers(app)!!.map { it.id })
        assertFalse("only the code is kept, never words", "sentence" in SendSafe.get(app, SendSafe.ANSWERS)!!)
        val refused = runCatching { SendSafe.put(app, "erp-tokens", "x") }
        assertTrue("never the sign-in's tokens", refused.isFailure)
    }
}
