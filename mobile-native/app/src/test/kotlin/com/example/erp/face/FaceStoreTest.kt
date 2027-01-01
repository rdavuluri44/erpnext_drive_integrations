package com.example.erp.face

import com.example.erp.app.PhoneLock
import com.example.erp.core.Seal
import java.io.File
import java.util.Base64
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertArrayEquals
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

/**
 * The face files are sealed with the app's data key and wiped with it (plan of 1 Dec). "The app was opened" is played
 * by opening the session with a data key, exactly what a fingerprint match does (as in AccountTest).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class FaceStoreTest {
    private val app = RuntimeEnvironment.getApplication()
    private val folder get() = Store.folder(app)
    private val face = FloatArray(512) { (it % 7) / 7f }
    private fun workerA() = Person("Worker A", listOf(face), doubleArrayOf(0.1, 0.2), 1_000L)

    @Before
    fun open() {
        Store.wipe(app)
        com.example.erp.app.Session.open(ByteArray(32) { 7 })
    }

    @After
    fun lock() = com.example.erp.app.Session.lock()

    @Test
    fun r15_withdrawnFaceWork_wipesTheWorkersFaces_notTheTrialPage() {
        val trial = Store.folder(app, Store.TRIAL)
        folder.mkdirs(); trial.mkdirs()
        File(folder, "people.json").writeText("x")
        File(trial, "people.json").writeText("y")
        val safe = com.example.erp.app.Safe(app)
        assertTrue(safe.put(FaceKit.SAY_AS, """{"Worker A": "Wur ker A"}"""))
        assertTrue(safe.put("other.entry", "stays"))
        FaceKit.withdraw(app)
        assertFalse(folder.exists())
        assertTrue(File(trial, "people.json").exists())
        // The workers' "say it as" spellings go too; nothing else of the safe does.
        assertNull(safe.get(FaceKit.SAY_AS))
        assertEquals("stays", safe.get("other.entry"))
        safe.remove("other.entry")
        Store.wipe(app)
    }

    @Test
    fun r15_theServerWithdrawsTheFacePart_theFacesGo() {
        var wiped = 0
        val refuse = com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.Answer(403, "Not on this phone.", mapOf("code" to "face_part_not_granted")) }
        val ok = com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.Answer(200, fields = mapOf("decision" to "none")) }
        val server = com.example.erp.app.ServerAttendance(refuse, refuse, com.example.erp.core.Tracer(), withdrawFace = { { wiped++ } })
        server.identify("S1", "data:x", "att-1", null, emptyList())
        server.saveFace(com.example.erp.core.FaceRegistration.ENROL, mapOf("employee" to "W1", "request_id" to "r1"))
        server.facePeople(listOf("S1"), "ME")
        assertEquals(3, wiped)
        com.example.erp.app.ServerAttendance(ok, ok, com.example.erp.core.Tracer(), withdrawFace = { { wiped++ } }).identify("S1", "data:x", "att-2", null, emptyList())
        assertEquals("no wipe on any other answer", 3, wiped)
    }

    /** A server that fails is no withdrawal: the list is not read, and every face stays on the phone. */
    @Test
    fun aFailingServerDeletesNoFace() {
        assertTrue(Store(app).add(workerA()))
        var wiped = 0
        for (status in listOf(500, 502, 503)) {
            val failing = com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.Answer(status) }
            val got = com.example.erp.app.ServerAttendance(failing, failing, com.example.erp.core.Tracer(), withdrawFace = { { wiped++; FaceKit.withdraw(app) } }).facePeople(listOf("S1"), "ME")
            assertEquals(com.example.erp.core.People(null, unread = com.example.erp.core.Unread(com.example.erp.core.Why.SERVER_FAILED, retry = true)), got)
        }
        assertEquals(0, wiped)
        assertEquals(listOf("Worker A"), Store(app).people.value.map { it.label })
    }

    /** The background read of the attempts, waited for. */
    private fun attemptsOf(store: Store, n: Int): List<JSONObject> {
        val until = System.currentTimeMillis() + 5_000
        while (store.attempts.value.size < n && System.currentTimeMillis() < until) Thread.sleep(10)
        Thread.sleep(50) // and no more than n arrive
        return store.attempts.value
    }

    @Test
    fun aPersonIsReadBackByANewStoreWithTheSameKey() {
        assertTrue(Store(app).add(workerA()))
        val again = Store(app)
        assertNull(again.broken.value)
        assertEquals(listOf("Worker A"), again.people.value.map { it.label })
        assertArrayEquals(face, again.people.value.single().aura.single(), 0f)
    }

    @Test
    fun nothingOnDiskIsPlain() {
        val store = Store(app)
        assertTrue(store.add(workerA()))
        store.addAttempt(JSONObject().put("time", 5L).put("label", "Worker A").put("title", "Check of Worker A"))
        val files = folder.listFiles()!!.filter { it.isFile }
        assertEquals(setOf("people.json", "attempts.jsonl"), files.map { it.name }.toSet())
        // Proved by opening, not by failing to parse (cleanup 3.57): org.json reads "[" + values + "]" (or "{a=b}") with
        // anything after it, so about 1 random sealed file in 2,400 "parsed" (125 of 300,000). A seal opens with the key only if
        // it was sealed with that key under this file's name (AES-GCM), so a plain file can never pass, a sealed one
        // never fails.
        val key = ByteArray(32) { 7 }
        val people = File(folder, "people.json").readBytes()
        val lines = File(folder, "attempts.jsonl").readLines()
        assertFalse("the name never in the clear", String(people).contains("Worker A") || lines.any { "Worker A" in it }) // base64 has no space
        assertTrue(String(Seal.open(key, "people.json", people)!!).contains("Worker A"))
        assertTrue(String(Seal.open(key, "attempts.jsonl", Base64.getDecoder().decode(lines.single()))!!).contains("Check of Worker A"))
        assertFalse("never in the external folder", File(app.getExternalFilesDir(null), "attempts.jsonl").exists())
    }

    @Test
    fun aChangedByteStopsEverythingAndKeepsACopy() {
        assertTrue(Store(app).add(workerA()))
        val file = File(folder, "people.json")
        val bytes = file.readBytes().also { it[it.size / 2] = (it[it.size / 2] + 1).toByte() }
        file.writeBytes(bytes)
        val store = Store(app)
        assertTrue(store.broken.value!!.startsWith("The file of registered people could not be read (kept aside as people.json.bad-"))
        assertTrue(store.people.value.isEmpty())
        val bad = folder.listFiles()!!.single { it.name.startsWith("people.json.bad-") }
        assertArrayEquals("copied, not moved", bytes, bad.readBytes())
        assertTrue(file.exists())
        assertFalse("nothing is registered while broken", store.add(Person("Worker B", listOf(face), doubleArrayOf(), 2L)))
    }

    @Test
    fun aDifferentKeyStopsEverything() {
        assertTrue(Store(app).add(workerA()))
        com.example.erp.app.Session.lock()
        com.example.erp.app.Session.open(ByteArray(32) { 8 })
        val store = Store(app)
        assertTrue(store.broken.value!!.startsWith("The file of registered people could not be read"))
        assertTrue(store.people.value.isEmpty())
    }

    @Test
    fun lockedNothingIsWrittenAndNothingReadAsEmpty() {
        val store = Store(app)
        com.example.erp.app.Session.lock()
        assertFalse(store.add(workerA()))
        assertTrue(store.broken.value!!.startsWith("Saving the registered people failed (the app is locked)."))
        assertTrue(store.people.value.isEmpty())
        assertTrue("nothing written", folder.listFiles().isNullOrEmpty())
        assertTrue(runCatching { store.addAttempt(JSONObject().put("time", 1L)) }.isFailure)
        assertFalse(File(folder, "attempts.jsonl").exists())

        // Files that are there, read while locked: closed, not empty, and not damaged (no copy aside).
        com.example.erp.app.Session.open(ByteArray(32) { 7 })
        assertTrue(Store(app).add(workerA()))
        com.example.erp.app.Session.lock()
        val locked = Store(app)
        assertEquals(Store.LOCKED, locked.broken.value)
        assertTrue(folder.listFiles()!!.none { it.name.contains(".bad-") })
    }

    @Test
    fun wipeRemovesTheFolderAndTheVoiceCacheWhileLocked() {
        val store = Store(app)
        assertTrue(store.add(workerA()))
        store.addAttempt(JSONObject().put("time", 5L))
        // The store's own background load reads attempts.jsonl; on Windows an open file cannot be deleted, so the wipe
        // waits until it is done (test only: Android deletes open files).
        attemptsOf(store, 1)
        val voice = File(app.filesDir, "voice").apply { mkdirs() }
        File(voice, "version").writeText("1")
        File(voice, "a-name-sound").writeBytes(ByteArray(8))
        com.example.erp.app.Session.lock()
        Store.wipe(app)
        assertFalse(folder.exists())
        assertEquals("only the version mark stays", listOf("version"), voice.listFiles()!!.map { it.name })
    }

    @Test
    fun theLockForgettingTheKeyWipesTheFaceFiles() {
        assertTrue(Store(app).add(workerA()))
        PhoneLock(app).forget()
        assertFalse(folder.exists())
    }

    @Test
    fun forgetInMemoryEmptiesEveryFlow() {
        val store = Store(app)
        assertTrue(store.add(workerA()))
        assertTrue(store.request(Request("Worker B", face, doubleArrayOf(), 3L, null)))
        store.addAttempt(JSONObject().put("time", 5L))
        store.removed.value = listOf(workerA())
        store.failures.value = listOf(Failure("Worker A", face, 4L))
        store.broken.value = "stopped"
        store.forgetInMemory()
        assertTrue(store.people.value.isEmpty() && store.pending.value.isEmpty() && store.removed.value.isEmpty())
        assertTrue(store.failures.value.isEmpty() && store.attempts.value.isEmpty())
        assertNull(store.broken.value)
    }

    @Test
    fun attemptsRoundTripAndACutOffLastLineIsSkipped() {
        val store = Store(app)
        store.addAttempt(JSONObject().put("time", 1L).put("title", "First"))
        store.addAttempt(JSONObject().put("time", 2L).put("title", "Second"))
        val file = File(folder, "attempts.jsonl")
        assertEquals(2, file.readLines().size)
        assertEquals(listOf("First", "Second"), attemptsOf(Store(app), 2).map { it.getString("title") })

        file.appendText(file.readLines().first().take(30)) // a crash in the middle of a line
        val again = Store(app)
        assertEquals(listOf("First", "Second"), attemptsOf(again, 2).map { it.getString("title") })
        assertNull(again.broken.value)
    }

    @Test
    fun aFirstRegistrationWaitsForThePm_andItsMakerNeverApprovesIt() {
        val store = Store(app)
        val first = Request("EMP-1", face, doubleArrayOf(0.1, 0.2), 1_000L, null, kind = "first", by = "EMP-SUP")
        assertTrue(store.request(first))
        // Kept with its kind and maker, read back by a new store with the same key.
        val again = Store(app)
        val kept = again.pending.value.single()
        assertEquals("first" to "EMP-SUP", kept.kind to kept.by)
        // Until the PM approves it, the worker counts as not registered: waiting for the PM.
        assertEquals(com.example.erp.core.WorkerFace.WAITING_FOR_PM, again.workerFace("EMP-1"))
        assertEquals(com.example.erp.core.WorkerFace.NOT_REGISTERED, again.workerFace("EMP-2"))
        // The person who registered it never approves it; another person may; an unknown maker never.
        assertFalse(Rules.mayApprove(kept, "EMP-SUP"))
        assertFalse(Rules.mayApprove(kept, " emp-sup "))
        assertFalse(Rules.mayApprove(kept, null))
        assertTrue(Rules.mayApprove(kept, "EMP-PM"))
        assertFalse(Rules.mayApprove(Request("EMP-1", face, doubleArrayOf(0.1), 1L, null, kind = "first"), "EMP-PM"))
        // Approved: registered.
        assertNull(again.approve(kept))
        assertEquals(com.example.erp.core.WorkerFace.REGISTERED, again.workerFace("EMP-1"))
    }

    @Test
    fun handMarksAreTheSavedOnes() {
        val store = Store(app)
        assertEquals(emptyList<Long>(), store.handMarks("EMP-1"))
        assertTrue(store.addPick("EMP-1"))
        assertEquals(1, store.handMarks("EMP-1").size)
        assertEquals(0, store.handMarks("EMP-2").size)
    }

    @Test
    fun theTrialPagesStore_isNeverTheApps() {
        val trial = Store(app, Store.TRIAL)
        assertTrue(trial.add(workerA()))
        assertTrue(trial.request(Request("Worker B", face, doubleArrayOf(0.1), 1L, null)))
        // The app's store sees nothing of it, also read again from its files.
        val mine = Store(app)
        assertEquals(emptyList<String>(), mine.people.value.map { it.label })
        assertEquals(emptyList<String>(), mine.pending.value.map { it.label })
        assertEquals(listOf("Worker A"), Store(app, Store.TRIAL).people.value.map { it.label })
        assertTrue(Store.folder(app, Store.TRIAL) != Store.folder(app))
        // Signing out wipes both.
        Store.wipe(app)
        assertFalse(Store.folder(app, Store.TRIAL).exists())
    }
}
