package com.example.erp.face

import android.content.Context
import com.example.erp.app.Safe
import com.example.erp.app.Session
import com.example.erp.core.OwnFace
import com.example.erp.core.Reply
import com.example.erp.core.Seal
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Base64
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * P349: the own face copy on the phone against a pretend server (`OwnFace.CALL`), with set clocks. Each rule of the MD's go (19 Dec): only the person's own data, a hint and never a refusal, every
 * deletion path, an untrusted clock locks, a consent refusal changes nothing. Made-up users and IDs only.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class OwnFaceKeepTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val me = "worker@example.com"
    private val employee = "EMP-0001"
    private val day = 86_400_000L
    private val kept get() = File(app.noBackupFilesDir, "own-face/own.sealed")

    private class Clock(var up: Long, var boot: Int, var net: Long? = null) : FaceClock {
        override fun wall(context: Context) = 1_800_000_000_000L
        override fun up(context: Context) = up
        override fun boot(context: Context) = boot
        override fun networkNow(context: Context) = net
    }

    private val clock = Clock(1_000, 3)
    private var answer: () -> Reply = { Reply.NoConnection("none") }
    private val calls = mutableListOf<Map<String, String?>>()
    private var same = true
    private val line = FaceLine({ m, a, _ -> assertEquals(OwnFace.CALL, m); calls += a; answer() }, { _, _, _ -> error("no save") }, { _, _, _, _, _ -> error("no file") }) { same }

    private fun vector(seed: Int) = java.util.Random(seed.toLong()).let { r -> FloatArray(512) { r.nextGaussian().toFloat() } }
    private fun b64(v: FloatArray) = Base64.getEncoder().encodeToString(ByteBuffer.allocate(2048).order(ByteOrder.LITTLE_ENDIAN).apply { v.forEach { putFloat(it) } }.array())

    private fun face(seed: Int = 1, version: String = "7", user: String = me, days: Int = 3, model: String = OwnFace.MODEL_ID) = Reply.Answer(200, null, mapOf(
        "user" to user, "registered" to "true", "employee" to employee, "version" to version, "model_id" to model,
        "templates" to "[\"${b64(vector(seed))}\"]", "match_line" to "0.6", "wipe_after_days" to "$days",
        "server_now_utc" to "2027-01-15T08:00:00+00:00",
    ))

    private fun offered(user: String = me) = OwnFaceKeep.set(app, OwnFace.Offer(OwnFace.CONSENT, "4"), user, line)
    private fun agree() = Safe(app).put(OwnFaceKeep.CONSENT, "yes\n" + OwnFace.CONSENT)

    /** Offered, agreed, and the server's copy kept. */
    private fun keptCopy(seed: Int = 1) {
        offered(); agree()
        answer = { face(seed) }
        OwnFaceKeep.refreshNow(app)
        assertTrue(kept.exists())
    }

    private val checksAsBuilt = FaceKit.checks
    private val wipeStoredAsBuilt = FaceKit.wipeStored

    @Before
    fun setUp() {
        Session.open(ByteArray(32) { 7 })
        OwnFaceKeep.clock = clock
        OwnFaceKeep.filesHere = { true }
        FaceKit.startedFull = false
        OwnFaceKeep.wipe(app)
        OwnFaceKeep.forgetWork(app)
        Safe(app).remove(OwnFaceKeep.CONSENT)
    }

    @After
    fun tearDown() {
        OwnFaceKeep.set(app, null, null, null)
        OwnFaceKeep.clock = PhoneClock
        OwnFaceKeep.freeBytes = { it.noBackupFilesDir.usableSpace }
        OwnFaceKeep.filesHere = { FaceKit.available(it) }
        OwnFaceKeep.startFiles = { c, l -> FaceFiles.start(c, l) }
        OwnFaceKeep.photoFace = { _, _ -> null }
        OwnFaceKeep.engineFor = { FaceKit.engineOnly(it) }
        FaceKit.build = { c -> if (!FaceKit.available(c)) null else Engine(c) }
        FaceKit.wipeStored = wipeStoredAsBuilt
        FaceKit.forgetMemory = { FaceKit.store.forgetInMemory(); FaceKit.trialStore.forgetInMemory(); FaceKit.voice.sayAs = emptyMap() }
        FaceKit.closeVoice = { FaceKit.voice.close() }
        FaceKit.checks = checksAsBuilt
        FaceKit.started = false
        FaceKit.made = null
        FaceKit.engine = null
        FaceKit.status.value = "Loading the face models"
        OwnFaceKeep.faceWork(app, true)
        Safe.wipe(app)
        Session.lock()
    }

    @Test fun ownCopyKeptSealedAndItsMatchSaysLooksLikeYou() {
        keptCopy()
        assertEquals(listOf(mapOf<String, String?>("consent_version" to "4")), calls)
        assertFalse("sealed, never plain", String(kept.readBytes(), Charsets.ISO_8859_1).contains(employee))
        assertTrue(OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
    }

    @Test fun aLocalMismatchShowsNothingAndRefusesNothing() {
        keptCopy()
        // Another face, another employee, no reading: false, which shows nothing; there is no refusal to give.
        assertFalse(OwnFaceKeep.looksLikeYou(app, employee, vector(2)))
        assertFalse(OwnFaceKeep.looksLikeYou(app, "EMP-0002", vector(1)))
        assertFalse(OwnFaceKeep.looksLikeYou(app, employee, null))
        assertTrue("the copy is kept; a mismatch deletes nothing", kept.exists())
    }

    @Test fun notAskedYetFetchesNothing() {
        offered()
        OwnFaceKeep.refreshNow(app)
        assertTrue(calls.isEmpty())
        assertNull(OwnFaceKeep.consent(app))
    }

    @Test fun consentRefusedFetchesNothingAndDeletesAnyCopy() {
        keptCopy()
        OwnFaceKeep.answer(app, false)
        assertFalse(kept.exists())
        assertEquals(false, OwnFaceKeep.consent(app))
        calls.clear()
        OwnFaceKeep.refreshNow(app)
        assertTrue(calls.isEmpty())
        assertFalse(OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
    }

    @Test fun aChangedSentenceIsAskedAgain() {
        keptCopy()
        OwnFaceKeep.set(app, OwnFace.Offer("A new sentence.", "5"), me, line)
        assertNull(OwnFaceKeep.consent(app))
    }

    @Test fun anotherPersonsDataIsNeverKept() {
        offered(); agree()
        answer = { face(user = "someone@example.com") }
        OwnFaceKeep.refreshNow(app)
        assertFalse(kept.exists())
        assertFalse(OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
    }

    @Test fun aSignInThatEndedMeanwhileKeepsNothing() {
        offered(); agree()
        answer = { same = false; face() }
        OwnFaceKeep.refreshNow(app)
        assertFalse(kept.exists())
    }

    @Test fun withoutTheServerCapabilityNothingIsAskedAndTheCopyGoes() {
        keptCopy()
        OwnFaceKeep.set(app, null, me, line)
        assertFalse(kept.exists())
        calls.clear()
        OwnFaceKeep.refreshNow(app)
        assertTrue(calls.isEmpty())
    }

    @Test fun aYesBringsTheFaceModelAndNoHintBeforeItIsHere() {
        var started = 0
        OwnFaceKeep.startFiles = { _, _ -> started++ }
        OwnFaceKeep.filesHere = { false }
        offered()
        assertEquals(false, OwnFaceKeep.filesWanted(app))
        answer = { face() }
        OwnFaceKeep.answer(app, true)
        waitFor { kept.exists() && started == 1 }
        assertEquals(true, OwnFaceKeep.filesWanted(app))
        assertFalse("no model, no hint", OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
        OwnFaceKeep.filesHere = { true }
        assertTrue(OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
        Session.lock()
        assertNull("locked: not known, the files are left as they are", OwnFaceKeep.filesWanted(app))
    }

    @Test fun aHintOnlyPersonKeepsThePlainCameraAndTheHintComesFromThePhoto() {
        // Without face work (and no field build): the check-in's camera stays the plain one, exactly as without the hint.
        assertFalse("before any start answer: the face check where files are, as before", OwnFaceKeep.plainCamera(app))
        OwnFaceKeep.faceWork(app, false)
        assertTrue(OwnFaceKeep.plainCamera(app))
        OwnFaceKeep.wipe(app)
        assertTrue("a wipe of the copy keeps the role's answer, so the camera stays plain", OwnFaceKeep.plainCamera(app))
        FaceKit.forget(app)
        assertFalse("the full wipe clears it: the next person starts with the face check", OwnFaceKeep.plainCamera(app))
        OwnFaceKeep.faceWork(app, false)
        OwnFaceKeep.faceWork(app, true)
        assertFalse("face work keeps the face check", OwnFaceKeep.plainCamera(app))
        keptCopy()
        OwnFaceKeep.photoFace = { _, photo -> assertEquals("data:image/jpeg;base64,AAAA", photo); vector(1) }
        OwnFaceKeep.hintFromPhoto(app, employee, "data:image/jpeg;base64,AAAA")
        waitFor { OwnFaceKeep.shown.value }
        OwnFaceKeep.photoFace = { _, _ -> vector(2) }
        OwnFaceKeep.hintFromPhoto(app, employee, "data:image/jpeg;base64,AAAA")
        assertFalse("a new photo starts without the last hint", OwnFaceKeep.shown.value)
        Thread.sleep(200)
        assertFalse("a mismatch shows nothing", OwnFaceKeep.shown.value)
    }

    @Test fun anExpiredCopyGoesAtAppStart() {
        keptCopy()
        clock.up += 3 * day
        answer = { Reply.NoConnection("none") }
        OwnFaceKeep.startCheck(app)
        assertFalse(kept.exists())
        assertFalse(OwnFaceKeep.hasCopy.value)
    }

    @Test fun removeMyFaceTakesTheYesBackAndAsksAgain() {
        keptCopy()
        assertTrue(OwnFaceKeep.hasCopy.value)
        OwnFaceKeep.remove(app)
        assertFalse(kept.exists())
        assertFalse(OwnFaceKeep.hasCopy.value)
        assertNull("the card asks again: the way back to a yes", OwnFaceKeep.consent(app))
    }

    /** An Engine cannot be made in a unit test (no models); an empty instance stands in. */
    private fun standIn(): Engine {
        val unsafe = Class.forName("sun.misc.Unsafe").getDeclaredField("theUnsafe").apply { isAccessible = true }.get(null)
        return unsafe.javaClass.getMethod("allocateInstance", Class::class.java).invoke(unsafe, Engine::class.java) as Engine
    }

    @Test fun theFullWipeDropsTheHintsCachedEngine() {
        FaceKit.made = standIn()
        FaceKit.forget(app)
        assertNull("a model update after the wipe gets a new engine, never the stale one", FaceKit.made)
    }

    /** A build that began before the wipe and ends after it: started, then held until [release]. */
    private class HeldBuild {
        val began = java.util.concurrent.CountDownLatch(1)
        val release = java.util.concurrent.CountDownLatch(1)
        var got: Engine? = standIn0
        val thread: Thread
        init {
            FaceKit.build = { began.countDown(); release.await(5, java.util.concurrent.TimeUnit.SECONDS); standIn0 }
            thread = Thread { got = FaceKit.engineOnly(RuntimeEnvironment.getApplication()) }.apply { start() }
            assertTrue(began.await(5, java.util.concurrent.TimeUnit.SECONDS))
        }
        companion object { lateinit var standIn0: Engine }
    }

    @Test fun wipeThenHintThenFaceScreenHoldsOneEngineAtATime() {
        // Before: the face-work engine is out (start's self-check passed) and cached for the hint.
        val old = standIn()
        FaceKit.engine = old
        FaceKit.made = old
        FaceKit.status.value = "Self-check passed"
        var builds = 0
        FaceKit.build = { builds++; standIn() }
        FaceKit.forget(app)
        assertNull("the face-work engine goes with the wipe", FaceKit.engine)
        assertNull(FaceKit.made)
        assertFalse("the next face screen runs start and its self-checks again", FaceKit.isStarted)
        assertFalse(FaceKit.ready())
        assertEquals("Loading the face models", FaceKit.status.value)
        // Then a hint: one new engine. Then a face screen: start's worker asks engineOnly and gets that same one.
        val hint = FaceKit.engineOnly(app)
        val screen = FaceKit.engineOnly(app)
        assertNotNull(hint)
        assertTrue("one engine shared by the hint and the face screen", hint === screen)
        assertTrue("never the wiped one", hint !== old)
        assertEquals("built once", 1, builds)
    }

    @Test fun anEngineIsShownOnlyWhenItsSelfChecksPassed() {
        val made = standIn()
        FaceKit.build = { made }
        FaceKit.checks = { "Self-check FAILED: Rules self-test 3 failed · Self-check passed · main processor" }
        FaceKit.finishStart(app, FaceKit.generationNow)
        assertNull("the rules failed: no engine for any screen", FaceKit.engine)
        assertTrue(FaceKit.status.value.startsWith("Self-check FAILED"))
        FaceKit.checks = { "Self-check passed · main processor · 0 strangers loaded · Rules self-test ok" }
        FaceKit.finishStart(app, FaceKit.generationNow)
        assertTrue("passed: the engine is shown", FaceKit.engine === made)
    }

    @Test fun aStartThatBeganBeforeTheWipeShowsNothingAfterIt() {
        // The stand-in fails start's self-checks, so a start that is allowed to finish writes "Could not start".
        FaceKit.build = { standIn() }
        val control = FaceKit.generationNow
        FaceKit.finishStart(app, control)
        assertTrue("control: an unwiped start writes its status", FaceKit.status.value.startsWith("Could not start"))
        assertNull("an engine whose checks did not run is never shown", FaceKit.engine)
        FaceKit.made = null
        val began = FaceKit.generationNow
        FaceKit.forget(app)
        FaceKit.finishStart(app, began)
        assertEquals("the wipe won: the start that began before it wrote nothing", "Loading the face models", FaceKit.status.value)
        assertNull(FaceKit.engine)
    }

    @Test fun theWipeClosesTheVoiceAndEndsTheStartEvenWhenTheStoredWipeThrows() {
        var closed = 0
        var memory = 0
        FaceKit.closeVoice = { closed++ }
        FaceKit.forgetMemory = { memory++ }
        FaceKit.started = true
        FaceKit.engine = standIn()
        FaceKit.forget(app)
        assertEquals(1, closed)
        assertEquals(1, memory)
        assertFalse(FaceKit.isStarted)
        // A throwing wipe still leaves no engine with started true.
        FaceKit.started = true
        FaceKit.engine = standIn()
        FaceKit.wipeStored = { throw java.io.IOException("disk") }
        assertTrue(runCatching { FaceKit.forget(app) }.isFailure)
        assertNull(FaceKit.engine)
        assertFalse("the next face screen starts again", FaceKit.isStarted)
        assertEquals(2, closed)
    }

    @Test fun aBuildThatEndsBetweenTheFileWipeAndItsEndIsNotKept() {
        // The engine is dropped only after the files are gone: a build that ends during the file wipe is not kept.
        FaceKit.build = { standIn() }
        val real = FaceKit.wipeStored
        FaceKit.wipeStored = { c -> real(c).also { assertNotNull(FaceKit.engineOnly(c)) } }
        FaceKit.forget(app)
        assertNull(FaceKit.made)
    }

    @Test fun aBuildThatBeganBeforeTheWipeIsNeverKept() {
        HeldBuild.standIn0 = standIn()
        FaceKit.made = null
        val held = HeldBuild()
        FaceKit.forget(app)
        held.release.countDown()
        held.thread.join(5_000)
        assertNull("the build's result is thrown away", held.got)
        assertNull("nothing stored after the wipe", FaceKit.made)
    }

    @Test fun theWipeDoesNotWaitForAnEngineBeingBuilt() {
        HeldBuild.standIn0 = standIn()
        FaceKit.made = null
        val held = HeldBuild()
        val wiper = Thread { FaceKit.forget(app) }.apply { start() }
        wiper.join(3_000)
        assertFalse("the wipe ended while the build was still held", wiper.isAlive)
        held.release.countDown()
        held.thread.join(5_000)
        assertNull(FaceKit.made)
    }

    @Test fun anEngineThatThrowsGivesNoHintAndNeverCrashes() {
        val thrown = java.util.Collections.synchronizedList(mutableListOf<Throwable>())
        val before = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { _, t -> thrown.add(t) }
        try {
            keptCopy()
            OwnFaceKeep.photoFace = ::readPhoto
            val out = java.io.ByteArrayOutputStream()
            android.graphics.Bitmap.createBitmap(8, 8, android.graphics.Bitmap.Config.ARGB_8888).compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, out)
            val photo = "data:image/jpeg;base64," + android.util.Base64.encodeToString(out.toByteArray(), android.util.Base64.NO_WRAP)
            var asked = 0
            for (error in listOf<Throwable>(java.io.IOException("files gone"), OutOfMemoryError("big"))) {
                // The seams are read on the worker when the task runs: wait until it asked before changing them.
                val reached = java.util.concurrent.CountDownLatch(1)
                OwnFaceKeep.engineFor = { asked++; reached.countDown(); throw error }
                OwnFaceKeep.hintFromPhoto(app, employee, photo)
                assertTrue("the engine was asked for", reached.await(5, java.util.concurrent.TimeUnit.SECONDS))
            }
            // The worker runs in order: a matching photo after them shows the hint, so both were handled before it.
            OwnFaceKeep.photoFace = { _, _ -> vector(1) }
            OwnFaceKeep.hintFromPhoto(app, employee, photo)
            waitFor { OwnFaceKeep.shown.value }
            assertEquals("both engines were asked for and threw", 2, asked)
            assertTrue("nothing was thrown out of the worker: $thrown", thrown.isEmpty())
        } finally {
            Thread.setDefaultUncaughtExceptionHandler(before)
        }
    }

    @Test fun theHintReadsThePhotoWithTheEngineAloneNeverTheVoiceKokoroOrStores() {
        var asked = 0
        OwnFaceKeep.engineFor = { asked++; null }
        val out = java.io.ByteArrayOutputStream()
        android.graphics.Bitmap.createBitmap(8, 8, android.graphics.Bitmap.Config.ARGB_8888).compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, out)
        val photo = "data:image/jpeg;base64," + android.util.Base64.encodeToString(out.toByteArray(), android.util.Base64.NO_WRAP)
        assertNull(readPhoto(app, photo))
        assertFalse("FaceKit.start (voice, Kokoro, stores) never ran", FaceKit.startedFull)
        // And by construction: the photo path asks only for the engine.
        val source = File("src/main/kotlin/com/example/erp/face/OwnFaceKeep.kt").readText()
        val read = source.substringAfter("internal fun readPhoto(").substringBefore("\n}\n")
        assertFalse(read.contains("FaceKit.start"))
        assertTrue(read.contains("OwnFaceKeep.engineFor(context)"))
        assertTrue(source.contains("internal var engineFor: (Context) -> Engine? = { FaceKit.engineOnly(it) }"))
        assertEquals("the engine alone was asked for, once", 1, asked)
    }

    @Test fun keptInTheNoBackupFolder() {
        keptCopy()
        assertTrue(kept.canonicalPath.startsWith(app.noBackupFilesDir.canonicalPath))
    }

    @Test fun lockedAppAsksNothing() {
        offered(); agree()
        Session.lock()
        OwnFaceKeep.refreshNow(app)
        assertTrue(calls.isEmpty())
    }

    @Test fun deletedAtEveryFaceWipe() {
        // Sign-out, another person, a key erase or a new fingerprint (FaceKit.forget), a deactivation (FaceKit.withdraw)
        // and the server's wipe order all go through PhoneFaces.wipe.
        keptCopy(); PhoneFaces.wipe(app); assertFalse(kept.exists())
        keptCopy(); FaceKit.forget(app); assertFalse(kept.exists())
        keptCopy(); FaceKit.withdraw(app); assertFalse(kept.exists())
        keptCopy(); Safe.wipe(app); assertFalse(kept.exists())
    }

    @Test fun theFullWipeSaysWhenAPartStayed() {
        FaceKit.wipeStored = { true }
        assertTrue("all went", FaceKit.forget(app))
        FaceKit.wipeStored = { false }
        FaceKit.made = standIn()
        assertFalse("P323: a part that stayed is told, so the sign-out is not called done", FaceKit.forget(app))
        assertNull("and the engine is dropped all the same", FaceKit.made)
    }

    /**
     * The lock ([Session.lock], also on the main thread) never waits for a wipe: a wipe holds the face monitors and then
     * takes Session's, so Session's holder may ask for none of them.
     */
    @Test fun theLockNeedsNoneOfTheFaceMonitorsAWipeHolds() {
        val held = java.util.concurrent.CountDownLatch(1)
        val release = java.util.concurrent.CountDownLatch(1)
        val wiper = Thread {
            synchronized(FaceKit) { synchronized(PhoneFaces) { synchronized(OwnFaceKeep) {
                held.countDown()
                release.await(10, java.util.concurrent.TimeUnit.SECONDS)
            } } }
        }.apply { isDaemon = true; start() }
        assertTrue(held.await(5, java.util.concurrent.TimeUnit.SECONDS))
        val locker = Thread { Session.lock() }.apply { isDaemon = true; start() }
        locker.join(5_000)
        val waited = locker.isAlive
        release.countDown()
        wiper.join(5_000)
        assertFalse("the lock waited for a face monitor", waited)
        assertFalse(Session.isOpen)
    }

    @Test fun deletedWhenAnotherPersonSignsIn() {
        keptCopy()
        offered(user = "someone@example.com")
        assertFalse(kept.exists())
    }

    @Test fun deletedWhenTheServerSaysNotRegistered() {
        keptCopy()
        answer = { Reply.Answer(200, null, mapOf("user" to me, "registered" to "false")) }
        OwnFaceKeep.refreshNow(app)
        assertFalse(kept.exists())
    }

    @Test fun aNewFaceVersionReplacesTheOldCopy() {
        keptCopy(seed = 1)
        answer = { face(seed = 5, version = "8") }
        OwnFaceKeep.refreshNow(app)
        assertEquals(mapOf<String, String?>("version" to "7", "consent_version" to "4"), calls.last())
        assertFalse(OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
        assertTrue(OwnFaceKeep.looksLikeYou(app, employee, vector(5)))
    }

    /** The owner's agent, 22 Dec 2026: "drop the copy when the server's model_id differs ... treat it like Remove my face". */
    @Test fun aServerWithAnotherModelTakesTheCopyAndTheYes() {
        keptCopy()
        answer = { face(version = "8", model = "another-model") }
        OwnFaceKeep.refreshNow(app)
        assertFalse(kept.exists())
        assertFalse(OwnFaceKeep.hasCopy.value)
        assertFalse(OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
        assertNull("the yes is forgotten: the card asks again", OwnFaceKeep.consent(app))
    }

    @Test fun aYesWhileTheServerHasAnotherModelIsNotAskedFetchedOrDownloadedForAgain() {
        var started = 0
        OwnFaceKeep.startFiles = { _, _ -> started++ }
        OwnFaceKeep.filesHere = { false }
        keptCopy()
        answer = { face(version = "8", model = "another-model") }
        OwnFaceKeep.refreshNow(app)
        assertNull(OwnFaceKeep.consent(app))
        OwnFaceKeep.answer(app, true) // the card asked again, and the person said yes again
        waitFor { OwnFaceKeep.consent(app) == false }
        calls.clear()
        repeat(3) { offered(); OwnFaceKeep.startCheck(app) } // the next starts
        assertTrue("nothing is fetched at the next starts", calls.isEmpty())
        assertEquals("the card stays away", false, OwnFaceKeep.consent(app))
        assertEquals("no model files are wanted", false, OwnFaceKeep.filesWanted(app))
        assertEquals("and none were downloaded", 0, started)
        assertFalse(kept.exists())
        // Worth asking again: a new sentence, or an app that reads faces with another model than the one noted.
        OwnFaceKeep.set(app, OwnFace.Offer("A new sentence.", "5"), me, line)
        assertNull(OwnFaceKeep.consent(app))
        offered()
        Safe(app).put(OwnFaceKeep.CONSENT, Safe(app).get(OwnFaceKeep.CONSENT)!!.replace(OwnFace.MODEL_ID, "the app's model before"))
        assertNull(OwnFaceKeep.consent(app))
    }

    /** The usual path of a model change: nobody is registered with the new model yet, then HR registers the person again. */
    @Test fun afterNotRegisteredAnotherModelsAnswerNotesTheYesAndShowsNoCard() {
        keptCopy()
        answer = { Reply.Answer(200, null, mapOf("user" to me, "registered" to "false")) }
        OwnFaceKeep.refreshNow(app)
        assertFalse("the copy goes", kept.exists())
        assertEquals("the yes stays", true, OwnFaceKeep.consent(app))
        answer = { face(version = "8", model = "another-model") }
        OwnFaceKeep.refreshNow(app)
        assertEquals("noted at once: no card", false, OwnFaceKeep.consent(app))
        assertEquals(false, OwnFaceKeep.filesWanted(app))
        assertFalse(kept.exists())
        calls.clear()
        OwnFaceKeep.startCheck(app)
        assertTrue("nothing is fetched at the next start", calls.isEmpty())
    }

    /** A yes without signal: the files may be asked for once, before the phone hears of the other model; not again. */
    @Test fun aYesWhoseFirstFetchFailedIsNotedAtAnotherModelsAnswer() {
        val started = java.util.concurrent.atomic.AtomicInteger()
        OwnFaceKeep.startFiles = { _, _ -> started.incrementAndGet() }
        OwnFaceKeep.filesHere = { false }
        offered()
        OwnFaceKeep.answer(app, true) // no connection
        waitFor { started.get() == 1 }
        assertEquals("the yes stays for the next start", true, OwnFaceKeep.consent(app))
        answer = { face(model = "another-model") }
        OwnFaceKeep.startCheck(app)
        assertEquals("noted: no card", false, OwnFaceKeep.consent(app))
        assertEquals("the next start deletes the files", false, OwnFaceKeep.filesWanted(app))
        assertFalse(kept.exists())
        assertEquals(1, started.get())
    }

    /** A wipe, or "Remove my face", while another model's answer is on its way wins: that answer writes nothing after it. */
    @Test fun anotherModelsAnswerAfterAWipeOrARemoveChangesNothing() {
        offered(); agree()
        answer = { OwnFaceKeep.wipe(app); face(model = "another-model") }
        OwnFaceKeep.refreshNow(app)
        assertEquals("the yes is as it was", true, OwnFaceKeep.consent(app))
        keptCopy()
        answer = { OwnFaceKeep.remove(app); face(version = "8", model = "another-model") }
        OwnFaceKeep.refreshNow(app)
        assertFalse(kept.exists())
        assertNull("the card asks again, as after every Remove my face", OwnFaceKeep.consent(app))
    }

    @Test fun aCopyKeptByAnAppWithAnotherModelIsRemovedAndNeverCompared() {
        keptCopy()
        // As an app version with another model kept it.
        val d = OwnFaceKeep.usable(app)!!
        val old = OwnFace.Data(d.user, d.employee, d.version, "the app's model before", d.templates, d.matchLine, d.wipeAfterDays)
        kept.writeBytes(Session.withKey { Seal.seal(it, "own.sealed", OwnFace.encode(old)) }!!)
        assertFalse(OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
        assertFalse(kept.exists())
        assertNull(OwnFaceKeep.consent(app))
    }

    @Test fun anotherModelsAnswerAfterTheSignInEndedChangesNothing() {
        offered(); agree()
        answer = { same = false; face(model = "another-model") }
        OwnFaceKeep.refreshNow(app)
        assertEquals("the next person's safe is not written to", "yes\n" + OwnFace.CONSENT, Safe(app).get(OwnFaceKeep.CONSENT))
    }

    @Test fun unchangedRenewsTheTime() {
        keptCopy()
        clock.up += 2 * day
        answer = { Reply.Answer(200, null, mapOf("user" to me, "registered" to "true", "unchanged" to "true", "version" to "7", "wipe_after_days" to "3")) }
        OwnFaceKeep.refreshNow(app)
        clock.up += 2 * day
        assertTrue("2 days since the renewed answer, within 3", OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
    }

    @Test fun deletedWhenTheProvenTimePassesTheDays() {
        keptCopy()
        clock.up += 3 * day
        assertNull(OwnFaceKeep.usable(app))
        assertFalse(kept.exists())
    }

    @Test fun anUntrustedClockLocksAndDeletesNothing() {
        keptCopy()
        // A restart without the network's time: nothing proves how long the phone was off.
        OwnFaceKeep.upAtAnswer = null
        clock.boot += 1
        clock.up = 60_000
        assertNull(OwnFaceKeep.usable(app))
        assertTrue("locked, not deleted", kept.exists())
        // The network's time then proves it is still within the days: usable again.
        clock.net = com.example.erp.core.FacePhone.utcMs("2027-01-15T08:00:00+00:00")!! + day
        assertNotNull(OwnFaceKeep.usable(app))
    }

    @Test fun aNoAnswerKeepsTheCopy() {
        keptCopy()
        answer = { Reply.NoConnection("none") }
        OwnFaceKeep.refreshNow(app)
        assertTrue(kept.exists())
    }

    // ---------- the check when the app starts, and a removal that is not finished (review of 0e17bbebb) ----------

    /** The app's process starts again: nothing of the last one is in memory, and the app is locked with nobody's offer yet. */
    private fun processStarts() {
        OwnFaceKeep.removing = false
        OwnFaceKeep.notRemoved.value = null
        OwnFaceKeep.upAtAnswer = null
        Session.lock()
    }

    @Test fun theProcessStartDeletesACopyPastItsDaysLockedAndWithoutSignal() {
        keptCopy()
        processStarts()
        clock.up += 2 * day
        OwnFaceKeep.checkNow(app)
        assertTrue("within the days", kept.exists())
        clock.up += day
        OwnFaceKeep.check(app)
        waitFor { !kept.exists() }
    }

    /** The screen's every return to the front asks: while the worker is held by a slow fetch only one look waits, and it still comes. */
    @Test fun manyChecksBehindASlowFetchAreOneLook() {
        keptCopy()
        val held = java.util.concurrent.CountDownLatch(1)
        val release = java.util.concurrent.CountDownLatch(1)
        OwnFaceKeep.photoFace = { _, _ -> held.countDown(); release.await(5, java.util.concurrent.TimeUnit.SECONDS); null }
        OwnFaceKeep.hintFromPhoto(app, employee, "data:image/jpeg;base64,AAAA")
        assertTrue(held.await(5, java.util.concurrent.TimeUnit.SECONDS))
        val looks = java.util.concurrent.atomic.AtomicInteger()
        OwnFaceKeep.clock = object : FaceClock by clock {
            override fun up(context: Context): Long { looks.incrementAndGet(); return clock.up(context) }
        }
        repeat(50) { OwnFaceKeep.check(app) }
        release.countDown()
        waitFor { looks.get() >= 2 }
        Thread.sleep(300)
        assertEquals("the photo's look and one check", 2, looks.get())
        OwnFaceKeep.check(app)
        waitFor { looks.get() == 3 } // and the next one is not lost
    }

    @Test fun theProcessStartLocksButKeepsACopyWhoseTimeCannotBeTrusted() {
        keptCopy()
        processStarts()
        clock.boot += 1
        clock.up = 60_000
        OwnFaceKeep.checkNow(app)
        assertTrue("locked, not deleted", kept.exists())
        Session.open(ByteArray(32) { 7 })
        assertNull("and not used", OwnFaceKeep.usable(app))
    }

    /** A wipe (or a write) cut short, or a folder that could not be deleted: a copy without its times never expires, so it goes. */
    @Test fun aCopyWithoutItsTimesGoesAtTheProcessStart() {
        keptCopy()
        val end = noDeleting()
        assertFalse(OwnFaceKeep.wipe(app))
        end()
        assertTrue(kept.exists())
        processStarts()
        OwnFaceKeep.checkNow(app)
        assertFalse(kept.exists())
        assertFalse(OwnFaceKeep.hasCopy.value)
    }

    /** The folder lets nothing in it be deleted (Linux, not as root: the build machines). Returns its end. */
    private fun noDeleting(): () -> Unit {
        val dir = kept.parentFile!!
        assertTrue(dir.setWritable(false))
        return { dir.setWritable(true) }
    }

    /** The safe's file refuses every write (a folder stands in its place), as a full storage does. Returns its end: the disk as it was. */
    private fun safeRefuses(): () -> Unit {
        val xml = File(app.dataDir, "shared_prefs/${Safe.FILE}.xml")
        val backup = File(xml.path + ".bak")
        val onDisk = Safe(app).get(OwnFaceKeep.CONSENT)
        xml.delete()
        File(xml, "left").mkdirs()
        backup.mkdirs()
        return {
            backup.delete()
            xml.deleteRecursively()
            // What the next process reads: the disk kept what a refused write was to change.
            onDisk?.let { Safe(app).put(OwnFaceKeep.CONSENT, it) }
        }
    }

    @Test fun aRemovalAFullPhoneRefusedNeverFetchesAgainAndIsFinishedByItself() {
        keptCopy()
        OwnFaceKeep.freeBytes = { 0 }
        val end = safeRefuses()
        assertFalse("told as not finished", OwnFaceKeep.remove(app))
        assertFalse("the copy went all the same", kept.exists())
        assertEquals(OwnFace.NOT_REMOVED_FULL, OwnFaceKeep.notRemoved.value)
        assertEquals("not asked again meanwhile", false, OwnFaceKeep.consent(app))
        end()
        assertEquals("the yes is still on the storage", "yes\n" + OwnFace.CONSENT, Safe(app).get(OwnFaceKeep.CONSENT))
        calls.clear()
        OwnFaceKeep.refreshNow(app)
        assertTrue("nothing is fetched against the withdrawal", calls.isEmpty())
        processStarts()
        Session.open(ByteArray(32) { 7 })
        OwnFaceKeep.refreshNow(app)
        assertTrue("nor in the next process", calls.isEmpty())
        OwnFaceKeep.startCheck(app)
        assertTrue("the next start finishes it before any fetch", calls.isEmpty())
        assertNull(Safe(app).get(OwnFaceKeep.CONSENT))
        assertNull(OwnFaceKeep.notRemoved.value)
        assertNull("finished: the card may ask again", OwnFaceKeep.consent(app))
        assertFalse(kept.exists())
        // And a new yes afterwards counts.
        agree()
        OwnFaceKeep.startCheck(app)
        assertTrue(kept.exists())
    }

    @Test fun aRemovalIsFinishedAtTheProcessStartWhileLocked() {
        keptCopy()
        val end = safeRefuses()
        OwnFaceKeep.freeBytes = { 5_000_000_000L }
        OwnFaceKeep.remove(app)
        assertEquals("not said to be full when it is not", OwnFace.NOT_REMOVED, OwnFaceKeep.notRemoved.value)
        end()
        processStarts()
        OwnFaceKeep.check(app)
        waitFor { OwnFaceKeep.CONSENT !in Safe(app).names() }
    }

    @Test fun aCopyThatCouldNotBeDeletedKeepsTheRowWithItsSentenceAndGoesLater() {
        keptCopy()
        OwnFaceKeep.freeBytes = { 0 } // a deletion that fails is not the full storage's doing
        val end = noDeleting()
        try {
            assertFalse(OwnFaceKeep.remove(app))
            assertEquals(OwnFace.NOT_REMOVED, OwnFaceKeep.notRemoved.value)
            assertTrue("the row stays", OwnFaceKeep.hasCopy.value)
            assertFalse("and the copy is never used", OwnFaceKeep.looksLikeYou(app, employee, vector(1)))
        } finally {
            end()
        }
        OwnFaceKeep.startCheck(app)
        assertFalse(kept.exists())
        assertFalse(OwnFaceKeep.hasCopy.value)
        assertNull(OwnFaceKeep.notRemoved.value)
    }

    @Test fun aNoWhoseCopyCouldNotBeDeletedIsFinishedLater() {
        keptCopy()
        val end = noDeleting()
        OwnFaceKeep.answer(app, false)
        end()
        assertEquals(OwnFace.NOT_REMOVED, OwnFaceKeep.notRemoved.value)
        OwnFaceKeep.checkNow(app)
        assertFalse(kept.exists())
        assertNull(OwnFaceKeep.notRemoved.value)
    }

    /** A first "No, thanks" on a full phone: there is no yes and no copy, so nothing is left to remove and no row shows. */
    @Test fun aNoWithNothingToRemoveIsFinishedEvenWhenItCannotBeKept() {
        offered()
        val end = safeRefuses()
        OwnFaceKeep.answer(app, false)
        end()
        assertNull(OwnFaceKeep.notRemoved.value)
    }

    /** The app's context with one plain file seen through [seen]. */
    private fun seeing(name: String, seen: (android.content.SharedPreferences) -> android.content.SharedPreferences): Context =
        object : android.content.ContextWrapper(app) {
            override fun getApplicationContext(): Context = this
            override fun getSharedPreferences(n: String, mode: Int) = super.getSharedPreferences(n, mode).let { if (n == name) seen(it) else it }
        }

    @Test fun theYesIsTakenOnceMoreWhenTheDeletionMadeRoom() {
        keptCopy()
        val end = safeRefuses()
        // The copy's times are emptied after its folder went: from then on there is room.
        assertTrue(OwnFaceKeep.remove(seeing("own-face") { p -> p.also { if (!kept.exists()) File(app.dataDir, "shared_prefs/${Safe.FILE}.xml").let { x -> File(x.path + ".bak").delete(); x.deleteRecursively() } } }))
        assertNull(OwnFaceKeep.notRemoved.value)
        assertNull(Safe(app).get(OwnFaceKeep.CONSENT))
        end()
    }

    /** "Remove my face" in the instant after a fetch read the yes: the fetch keeps nothing. */
    @Test fun aRemovalJustAfterTheYesWasReadWins() {
        offered(); agree()
        answer = { face() }
        var once = true
        val between = seeing(Safe.FILE) { p ->
            object : android.content.SharedPreferences by p {
                override fun getString(key: String, default: String?): String? = p.getString(key, default).also { if (once) { once = false; OwnFaceKeep.remove(app) } }
            }
        }
        OwnFaceKeep.refreshNow(between)
        assertFalse("removed while it was read", once)
        assertFalse(kept.exists())
    }

    /** Sign-out, another person: the next person never finds the mark of an earlier person's removal. */
    @Test fun theFullWipeTakesTheRemovalsMarkToo() {
        keptCopy()
        val end = noDeleting()
        OwnFaceKeep.remove(app)
        end()
        FaceKit.forget(app)
        processStarts()
        Session.open(ByteArray(32) { 7 })
        offered(); agree()
        assertEquals("the next yes counts", true, OwnFaceKeep.consent(app))
    }

    /** An account switched off (FaceKit.withdraw) whose own face could not be deleted: the face wipe's mark stays, and its next look deletes it. */
    @Test fun aWithdrawalWhoseOwnFaceStayedIsDoneAgain() {
        val phone = app.getSharedPreferences("face-phone", Context.MODE_PRIVATE)
        keptCopy()
        val end = noDeleting()
        FaceKit.withdraw(app)
        end()
        assertTrue(kept.exists())
        assertEquals("the mark stays", "faces", phone.getString("wipe_pending", null))
        PhoneFaces.checkAgeNow(app)
        assertFalse(kept.exists())
        assertNull(phone.getString("wipe_pending", null))
        // After a full wipe too only the faces are done again: never the team's marks or the files made since.
        keptCopy()
        val again = noDeleting()
        PhoneFaces.wipe(app, files = true)
        again()
        assertEquals("faces", phone.getString("wipe_pending", null))
        PhoneFaces.checkAgeNow(app)
        assertFalse(kept.exists())
    }

    private fun waitFor(done: () -> Boolean) {
        val until = System.currentTimeMillis() + 5_000
        while (!done()) {
            assertTrue("timed out", System.currentTimeMillis() < until)
            Thread.sleep(10)
        }
    }

    /** "Not registered" as the answer to [me]'s call, with [next] signed in and a copy kept. */
    private fun notRegisteredFor(next: String) {
        offered(); agree()
        answer = {
            OwnFaceKeep.wipe(app)
            offered(next); agree()
            answer = { face(user = next) }
            OwnFaceKeep.refreshNow(app)
            assertTrue(kept.exists())
            Reply.Answer(200, null, mapOf("user" to me, "registered" to "false"))
        }
        OwnFaceKeep.refreshNow(app)
    }

    @Test fun notRegisteredIsMatchedToTheCopyItIsAbout() {
        notRegisteredFor("next@example.com")
        assertTrue(kept.exists())
    }

    @Test fun notRegisteredIsObeyedWhenItMatches() {
        notRegisteredFor(me)
        assertFalse(kept.exists())
    }
}
