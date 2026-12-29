package com.example.erp.face

import android.content.Context
import com.example.erp.app.Fetched
import com.example.erp.app.Session
import com.example.erp.core.FaceAddon
import com.example.erp.core.FacePhone
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.spec.ECGenParameterSpec
import java.security.spec.X509EncodedKeySpec
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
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
 * The phone's face part against a pretend server (P135; `core` FacePhone P rows that need the app's parts): every
 * answer shaped exactly as the owner's server sends it at ead47fb (face_phone.answer_state, register, download, the short
 * answer of a phone that must wipe), the envelope sealed as face_crypto.seal does, a software key in place of the chip,
 * and the phone's clocks set by the test. Also the face files' download (FaceFiles.runNow) with its own seams.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneFacesTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val b64 = Base64.getEncoder()
    private val day = 86_400_000L
    private val min = 60_000L
    private val clockLocked = "Connect once after the restart to check the time for face matching. Marking by hand stays open."
    private val pastDays = "This phone has not been online for too long, so face matching is locked. Connect to the internet to open it again."

    /** The server's own clock against the phone's (0: the phone's clock is right), and whether its answers carry `server_now_utc`. */
    private var serverAhead = 0L
    private var sendsUtc = true

    /** The downloaded faces as kept on the phone, whatever [PhoneFaces.faces] gives. */
    private val heldFile get() = File(app.noBackupFilesDir, "face-phone/faces.sealed")

    /** The phone was restarted [later] after the last check, and the app is opened ten minutes after the start. */
    private fun restart(later: Long = 10 * min) {
        clock.boot += 1
        clock.up = 10 * min
        clock.wall += later
    }

    /** A sign-in that ends at the first call of [method]. */
    private fun endingAt(s: Server, method: String): FaceLine {
        var same = true
        s.onCall = { m -> if (m == method) same = false }
        return FaceLine(s.line.reader, s.line.transport, s.line.fetch) { same }
    }

    /** A software key in place of the secure chip: EC P-256, its "chain" is its public key (the server is pretend). */
    private class SoftKey : FaceKey {
        var pair: KeyPair? = null
        var madeRsa = mutableListOf<Boolean>()
        override fun make(context: Context, challenge: ByteArray, rsa: Boolean): List<ByteArray> {
            madeRsa += rsa
            pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
            return listOf(pair!!.public.encoded)
        }
        override fun exists() = pair != null
        override fun agree(ephemeral: ByteArray): ByteArray = KeyAgreement.getInstance("ECDH").apply {
            init(pair!!.private)
            doPhase(KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(ephemeral)), true)
        }.generateSecret()
        override fun unwrap(wrapped: ByteArray): ByteArray = error("not an RSA key")
        var onDelete: () -> Unit = {}
        override fun delete() { onDelete(); pair = null }
    }

    /** [netAhead]: how far the network's time is ahead of the clock (0: they agree); null: none (before Android 13). [netFails]: asking for it throws. */
    private class Clock(var wall: Long, var up: Long, boot: Int, var netAhead: Long? = null, var netFails: RuntimeException? = null) : FaceClock {
        /** Another start of the phone is another process of the app: what PhoneFaces holds in memory of the answer is gone. */
        var boot: Int = boot
            set(value) { field = value; PhoneFaces.upAtAnswer = null }
        override fun networkNow(context: Context): Long? {
            netFails?.let { throw it }
            return netAhead?.let { wall + it }
        }
        override fun wall(context: Context) = wall
        override fun up(context: Context) = up
        override fun boot(context: Context) = boot
    }

    private val key = SoftKey()
    // A plausible day (2027): the server's time of an answer outside 2020 to 2200 is no time at all (N3).
    private val clock = Clock(1_800_000_000_000L, 1_000, 3)

    private var outboxClock: (() -> com.example.erp.core.ClockMark)? = null

    @Before
    fun setUp() {
        outboxClock = com.example.erp.app.OutboxStore.of(app).phoneClock
        PhoneFaces.key = key
        PhoneFaces.clock = clock
        Session.open(ByteArray(32) { 7 })
        TeamMarks.lastFailedCheck = null
        PhoneFaces.wipe(app)
        TeamMarks.wipe(app)
        app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).edit().clear().commit()
    }

    @After
    fun tearDown() {
        PhoneFaces.wipeThread?.join(10_000)
        PhoneFaces.wipeThread = null
        com.example.erp.app.OutboxStore.of(app).forget()
        com.example.erp.app.OutboxStore.of(app).senders = emptyMap()
        com.example.erp.core.FaceNumbers.stored = null
        outboxClock?.let { com.example.erp.app.OutboxStore.of(app).phoneClock = it }
        TeamMarks.lastFailedCheck = null
        PhoneFaces.onWipe.clear()
        PhoneFaces.beforeRoleWipe.clear()
        PhoneFaces.key = ChipKey
        PhoneFaces.clock = PhoneClock
        PhoneFaces.hookQuietMs = 60_000L
        PhoneFaces.hookCapMs = 600_000L
        PhoneFaces.committed = { it }
        FaceFiles.pins = FaceFiles.PINS
        FaceFiles.deleteAll(app)
        Session.lock()
    }

    // ---------- the server's answers, as the owner's code at ead47fb shapes them ----------

    private fun state(facePart: Boolean = true, wipe: Boolean = false) = JSONObject()
        .put("face_part", facePart).put("wipe", wipe).put("stop_marking_after_days", 2).put("wipe_after_days", 7)
        .put("server_now", "2026-12-02 10:00:00.123456").put("last_contact", JSONObject.NULL)
        .put("server_now_utc", if (sendsUtc) java.time.Instant.ofEpochMilli(clock.wall + serverAhead).atOffset(java.time.ZoneOffset.UTC).toString() else JSONObject.NULL).put("time_zone", "Asia/Kolkata").put("data_epoch", 0)
        .put("settings_version", 4).toString()

    private var limits = JSONObject().put("match_line", 0.45).put("match_margin", 0.05).put("resembles_floor", 0.3)
        .put("live_ok", 0.8).put("live_floor", 0.3).put("reregistration_attempts", 3).put("reregistration_days", 7)
        .put("reregistration_min_hours", 1).put("attempt_window_minutes", 10).put("picks_before_block", 5)
        .put("failed_checks_mark_by_hand", 5).put("hand_marks_before_reregistration", 3).put("days_without_sync_stop", 2)
        .put("days_without_contact_wipe", 7).put("capture_per_hour", 120).put("identify_per_hour", 120).toString()

    private fun phoneAnswer(facePart: Boolean = true, wipe: Boolean = false) = mapOf("phone_state" to state(facePart, wipe), "limits" to limits)

    private fun template(seed: Int): String {
        val b = ByteBuffer.allocate(2048).order(ByteOrder.LITTLE_ENDIAN)
        repeat(512) { b.putFloat((seed * 1000 + it) / 1e6f) }
        return b64.encodeToString(b.array())
    }

    /** One page's sealed content, as face_phone.download builds it. */
    private fun content(workers: List<String>, version: Int = 9, full: Boolean = true, after: String? = null, next: String? = null) = JSONObject()
        .put("version", version).put("since", JSONObject.NULL).put("full", full).put("model_id", "aura-1").put("deletions", JSONArray())
        .put("workers", JSONArray(workers.map { e -> JSONObject().put("employee", e).put("employee_name", "Worker $e").put("registration", JSONArray(listOf(template(1)))).put("adaptive", JSONArray()) }))
        .put("standing", if (after == null) JSONArray() else JSONObject.NULL).put("after", after ?: JSONObject.NULL).put("next", next ?: JSONObject.NULL).toString()

    private fun seal(plain: String, aad: ByteArray): String {
        val eph = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val secret = KeyAgreement.getInstance("ECDH").apply { init(eph.private); doPhase(key.pair!!.public, true) }.generateSecret()
        val k = FacePhone.hkdf(secret, ByteArray(0), "custom_hr face download v1".toByteArray(), 32)
        val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, SecretKeySpec(k, "AES"), GCMParameterSpec(128, nonce)); updateAAD(aad) }
        return JSONObject().put("format", FacePhone.FORMAT).put("alg", FacePhone.EC).put("ephemeral_public_key", b64.encodeToString(eph.public.encoded))
            .put("nonce", b64.encodeToString(nonce)).put("aad", b64.encodeToString(aad)).put("ciphertext", b64.encodeToString(c.doFinal(plain.toByteArray()))).toString()
    }

    /** A download page's answer as the connection hands it on (every top-level field as text). */
    private fun page(workers: List<String>, phone: String = "FFP-0001", version: Int = 9, after: String? = null, next: String? = null, aadPhone: String = phone): Map<String, String?> =
        phoneAnswer() + mapOf(
            "version" to version.toString(), "full" to "true", "next" to next, "model_id" to "aura-1",
            "workers" to workers.size.toString(), "deletions" to "0",
            "envelope" to seal(content(workers, version, after = after, next = next), FacePhone.aad(aadPhone, version.toLong(), after)),
        )

    /** The server: a reply per method, in order of the calls; [onCall] runs at each call (to play a wipe on the way). */
    private inner class Server {
        val calls = java.util.Collections.synchronizedList(mutableListOf<String>())
        /** The last arguments of each method, and every call's in order. */
        val args = java.util.concurrent.ConcurrentHashMap<String, Map<String, String?>>()
        val every = java.util.Collections.synchronizedList(mutableListOf<Map<String, String?>>())
        /** The tracking ID (the request header) of the last call of each method. */
        val tracking = java.util.concurrent.ConcurrentHashMap<String, String>()
        val replies = mutableMapOf<String, ArrayDeque<() -> Reply>>()
        var onCall: (String) -> Unit = {}
        /** Answers from the arguments, before the scripted ones; null: the script. */
        var answer: (String, Map<String, String?>) -> Reply? = { _, _ -> null }
        fun on(method: String, vararg r: () -> Reply) { replies.getOrPut(method) { ArrayDeque() }.addAll(r) }
        private val t = Transport { method, a, id ->
            calls += method; args[method] = a; every += a; tracking[method] = id; onCall(method)
            answer(method, a) ?: synchronized(replies) { replies[method]?.removeFirstOrNull() }?.invoke() ?: Reply.NoConnection("nothing scripted")
        }
        val line = FaceLine(t, t, { _, _, _, _, _ -> Fetched.Lost("not here") })
    }

    private fun ok(fields: Map<String, String?>) = { Reply.Answer(200, null, fields) }
    private fun no(status: Int, code: String) = { Reply.Answer(status, "x", mapOf("code" to code)) }
    private val challenge = ok(mapOf("challenge" to b64.encodeToString(ByteArray(32) { 1 }), "expires_in_s" to "600"))
    private val registered get() = ok(phoneAnswer() + ("phone" to "FFP-0001"))

    /** A registered phone holding the faces of E1 and E2. */
    private fun registeredWithFaces(): Server {
        val s = Server()
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E1", "E2"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
        return s
    }

    @Test
    fun aPhoneRegistersAndHoldsTheFacesOfItsSites() {
        registeredWithFaces()
        assertEquals("FFP-0001", PhoneFaces.held(app)!!.phone)
        assertTrue(PhoneFaces.markable(app))
        assertEquals(listOf(false), key.madeRsa)
    }

    /**
     * P310: a cold start without signal (a new process, the phone restarted, no server) still uses the stored face
     * download's numbers for the face engine, not the values built into the app.
     */
    @Test
    fun aColdStartWithoutSignalUsesTheStoredFaceNumbers() {
        limits = JSONObject(limits).put("match_line", 0.5).put("reregistration_attempts", 4).toString()
        registeredWithFaces()
        com.example.erp.core.FaceNumbers.stored = null // a new process: nothing in memory
        restart()
        assertEquals(0.45, MATCH_AURA, 0.0)
        assertNotNull(PhoneFaces.held(app)) // read from storage only: no server call is set up
        assertEquals(0.5, MATCH_AURA, 0.0)
        assertEquals(4, FAILS_NEEDED)
    }

    /** P310: a wipe (sign-out, withdrawal, key erase) puts the face engine back on the values fixed before. */
    @Test
    fun aWipeForgetsTheStoredFaceNumbers() {
        limits = JSONObject(limits).put("match_line", 0.5).toString()
        registeredWithFaces()
        assertEquals(0.5, MATCH_AURA, 0.0)
        PhoneFaces.wipe(app)
        assertEquals(0.45, MATCH_AURA, 0.0)
    }

    /** Cleanup 2.65 c, h: the held faces are sealed as plain numbers (core HeldFaces), never as a JSON text. */
    @Test
    fun theHeldFacesAreSealedAsPlainNumbersAndAnEarlierJsonFileIsStillRead() {
        registeredWithFaces()
        val key = ByteArray(32) { 7 }
        val opened = com.example.erp.core.Seal.open(key, "faces.sealed", heldFile.readBytes())!!
        assertEquals(setOf("E1", "E2"), com.example.erp.core.HeldFaces.decode(opened)!!.workers.keys)
        // An earlier build's file (JSON text), sealed the same way: still read until the next download.
        val zero = b64.encodeToString(ByteArray(2048))
        val old = """{"version":1,"since":null,"full":true,"model_id":"m","deletions":[],"workers":[{"employee":"E9","employee_name":null,""" +
            """"registration":["$zero"],"adaptive":[]}],"standing":[],"after":null,"next":null}"""
        heldFile.writeBytes(com.example.erp.core.Seal.seal(key, "faces.sealed", old.toByteArray()))
        assertEquals(setOf("E9"), PhoneFaces.faces(app)!!.workers.keys)
        // Damaged bytes: not read, and deleted (as before).
        heldFile.writeBytes(com.example.erp.core.Seal.seal(key, "faces.sealed", byteArrayOf(0, 1, 2)))
        assertNull(PhoneFaces.faces(app))
        assertFalse(heldFile.exists())
    }

    @Test
    fun aWipeInThePageWipesEvenTheShortAnswer() {
        registeredWithFaces()
        var lastSync = false
        var outbox = false
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, _ -> lastSync = true }
        PhoneFaces.onWipe += { outbox = true }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        // The server's exact short answer for a phone that may hold nothing (face_phone.py:622).
        s.on(FacePhone.DOWNLOAD, ok(phoneAnswer(facePart = false, wipe = true) + ("envelope" to null)))
        com.example.erp.app.PhoneReportsTest.seed(app)
        PhoneFaces.contactNow(app, s.line)
        assertFalse("P331: the server's wipe order takes the phone reports", com.example.erp.app.PhoneReportsTest.anyHeld(app))
        assertNull(PhoneFaces.faces(app))
        assertNull(PhoneFaces.held(app))
        assertFalse(key.exists())
        assertTrue("G4: the last sync came first", lastSync)
        assertTrue(outbox)
    }

    @Test
    fun aWipeWhoseRestIsDamagedStillWipes() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(mapOf("phone_state" to JSONObject().put("wipe", true).toString(), "limits" to "{}")))
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun aLastPageThatCameButWasNotKeptDropsTheHeldFaces() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        // The last page, sealed for another phone: served (the server marked it delivered), never kept.
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E3"), version = 10, aadPhone = "FFP-0002")) })
        PhoneFaces.contactNow(app, s.line)
        assertNull("the next download asks for everything", PhoneFaces.faces(app))
        assertNotNull("the registration stays", PhoneFaces.held(app))
    }

    @Test
    fun aLostConnectionBeforeTheLastPageKeepsWhatWasHeld() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E3"), version = 10, next = "E3")) }, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
    }

    @Test
    fun aWipeOnTheWayKeepsNothingTheDownloadBrings() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E9"), version = 10)) })
        // Sign-out (or a withdrawal) while the page is on its way: the key goes; give the test key back to seal with.
        s.onCall = { m -> if (m == FacePhone.DOWNLOAD) { val kept = key.pair; PhoneFaces.wipe(app); key.pair = kept } }
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
        assertNull(PhoneFaces.held(app))
    }

    @Test
    fun aKeyThatCannotReceiveFacesRegistersAgainWithRsa() {
        registeredWithFaces()
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, no(417, "phone_key_unsupported"), { Reply.Answer(200, null, page(listOf("E1"), version = 10)) })
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf(false, true), key.madeRsa)
        assertEquals(setOf("E1"), PhoneFaces.faces(app)!!.workers.keys)
        assertFalse("the waiting captures survive registering again", outbox)
    }

    @Test
    fun aPhoneTheServerForgotOrWhoseKeyIsGoneRegistersAgain() {
        registeredWithFaces()
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, challenge, challenge)
        s.on(FacePhone.REGISTER, registered, registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E5"))) }, { Reply.Answer(200, null, page(listOf("E6"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E5"), PhoneFaces.faces(app)!!.workers.keys)
        // The key lost (the chip reset): the next contact makes a new one and registers again.
        key.pair = null
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        assertEquals(setOf("E6"), PhoneFaces.faces(app)!!.workers.keys)
        assertEquals(3, key.madeRsa.size)
        assertFalse("the waiting captures survive registering again", outbox)
    }

    @Test
    fun aRevokedPhoneWipes() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, no(403, "phone_revoked"))
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
        assertEquals(FacePhone.REVOKED, PhoneFaces.now.value.words)
    }

    /** P331 (owner's review of PR #485): the wipe codes take the phone reports too. */
    @Test
    fun aRevokedPhoneRemovesThePhoneReports() = wipeCodeRemovesThePhoneReports("phone_revoked")

    @Test
    fun aFacePartNotGrantedRemovesThePhoneReports() = wipeCodeRemovesThePhoneReports("face_part_not_granted")

    private fun wipeCodeRemovesThePhoneReports(code: String) {
        registeredWithFaces()
        com.example.erp.app.PhoneReportsTest.seed(app)
        val s = Server()
        s.on(FacePhone.STATUS, no(403, code))
        PhoneFaces.contactNow(app, s.line)
        assertFalse(code, com.example.erp.app.PhoneReportsTest.anyHeld(app))
    }

    @Test
    fun noAnswerForTheDaysLocksWithoutTheKeyOrASignalAndAFreshAnswerUnlocks() {
        registeredWithFaces()
        // P4 (owner, 6 Dec): hidden and locked, nothing deleted: the faces, the registration, the key, the local store
        // (the people, the hand-mark counts) and the captures not yet sent all stay.
        val people = File(Store.folder(app), "people.json").apply { parentFile!!.mkdirs(); writeText("the team's local store") }
        val picks = File(Store.folder(app), "picks.json").apply { writeText("the hand-mark counts") }
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        val token = PhoneFaces.wipeToken()
        Session.lock()
        clock.up += 7 * day - 1 // the same start of the phone: its running time decides
        clock.wall -= 30 * day // a clock set back changes nothing within one start
        assertFalse(PhoneFaces.lockIfTooOld(app))
        clock.up += 1
        PhoneFaces.checkAgeNow(app)
        assertEquals(pastDays, PhoneFaces.now.value.words)
        assertEquals(FilesNow.Kind.STOPPED, PhoneFaces.now.value.kind)
        Session.open(ByteArray(32) { 7 })
        assertTrue(PhoneFaces.lockIfTooOld(app))
        assertNull("matching refused: no faces given", PhoneFaces.faces(app))
        assertFalse(PhoneFaces.markable(app))
        assertTrue("the downloaded faces stay", heldFile.exists())
        assertNotNull("the registration stays", PhoneFaces.held(app))
        assertTrue("the key stays", key.exists())
        assertEquals("the team's local store", people.readText())
        assertEquals("the hand-mark counts", picks.readText())
        assertFalse("rule 7: the captures not yet sent stay until signal returns", outbox)
        assertEquals("a writer of unsent work still writes", "written", PhoneFaces.unlessWiped(token) { "written" })
        // No connection: still locked, and the card says the step, not only "no connection".
        PhoneFaces.contactNow(app, Server().line)
        assertEquals(pastDays, PhoneFaces.now.value.words)
        assertFalse(PhoneFaces.markable(app))
        // The server's next good answer unlocks the same faces: no new registration.
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        assertFalse("no new registration", FacePhone.CHALLENGE in s.calls)
        assertFalse(PhoneFaces.lockIfTooOld(app))
        assertTrue(PhoneFaces.markable(app))
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
    }

    @Test
    fun pastTheDaysAnAnswerThatDoesNotUnlockKeepsTheLock() {
        registeredWithFaces()
        clock.up += 8 * day
        val s = Server()
        s.on(FacePhone.STATUS, no(403, "not_allowed"), ok(mapOf("phone_state" to "{}", "limits" to "{}")))
        PhoneFaces.contactNow(app, s.line) // a refusal: its own sentence, still locked
        assertEquals(FacePhone.refusal("not_allowed"), PhoneFaces.now.value.words)
        assertFalse(PhoneFaces.markable(app))
        assertNull(PhoneFaces.faces(app))
        PhoneFaces.contactNow(app, s.line) // P2: unreadable, still locked
        assertEquals(FacePhone.UNREADABLE, PhoneFaces.now.value.words)
        assertFalse(PhoneFaces.markable(app))
        restart() // a new process after a restart, and no connection
        PhoneFaces.contactNow(app, Server().line)
        assertEquals(pastDays, PhoneFaces.now.value.words)
        assertFalse(PhoneFaces.markable(app))
        assertTrue(PhoneFaces.lockIfTooOld(app))
        assertTrue("nothing deleted", heldFile.exists())
        assertTrue(key.exists())
    }

    @Test
    fun pastTheDaysOnlyTheServersWipeOrASignOutDeletes() {
        registeredWithFaces()
        clock.up += 8 * day
        PhoneFaces.checkAgeNow(app)
        assertTrue(heldFile.exists())
        // The server says wipe (the role ended, the phone removed): the faces, the registration and the key go.
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertFalse(heldFile.exists())
        assertNull(PhoneFaces.held(app))
        assertFalse(key.exists())
        // Locked for the days again, then a sign-out: everything face goes.
        registeredWithFaces()
        clock.up += 8 * day
        PhoneFaces.checkAgeNow(app)
        assertTrue(heldFile.exists())
        FaceKit.forget(app)
        assertFalse(heldFile.exists())
        assertFalse(key.exists())
    }

    /** After a check: locked with its sentence, and nothing deleted. */
    private fun assertLockedNothingDeleted() {
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.markable(app))
        assertFalse(PhoneFaces.lockIfTooOld(app))
        assertNull("locked: no faces to match with", PhoneFaces.faces(app))
        assertEquals(clockLocked, PhoneFaces.now.value.words)
        assertTrue("nothing deleted: the downloaded faces", heldFile.exists())
        assertNotNull("the registration", PhoneFaces.held(app))
        assertTrue("the key", key.exists())
    }

    @Test
    fun aClockBehindAfterARestartLocksAndDeletesNothing() {
        registeredWithFaces()
        clock.boot = 4
        clock.up = 3 * day
        clock.wall += day // one day by the clock, but the phone has run three: the clock is wrong, no more is known
        assertLockedNothingDeleted()
        clock.wall -= 30 * day // even before the answer
        assertLockedNothingDeleted()
    }

    @Test
    fun aClockBehindTheTimeAlreadySeenLocksAndOnlyTheTimeProvenReachesTheDays() {
        registeredWithFaces()
        clock.up += 4 * day
        PhoneFaces.checkAgeNow(app) // four days seen, not yet seven
        assertNotNull(PhoneFaces.faces(app))
        // Restarted: running for one day, and the clock says only two days since the answer (five are proven).
        clock.boot = 4
        clock.up = day
        clock.wall += 2 * day
        assertLockedNothingDeleted()
        // Two more days of running: seven days are proven, whatever the clock says.
        clock.up += 2 * day - 1
        assertLockedNothingDeleted()
        clock.up += 1
        PhoneFaces.checkAgeNow(app)
        assertTrue("locked for the days, not deleted", heldFile.exists())
        assertFalse(PhoneFaces.markable(app))
        assertEquals(pastDays, PhoneFaces.now.value.words)
    }

    @Test
    fun anHonestRestartNeverWipes() {
        registeredWithFaces()
        clock.netAhead = 0 // the network's time came and agrees
        clock.boot = 4 // restarted
        clock.up = 10 * min
        clock.wall += 2 * day
        PhoneFaces.checkAgeNow(app) // the screen's start
        clock.up += min
        clock.wall += min
        PhoneFaces.checkAgeNow(app) // the contact's own check, in the same start
        assertNotNull(PhoneFaces.faces(app))
        assertTrue(PhoneFaces.markable(app))
    }

    @Test
    fun aTimeSeenLateInThisStartCountsOnlyTheRunningTimeSinceThen() {
        registeredWithFaces()
        clock.netAhead = 0
        clock.boot = 4
        clock.up = 2 * 60 * min // two hours after the restart
        clock.wall += 2 * day
        PhoneFaces.checkAgeNow(app)
        clock.up += min
        clock.wall += min
        PhoneFaces.checkAgeNow(app)
        assertNotNull("counting the two hours twice would wipe here", PhoneFaces.faces(app))
        assertTrue(PhoneFaces.markable(app))
    }

    @Test
    fun aClockSetBackEveryMorningStaysLockedAndDeletesNothing() {
        registeredWithFaces()
        val answeredAt = clock.wall
        // Every morning: restarted, the clock set to one hour after the answer, the app opened within ten minutes.
        repeat(20) {
            clock.boot += 1
            clock.up = 10 * min
            clock.wall = answeredAt + 60 * min
            assertLockedNothingDeleted()
        }
    }

    // ---------- B2: the answer's true time is the server's, never the phone's clock ----------

    @Test
    fun anAnswerTakenWithTheClockTenMinutesAheadIsUsableAfterARestartWithNetworkTime() {
        serverAhead = -10 * min // the phone's clock is ten minutes ahead of the true time
        registeredWithFaces()
        restart()
        clock.netAhead = -10 * min // the network's time comes: before the clock's time of the answer plus the running time
        PhoneFaces.checkAgeNow(app)
        assertTrue(PhoneFaces.markable(app))
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
        assertTrue(heldFile.exists())
    }

    @Test
    fun anAnswerTakenWithTheClockThreeHoursBehindIsNotLockedEarly() {
        serverAhead = 3 * 60 * min // the phone's clock is three hours behind the true time
        registeredWithFaces()
        restart(7 * day - 60 * min) // an hour short of the limit in true time; the clock is right from now on
        clock.netAhead = 0
        clock.wall += 3 * 60 * min
        PhoneFaces.checkAgeNow(app)
        assertTrue("six days and 23 hours: against the clock's time of the answer it would be past the limit", PhoneFaces.markable(app))
        assertTrue(heldFile.exists())
        clock.wall += 60 * min // the true limit
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.markable(app))
        assertTrue(heldFile.exists())
        assertEquals(pastDays, PhoneFaces.now.value.words)
    }

    @Test
    fun withoutATrueTimeOfTheAnswerARestartLocksUntilTheNextAnswer() {
        sendsUtc = false // the answer carries no server time, and the phone has no network time either
        registeredWithFaces()
        restart(30 * day)
        clock.netAhead = 0 // the network's time comes: there is nothing trusted to measure it against
        assertLockedNothingDeleted()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        assertTrue("the server's answer unlocks", PhoneFaces.markable(app))
    }

    @Test
    fun withoutTheServersTimeTheNetworkTimeAtTheAnswerIsTheAnchor() {
        sendsUtc = false
        clock.netAhead = 3 * 60 * min // the phone's clock is three hours behind at the answer
        registeredWithFaces()
        restart(7 * day - 60 * min)
        clock.netAhead = 0
        clock.wall += 3 * 60 * min
        assertTrue(PhoneFaces.markable(app))
        clock.wall += 60 * min
        assertTrue(PhoneFaces.lockIfTooOld(app))
        assertFalse(PhoneFaces.markable(app))
    }

    // ---------- S2: the server's own refusal is never hidden by the locked sentence ----------

    @Test
    fun aRefusalOrAnUnreadableAnswerWhileLockedShowsItsOwnSentence() {
        registeredWithFaces()
        restart()
        val s = Server()
        s.on(FacePhone.STATUS, no(403, "not_allowed"), no(503, "attestation_list_stale"), ok(mapOf("phone_state" to "{}", "limits" to "{}")), { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(FacePhone.refusal("not_allowed"), PhoneFaces.now.value.words)
        PhoneFaces.contactNow(app, s.line)
        assertEquals(FacePhone.refusal("attestation_list_stale"), PhoneFaces.now.value.words)
        PhoneFaces.contactNow(app, s.line)
        assertEquals(FacePhone.UNREADABLE, PhoneFaces.now.value.words)
        // No connection: the cause and the step.
        PhoneFaces.contactNow(app, s.line)
        assertEquals(clockLocked, PhoneFaces.now.value.words)
        assertFalse(PhoneFaces.markable(app))
        assertTrue(heldFile.exists())
    }

    @Test
    fun theMarkIsCommittedBeforeAnythingIsDeleted() {
        registeredWithFaces()
        var marked: String? = null
        key.onDelete = { marked = app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).getString("wipe_pending", null) }
        PhoneFaces.wipe(app)
        assertEquals("faces", marked)
        assertNull("and removed last", app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).getString("wipe_pending", null))
    }

    @Test
    fun theFaceFilesStayAtRegisteringAgainAndAtTheTimeLimit() {
        registeredWithFaces()
        val files = File(FaceFiles.dir(app), "files").apply { mkdirs() }
        File(files, "strangers.bin").writeText("x")
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, s.line)
        assertTrue("registering again", files.exists())
        clock.up += 7 * day
        assertTrue(PhoneFaces.lockIfTooOld(app))
        assertTrue("the time limit", files.exists())
    }

    @Test
    fun aContactOfAnEarlierSignInShowsNothing() {
        registeredWithFaces()
        PhoneFaces.now.value = FilesNow(FilesNow.Kind.NONE, "before")
        val s = Server()
        s.on(FacePhone.STATUS, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, FaceLine(s.line.reader, s.line.transport, s.line.fetch) { false })
        assertEquals("before", PhoneFaces.now.value.words)
    }

    @Test
    fun whileTheLastSyncRunsNothingIsMarkedAndTheCardSaysWhy() {
        registeredWithFaces()
        var markable: Boolean? = null
        var words: String? = null
        var signedIn: Boolean? = null
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { c, _, same, _ -> markable = PhoneFaces.markable(c); words = PhoneFaces.now.value.words; signedIn = same() }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertEquals(false, markable)
        assertEquals("Sending the last attendance captures before face work is removed from this phone", words)
        assertEquals(true, signedIn)
    }

    @Test
    fun aDownloadOnItsWayAtSignOutKeepsNothingAndEndsQuietly() {
        FaceFiles.pins = emptyMap()
        var first = true
        val signOut = { name: String, part: File, size: Long -> if (first) { first = false; FaceFiles.deleteAll(app) }; whole(name, part, size) }
        val now = FaceFiles.runNow(app, files(signOut), false, Env())
        assertEquals(FilesNow.Kind.NONE, now.kind)
        assertEquals("", now.words)
        assertTrue(FaceFiles.kept(app).isEmpty())
    }

    /** Locked: not markable, no faces given, the one sentence; and nothing deleted (faces, registration, key, local store, outbox). */
    private fun lockedWithNothingDeleted(check: () -> Unit) {
        registeredWithFaces()
        val local = File(Store.folder(app), "people.json").apply { parentFile!!.mkdirs(); writeText("the team's local store") }
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        clock.up += min // the same start: the running time decides
        clock.wall += min
        assertTrue(PhoneFaces.markable(app))
        restart()
        check()
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.markable(app))
        assertNull("locked: no faces to match with", PhoneFaces.faces(app))
        assertFalse(PhoneFaces.lockIfTooOld(app))
        assertEquals(clockLocked, PhoneFaces.now.value.words)
        assertTrue("nothing deleted: the downloaded faces", heldFile.exists())
        assertNotNull("the registration", PhoneFaces.held(app))
        assertTrue("the key", key.exists())
        assertEquals("the local store that team marking and marking by hand use", "the team's local store", local.readText())
        assertFalse("the captures not yet sent", outbox)
    }

    @Test
    fun aRestartWithoutNetworkTimeLocksAndDeletesNothing() = lockedWithNothingDeleted {}

    @Test
    fun noNetworkTimeSinceTheStartLocksAndDeletesNothing() = lockedWithNothingDeleted { clock.netFails = java.time.DateTimeException("no network time since the start") }

    @Test
    fun aRefusedNetworkTimeLocksAndDeletesNothing() = lockedWithNothingDeleted { clock.netFails = SecurityException("refused") }

    @Test
    fun anyOtherFailureOfTheNetworkTimeLocksAndDeletesNothing() = lockedWithNothingDeleted { clock.netFails = IllegalStateException("the time service is gone") }

    @Test
    fun aRestartWithNetworkTimeWithinTheLimitIsUsableWhateverTheClockSays() {
        registeredWithFaces()
        restart(6 * day)
        clock.netAhead = 0
        PhoneFaces.checkAgeNow(app)
        assertTrue(PhoneFaces.markable(app))
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
        // A tower's wrong time on the clock (two days ahead): the network's own time is "now", not the clock.
        clock.wall += 2 * day
        clock.netAhead = -2 * day
        assertTrue(PhoneFaces.markable(app))
        assertFalse(PhoneFaces.lockIfTooOld(app))
    }

    @Test
    fun aRestartWithNetworkTimePastTheLimitLocks() {
        registeredWithFaces()
        restart(7 * day)
        clock.netAhead = 0
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.markable(app))
        assertNull(PhoneFaces.faces(app))
        assertTrue(heldFile.exists())
        assertNotNull(PhoneFaces.held(app))
        assertEquals(pastDays, PhoneFaces.now.value.words)
    }

    @Test
    fun aClockSetByHandAfterARestartProvesNothingWhateverTheSwitchForAutomaticTime() {
        registeredWithFaces()
        // Off for ten days, restarted without a connection, the clock set by hand to one day after the answer (then
        // automatic time switched on again): the phone's clock and its switch are never asked, so still locked.
        restart(day)
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.markable(app))
        assertNull(PhoneFaces.faces(app))
        assertEquals(clockLocked, PhoneFaces.now.value.words)
        assertTrue(heldFile.exists())
        // The network's own time comes (nine days later than the clock says): ten days are proven, past the limit.
        clock.netAhead = 9 * day
        assertTrue(PhoneFaces.lockIfTooOld(app))
        assertFalse(PhoneFaces.markable(app))
        assertTrue(heldFile.exists())
    }

    @Test
    fun aFreshServerAnswerUnlocksAndTheRunningTimeCountsFromIt() {
        registeredWithFaces()
        restart(day) // automatic time off or on: never asked
        assertFalse(PhoneFaces.markable(app))
        // No connection: still locked, and the card says the step, not only "no connection".
        PhoneFaces.contactNow(app, Server().line)
        assertFalse(PhoneFaces.markable(app))
        assertEquals(clockLocked, PhoneFaces.now.value.words)
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        assertTrue(PhoneFaces.markable(app))
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
        assertEquals(FacePhone.NO_CONNECTION, PhoneFaces.now.value.words)
        // From that answer on the running time of this start counts, whatever the clock: just under the limit, then past it.
        clock.up += 7 * day - 1
        clock.wall -= 30 * day
        assertTrue(PhoneFaces.markable(app))
        clock.up += 1
        assertFalse(PhoneFaces.markable(app))
        assertTrue(PhoneFaces.lockIfTooOld(app))
        assertTrue(heldFile.exists())
    }

    @Test
    fun aPhoneWithoutAStartCountIsLockedUntilTrustedAndNeverWipesInALoop() {
        clock.boot = -1
        val s = Server()
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E1", "E2"))) })
        PhoneFaces.contactNow(app, s.line)
        assertTrue("SF-4: the server's answer unlocks while the app keeps running", PhoneFaces.markable(app))
        repeat(3) {
            // A new process of the app (it cannot know whether the phone restarted): locked without the network's
            // time, and nothing is deleted.
            PhoneFaces.upAtAnswer = null
            clock.up += min
            clock.wall += min
            PhoneFaces.checkAgeNow(app)
            assertFalse(PhoneFaces.markable(app))
            assertNull(PhoneFaces.faces(app))
            assertEquals(clockLocked, PhoneFaces.now.value.words)
            assertTrue(heldFile.exists())
            // The server's next answer unlocks right away, in that process.
            s.on(FacePhone.STATUS, ok(phoneAnswer()))
            PhoneFaces.contactNow(app, s.line)
            assertTrue(PhoneFaces.markable(app))
            assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
        }
        PhoneFaces.upAtAnswer = null
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.markable(app))
        assertEquals(clockLocked, PhoneFaces.now.value.words)
        assertEquals("registered once: no wipe, no registering again", 1, key.madeRsa.size)
        clock.netAhead = 0
        assertTrue("trusted with the network's time", PhoneFaces.markable(app))
        // The proven limit still locks, and deletes nothing.
        clock.netAhead = null
        clock.up += 7 * day
        assertTrue(PhoneFaces.lockIfTooOld(app))
        assertFalse(PhoneFaces.markable(app))
        assertTrue(heldFile.exists())
    }

    // ---------- fix round 3 (SF-1 to SF-4 and the nits) ----------

    private val prefs get() = app.getSharedPreferences("face-phone", Context.MODE_PRIVATE)

    @Test
    fun aStartCountSetBackAfterARestartStaysLocked() {
        registeredWithFaces()
        restart()
        PhoneFaces.checkAgeNow(app) // a check saw the new start
        clock.boot -= 1 // the count reads the answer's again (set back over adb)
        repeat(3) {
            clock.up += min
            PhoneFaces.checkAgeNow(app)
            assertFalse("SF-1: the count alone is not believed, check after check", PhoneFaces.markable(app))
            assertNull(PhoneFaces.faces(app))
        }
        assertEquals(clockLocked, PhoneFaces.now.value.words)
        assertTrue(heldFile.exists())
        // The server's next answer unlocks as ever.
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        assertTrue(PhoneFaces.markable(app))
    }

    @Test
    fun aNewProcessInTheSameStartStaysUsableRightAfterAFreshAnswer() {
        registeredWithFaces()
        restart()
        PhoneFaces.checkAgeNow(app) // locked: the time seen is kept with the new start
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        PhoneFaces.upAtAnswer = null // the app was closed and opened again; the phone was not restarted
        clock.up += min
        assertTrue("the answer's own start and running time are the time seen", PhoneFaces.markable(app))
        clock.up += min
        assertTrue("and after a check kept its time seen", PhoneFaces.markable(app))
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
    }

    @Test
    fun anAnswerWhoseTimeCannotBeKeptDeletesNothingAndANewProcessCountsTheOlderTime() {
        registeredWithFaces()
        val people = File(Store.folder(app), "people.json").apply { parentFile!!.mkdirs(); writeText("the team's local store") }
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        val token = PhoneFaces.wipeToken()
        clock.up += 3 * day
        val stored = prefs.all.toMap() // what storage holds: the older answer's times
        PhoneFaces.committed = { false } // the storage is full
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        // A new process of the app (same start of the phone): only what storage held, never the failed answer's time.
        PhoneFaces.upAtAnswer = null
        prefs.edit().clear().apply {
            for ((k, v) in stored) when (v) {
                is Long -> putLong(k, v)
                is Int -> putInt(k, v)
                is String -> putString(k, v)
                is Boolean -> putBoolean(k, v)
                else -> error("unexpected $k")
            }
        }.commit()
        assertTrue("three days since the older answer", PhoneFaces.markable(app))
        assertEquals("This phone could not keep the faces (no space, or a wipe came meanwhile). It runs again at the next start.", PhoneFaces.now.value.words)
        assertTrue("N-3 (owner, 6 Dec): nothing deleted", heldFile.exists())
        assertNotNull(PhoneFaces.held(app))
        assertTrue(key.exists())
        // The older answer's clock still counts: four more days reach its limit, and the faces lock.
        clock.up += 4 * day
        assertTrue("N-3: the older answer's time counts after a restart of the app", PhoneFaces.lockIfTooOld(app))
        assertFalse(PhoneFaces.markable(app))
        assertTrue(heldFile.exists())
        assertFalse("SF-2, rule 7: the captures not yet sent stay", outbox)
        assertEquals("the wipe count stays: a writer of unsent work still writes", "written", PhoneFaces.unlessWiped(token) { "written" })
        assertEquals("the team's local store", people.readText())
    }

    @Test
    fun facesGiveNothingWithoutAnAnswerKept() {
        registeredWithFaces()
        prefs.edit().remove("answered_at").commit()
        assertTrue(heldFile.exists())
        assertNull("SF-3: as markable says", PhoneFaces.faces(app))
        assertFalse(PhoneFaces.markable(app))
    }

    @Test
    fun facesGiveNothingWhileTheLastSyncRunsBeforeAWipe() {
        registeredWithFaces()
        var given: Any? = "not asked"
        var there = false
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { c, _, _, _ -> there = heldFile.exists(); given = PhoneFaces.faces(c) }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertTrue("the faces were still on the phone then", there)
        assertNull("SF-3", given)
    }

    @Test
    fun facesGiveNothingWhileLockedOrPastTheLimitBeforeAnyCheckDeletes() {
        registeredWithFaces()
        clock.up += 7 * day - 1
        assertNotNull(PhoneFaces.faces(app))
        clock.up += 1 // the limit, and no check has run yet
        assertNull("SF-3: past the limit", PhoneFaces.faces(app))
        assertFalse(PhoneFaces.markable(app))
        assertTrue("nothing deleted by asking", heldFile.exists())
        clock.up -= 1
        restart()
        assertNull("SF-3: locked", PhoneFaces.faces(app))
        assertTrue(heldFile.exists())
    }

    @Test
    fun anEarlierBuildsDropOfTheDownloadsCutShortIsNotFinished() {
        registeredWithFaces()
        val people = File(Store.folder(app), "people.json").apply { parentFile!!.mkdirs(); writeText("the team's local store") }
        var outbox = false
        PhoneFaces.onWipe += { outbox = true }
        val token = PhoneFaces.wipeToken()
        // An earlier build's drop of the downloads (the time limit, storage full) was cut short after its mark.
        prefs.edit().putString("wipe_pending", "downloaded").commit()
        PhoneFaces.checkAgeNow(app)
        assertTrue("nothing deleted for the days or for storage (owner, 6 Dec)", heldFile.exists())
        assertTrue(key.exists())
        assertFalse("only the mark goes", prefs.contains("wipe_pending"))
        assertTrue(prefs.contains("answered_at"))
        assertTrue(PhoneFaces.markable(app))
        assertFalse("no wipe hook", outbox)
        assertEquals("written", PhoneFaces.unlessWiped(token) { "written" })
        assertEquals("the team's local store", people.readText())
    }

    @Test
    fun theTimeLimitKeepsTheFacesTheNameSpellingsTheRsaChoiceAndTheDeviceId() {
        registeredWithFaces()
        val device = PhoneFaces.deviceId(app)
        prefs.edit().putBoolean("rsa_only", true).commit()
        val safe = com.example.erp.app.Safe(app)
        assertTrue(safe.put(FaceKit.SAY_AS, "{\"E1\":\"Baa-laa\"}"))
        clock.up += 7 * day
        PhoneFaces.checkAgeNow(app)
        assertTrue(heldFile.exists())
        assertEquals("{\"E1\":\"Baa-laa\"}", safe.get(FaceKit.SAY_AS))
        assertTrue(prefs.getBoolean("rsa_only", false))
        assertEquals(device, PhoneFaces.deviceId(app))
        safe.remove(FaceKit.SAY_AS)
    }

    @Test
    fun hoursNeverCheckedThenARestartWithTheClockSetBackStayLockedUntilTheProvenLimit() {
        registeredWithFaces()
        restart() // the person sets the clock by hand; no network time comes
        PhoneFaces.checkAgeNow(app) // the first check after the restart: ten minutes proven
        clock.up += 20 * 60 * min // twenty hours with no check
        clock.wall += 20 * 60 * min
        restart()
        clock.wall -= 20 * 60 * min // and the clock set back by those hours: they are not proven, and nothing is gained
        assertLockedNothingDeleted()
        clock.wall -= 60 * min // one more hour back: a clock behind the time proven is only a wrong clock
        assertLockedNothingDeleted()
        // The phone runs on, checked at every start and every evening: the running time alone reaches the limit.
        var days = 0
        while (PhoneFaces.now.value.words != pastDays && days < 20) {
            days++
            restart()
            PhoneFaces.checkAgeNow(app)
            assertFalse(PhoneFaces.markable(app))
            clock.up += day
            clock.wall += day
            PhoneFaces.checkAgeNow(app)
        }
        assertEquals("locked for the days when seven days were proven", 7, days)
        assertTrue("and nothing deleted", heldFile.exists())
        assertFalse(PhoneFaces.markable(app))
    }

    @Test
    fun nothingIsRegisteredForASignInThatEnded() {
        val s = Server()
        s.on(FacePhone.CHALLENGE, challenge)
        PhoneFaces.contactNow(app, FaceLine(s.line.reader, s.line.transport, s.line.fetch) { false })
        assertEquals("not one call", emptyList<String>(), s.calls)
    }

    @Test
    fun aSignInThatEndsDuringTheChallengeMakesNoKeyAndRegistersNothing() {
        val s = Server()
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        PhoneFaces.contactNow(app, endingAt(s, FacePhone.CHALLENGE))
        assertEquals(listOf(FacePhone.CHALLENGE), s.calls)
        assertTrue("no key was made", key.madeRsa.isEmpty())
    }

    @Test
    fun aSignInThatEndsDuringThePhoneCheckDownloadsNothing() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E9"), version = 10)) })
        PhoneFaces.contactNow(app, endingAt(s, FacePhone.STATUS))
        assertEquals(listOf(FacePhone.STATUS), s.calls)
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
    }

    @Test
    fun nothingIsSentForASignInThatEnded() {
        registeredWithFaces()
        val s = Server()
        PhoneFaces.contactNow(app, FaceLine(s.line.reader, s.line.transport, s.line.fetch) { false })
        assertEquals("not one call", emptyList<String>(), s.calls)
    }

    @Test
    fun nothingIsMarkedWhileAHookRunsPastTheCap() {
        PhoneFaces.hookQuietMs = 100
        PhoneFaces.hookCapMs = 200
        registeredWithFaces()
        val running = java.util.concurrent.CountDownLatch(1)
        var markableDuring: Boolean? = null
        var markableAfterCap: Boolean? = null
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { c, _, _, progress ->
            markableDuring = PhoneFaces.markable(c)
            // Runs on past the cap; the interrupt at the cap is ignored on purpose.
            repeat(20) { progress(); try { Thread.sleep(50) } catch (_: InterruptedException) {} }
            markableAfterCap = PhoneFaces.markable(c)
            running.countDown()
        }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertEquals("the wipe came while the hook was still running", 1L, running.count)
        assertFalse("wiped once the cap passed", PhoneFaces.markable(app))
        running.await(5, java.util.concurrent.TimeUnit.SECONDS)
        assertEquals("not markable while the hook runs", false, markableDuring)
        assertEquals("not markable after the cap", false, markableAfterCap)
    }

    @Test
    fun aWipeCutShortIsDoneAgain() {
        registeredWithFaces()
        val files = File(FaceFiles.dir(app), "files").apply { mkdirs() }
        File(files, "strangers.bin").writeText("x")
        // A sign-out's wipe cut short: done again, the face files too (N5).
        app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).edit().putString("wipe_pending", "all").commit()
        PhoneFaces.checkAgeNow(app)
        assertNull(PhoneFaces.faces(app))
        assertFalse(files.exists())
        assertFalse(app.getSharedPreferences("face-phone", Context.MODE_PRIVATE).contains("wipe_pending"))
    }

    @Test
    fun aWriterWithAnOlderTokenWritesNothingAfterAWipe() {
        val token = PhoneFaces.wipeToken()
        assertEquals("written", PhoneFaces.unlessWiped(token) { "written" })
        PhoneFaces.wipe(app)
        assertNull(PhoneFaces.unlessWiped(token) { "written" })
        assertEquals("written", PhoneFaces.unlessWiped(PhoneFaces.wipeToken()) { "written" })
    }

    @Test
    fun aLastSyncWithoutProgressIsNotWaitedForAndOneWithProgressIs() {
        PhoneFaces.hookQuietMs = 200
        PhoneFaces.hookCapMs = 5_000
        registeredWithFaces()
        var finished = false
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, progress -> repeat(12) { Thread.sleep(50); progress() }; finished = true }
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, _ -> Thread.sleep(3_000) }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        val began = System.nanoTime()
        PhoneFaces.contactNow(app, s.line)
        val took = (System.nanoTime() - began) / 1_000_000
        assertTrue("the one that reported progress for 600 ms (beyond the 200 ms quiet limit) finished", finished)
        assertTrue("the silent one was given up after its quiet time: $took ms", took < 2_500)
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun aLastSyncIsStoppedWaitingForAtTheCapEvenWithProgress() {
        PhoneFaces.hookQuietMs = 200
        PhoneFaces.hookCapMs = 500
        registeredWithFaces()
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, progress -> repeat(100) { Thread.sleep(50); progress() } }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        val began = System.nanoTime()
        PhoneFaces.contactNow(app, s.line)
        assertTrue((System.nanoTime() - began) / 1_000_000 < 2_500)
        assertNull(PhoneFaces.faces(app))
    }

    @Test
    fun registeringAgainIsRefusedAfterAWipeDuringTheContact() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, challenge)
        s.onCall = { m -> if (m == FacePhone.STATUS) PhoneFaces.wipe(app) }
        PhoneFaces.contactNow(app, s.line)
        assertFalse("no new registration after the wipe", FacePhone.CHALLENGE in s.calls)
        assertNull(PhoneFaces.held(app))
    }

    @Test
    fun registeringAgainKeepsTheTimeLimitsClock() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, no(417, "phone_not_registered"))
        s.on(FacePhone.CHALLENGE, { Reply.NoConnection("lost") })
        PhoneFaces.contactNow(app, s.line)
        assertNull("the faces went with the registration", PhoneFaces.faces(app))
        clock.up += 7 * day
        assertTrue("the clock of the last answer still counts", PhoneFaces.lockIfTooOld(app))
    }

    @Test
    fun theFaceFilesGoAtSignOutButStayAtAWithdrawal() {
        val files = File(FaceFiles.dir(app), "files").apply { mkdirs() }
        File(files, "strangers.bin").writeText("x")
        FaceKit.withdraw(app)
        assertTrue(files.exists())
        FaceKit.forget(app)
        assertFalse(files.exists())
    }

    @Test
    fun noWipeRightAfterInstall() {
        PhoneFaces.checkAgeNow(app)
        assertFalse(PhoneFaces.lockIfTooOld(app))
        assertFalse(PhoneFaces.markable(app))
    }

    @Test
    fun aThrowingHookNeverStopsTheWipeAndTheLastSyncComesFirst() {
        registeredWithFaces()
        val order = mutableListOf<String>()
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { _, _, _, _ -> order += "last sync"; error("the outbox failed") }
        PhoneFaces.onWipe += { order += "outbox wiped"; error("this one failed too") }
        PhoneFaces.onWipe += { order += "second wipe hook" }
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer(facePart = false, wipe = true)))
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf("last sync", "outbox wiped", "second wipe hook"), order)
        assertNull(PhoneFaces.faces(app))
        assertFalse(PhoneFaces.markable(app))
    }

    @Test
    fun aLockBetweenPagesStopsTheContact() {
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E3"), version = 10, next = "E3")) }, { Reply.Answer(200, null, page(listOf("E4"), version = 10, after = "E3")) })
        s.onCall = { m -> if (m == FacePhone.DOWNLOAD) Session.lock() }
        PhoneFaces.contactNow(app, s.line)
        assertEquals("one page asked, then the lock stopped it", 1, s.calls.count { it == FacePhone.DOWNLOAD })
        Session.open(ByteArray(32) { 7 })
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)!!.workers.keys)
    }

    @Test
    fun registeringAgainWithRsaAfterTheRegisterRefusesTheKey() {
        val s = Server()
        s.on(FacePhone.CHALLENGE, challenge, challenge)
        s.on(FacePhone.REGISTER, no(417, "phone_key_unsupported"), registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E1"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf(false, true), key.madeRsa)
        assertNotNull(PhoneFaces.faces(app))
        // A full wipe (sign-out, another person) asks the chip anew; registering again keeps RSA.
        PhoneFaces.wipe(app)
        s.on(FacePhone.CHALLENGE, challenge)
        s.on(FacePhone.REGISTER, registered)
        s.on(FacePhone.DOWNLOAD, { Reply.Answer(200, null, page(listOf("E1"))) })
        PhoneFaces.contactNow(app, s.line)
        assertEquals(listOf(false, true, false), key.madeRsa)
    }

    @Test
    fun nothingIsRegisteredWhileTheAppIsLocked() {
        Session.lock()
        val s = Server()
        PhoneFaces.contactNow(app, s.line)
        assertEquals(emptyList<String>(), s.calls)
        assertTrue(key.madeRsa.isEmpty())
    }

    // ---------- team marks without signal (TeamMarks; X rows of core TeamOffline.kt) ----------

    private val me = "sup@example.com"

    private fun teamMark(id: String = "capture-0000000000000001", user: String = me, employee: String = "E1") = com.example.erp.core.TeamMark(
        id, "request-0000000000000001", user, employee, "Worker $employee", "SITE-A", "SHIFT-DAY", java.time.LocalDate.of(2026, 12, 6), clock.wall, false,
        "[{\"capture_id\":\"$id\",\"photo\":\"data:image/jpeg;base64,AAAA\"}]", "[]",
    )

    private val marksDir get() = File(app.noBackupFilesDir, "team-marks")

    private fun keep(mark: com.example.erp.core.TeamMark = teamMark()) = TeamMarks.keep(app, mark, PhoneFaces.wipeToken(), 3)

    private fun closingSync() = ok(phoneAnswer() + mapOf("captures" to "[]", "attempts" to "[]"))

    @Test
    fun x29_nothingWaits_oneEmptyCompleteSync_startsTheSyncLimit_onTrueTimesAcrossARestart() {
        PhoneFaces.marksTeam(app, true)
        val first = registeredWithFaces()
        assertTrue("the closing sync was asked", com.example.erp.core.TeamOffline.SYNC in first.calls)
        assertFalse("no answer: never synced", PhoneFaces.syncFresh(app))
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(com.example.erp.core.TeamOffline.SYNC, closingSync())
        PhoneFaces.contactNow(app, s.line)
        val sent = s.args.getValue(com.example.erp.core.TeamOffline.SYNC)
        assertEquals(listOf("true", "[]", "[]"), listOf(sent["complete"], sent["captures"], sent["attempts"]))
        assertTrue(PhoneFaces.syncFresh(app))
        // A restart: without the network's time nothing is proven, so nobody is marked; with it, the limit stands.
        restart()
        assertFalse(PhoneFaces.syncFresh(app))
        clock.netAhead = 0
        assertTrue(PhoneFaces.syncFresh(app))
        // Two days on (by the network's time): past `days_without_sync_stop`, whatever the phone's clock says.
        clock.netAhead = 2 * day
        assertFalse(PhoneFaces.syncFresh(app))
        // A mark waiting: no complete sync is sent.
        clock.netAhead = 0
        assertTrue(keep())
        val t = Server()
        t.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, t.line)
        assertFalse(com.example.erp.core.TeamOffline.SYNC in t.calls)
    }

    @Test
    fun aClosingSyncWithoutAnAnswer_orRefused_startsNothing() {
        PhoneFaces.marksTeam(app, true)
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(com.example.erp.core.TeamOffline.SYNC, ok(phoneAnswer() + mapOf("captures" to "[]")), no(409, "in_progress"))
        PhoneFaces.contactNow(app, s.line)
        assertFalse("an answer without attempts is unreadable", PhoneFaces.syncFresh(app))
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, s.line)
        assertFalse(PhoneFaces.syncFresh(app))
        assertNotNull(PhoneFaces.faces(app))
    }

    @Test
    fun x25_phoneRevoked_onTheSync_wipesAndUploadsNothing() {
        PhoneFaces.marksTeam(app, true)
        registeredWithFaces()
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_revoked"))
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.faces(app))
        assertNull(PhoneFaces.held(app))
        assertEquals(FacePhone.REVOKED, PhoneFaces.now.value.words)
    }

    @Test
    fun aTeamMark_isSealed_keptOnce_andShownAsWaiting() {
        registeredWithFaces()
        assertTrue(keep())
        assertFalse("X10: the same worker, site, shift and day", keep(teamMark(id = "capture-0000000000000002")))
        val file = File(marksDir, "capture-0000000000000001.sealed")
        assertTrue(file.exists())
        assertFalse("sealed: no plain text on the phone", String(file.readBytes(), Charsets.ISO_8859_1).contains("photo"))
        val row = TeamMarks.shown(app, me).single()
        assertEquals(com.example.erp.core.MarkState.WAITING, row.state)
        assertEquals(com.example.erp.core.TeamOffline.WAITING, row.words)
        assertTrue(TeamMarks.anyWaiting(app))
    }

    @Test
    fun x7_pastTheDaysWithoutAnAnswer_theMarksAreHiddenAndLocked_notDeleted() {
        registeredWithFaces()
        assertTrue(keep())
        clock.up += 8 * day
        clock.wall += 8 * day
        assertTrue(TeamMarks.shown(app, me).isEmpty())
        assertTrue("kept, to be sent at the next contact", TeamMarks.anyWaiting(app))
    }

    @Test
    fun x23_anotherPersonSeesNothingOfTheFirst() {
        registeredWithFaces()
        assertTrue(keep())
        assertTrue(TeamMarks.shown(app, "other@example.com").isEmpty())
        assertTrue(TeamMarks.shown(app, null).isEmpty())
    }

    @Test
    fun x26_aKeyErase_takesTheMarksWithTheFaces() {
        registeredWithFaces()
        assertTrue(keep())
        PhoneFaces.wipe(app, files = true)
        assertFalse(TeamMarks.anyWaiting(app))
        assertFalse(marksDir.exists())
    }

    @Test
    fun x27_whileLocked_nothingIsShownOrKept() {
        registeredWithFaces()
        assertTrue(keep())
        Session.lock()
        assertTrue(TeamMarks.shown(app, me).isEmpty())
        assertFalse(keep(teamMark(id = "capture-0000000000000002", employee = "E2")))
        assertTrue("kept", TeamMarks.anyWaiting(app))
        Session.open(ByteArray(32) { 7 })
        assertEquals(1, TeamMarks.shown(app, me).size)
    }

    @Test
    fun aDamagedTeamMark_isNotSent_andARowSaysSo() {
        registeredWithFaces()
        assertTrue(keep())
        // Another key's seal (a file moved in from elsewhere): it does not open.
        File(marksDir, "capture-0000000000000001.sealed").writeBytes(com.example.erp.core.Seal.seal(ByteArray(32) { 9 }, "team-marks/capture-0000000000000001", "{}".toByteArray()))
        val row = TeamMarks.shown(app, me).single()
        assertEquals(com.example.erp.core.TeamOffline.DAMAGED, row.words)
        assertFalse(TeamMarks.anyWaiting(app))
    }

    /** P370: one result that cannot be read never takes the others with it, and is said, once, until OK; also after the next write. */
    @Test
    fun p370_oneUnreadableRow_neverTakesTheOtherResultsWithIt() {
        registeredWithFaces()
        assertTrue(keep())
        val id = "capture-0000000000000001"
        TeamMarks.settle(app, listOf(com.example.erp.core.CaptureAnswer(id, "FC-1", "created", "Checking", null, null, null, null)), PhoneFaces.wipeToken(), clock.wall)
        val rows = File(marksDir, "rows.sealed")
        val key = ByteArray(32) { 7 }
        val text = String(com.example.erp.core.Seal.open(key, "team-marks/rows", rows.readBytes())!!)
        val lost = com.example.erp.core.TeamOffline.RESULT_DAMAGED
        rows.writeBytes(com.example.erp.core.Seal.seal(key, "team-marks/rows", ("[{\"state\":\"FROM_A_LATER_APP\"}," + text.drop(1)).toByteArray()))
        assertEquals(listOf(com.example.erp.core.TeamOffline.CHECKING, lost), TeamMarks.shown(app, me).map { it.words })
        TeamMarks.settle(app, listOf(com.example.erp.core.CaptureAnswer(id, "FC-1", null, "Matched", null, null, null, null)), PhoneFaces.wipeToken(), clock.wall)
        assertEquals(listOf("Recorded for Worker E1.", lost), TeamMarks.shown(app, me).map { it.words })
        TeamMarks.dismiss(app, TeamMarks.shown(app, me).last().captureId)
        assertEquals("Recorded for Worker E1.", TeamMarks.shown(app, me).single().words)
        // The whole list: said as one, and gone with OK.
        rows.writeBytes(com.example.erp.core.Seal.seal(key, "team-marks/rows", "not a list".toByteArray()))
        assertEquals(lost, TeamMarks.shown(app, me).single().words)
        TeamMarks.dismiss(app, TeamMarks.shown(app, me).single().captureId)
        assertTrue(TeamMarks.shown(app, me).isEmpty())
    }

    @Test
    fun checking_thenTheStatesAnswer_recordsIt_andOkClearsTheRow() {
        registeredWithFaces()
        assertTrue(keep())
        val id = "capture-0000000000000001"
        TeamMarks.settle(app, listOf(com.example.erp.core.CaptureAnswer(id, "FC-1", "created", "Checking", null, null, null, null)), PhoneFaces.wipeToken(), clock.wall)
        assertFalse("the photo went with the waiting mark", File(marksDir, "$id.sealed").exists())
        assertEquals(com.example.erp.core.TeamOffline.CHECKING, TeamMarks.shown(app, me).single().words)
        val s = Server()
        val states = JSONArray().put(JSONObject().put("capture_id", id).put("name", "FC-1").put("state", "Matched")).toString()
        assertEquals(listOf(id), com.example.erp.core.TeamOffline.states(mapOf("captures" to states), ::jsonOf)?.map { it.captureId })
        s.on(com.example.erp.core.Requests.CAPTURE_STATES, ok(mapOf("captures" to states)))
        TeamMarks.check(app, s.line, PhoneFaces.wipeToken(), clock.wall)
        assertEquals("[\"$id\"]", s.args.getValue(com.example.erp.core.Requests.CAPTURE_STATES)["capture_ids"])
        assertEquals("Recorded for Worker E1.", TeamMarks.shown(app, me).single().words)
        TeamMarks.dismiss(app, id)
        assertTrue(TeamMarks.shown(app, me).isEmpty())
    }

    // ---------- sending team marks through the one outbox (phase 2, b35's OutboxStore, C12) ----------

    private val outbox get() = com.example.erp.app.OutboxStore.of(app)

    /** The outbox as the app wires it (Account): this person's items, the team's sender. */
    private fun wiredOutbox() = outbox.also {
        it.forget()
        it.user = { me }
        it.senders = mapOf(com.example.erp.core.TeamOffline.SYNC to TeamMarks.Sender(app))
    }

    private fun syncAnswer(vararg captures: JSONObject) = ok(phoneAnswer() + mapOf("captures" to JSONArray(captures.toList()).toString(), "attempts" to "[]"))

    private fun flush(s: Server) = outbox.flush(s.line.transport, s.line.reader, com.example.erp.core.Tracer(), pause = {})

    @Test
    fun aPersonWhoMarksNobody_orAnOpenSession_sendsNoClosingSync() {
        val s = registeredWithFaces()
        assertFalse("HR, admin: no closing sync", com.example.erp.core.TeamOffline.SYNC in s.calls)
        PhoneFaces.marksTeam(app, true)
        TeamMarks.failedCheck()
        val t = Server()
        t.on(FacePhone.STATUS, ok(phoneAnswer()))
        PhoneFaces.contactNow(app, t.line)
        assertFalse("a marking session without signal is open", com.example.erp.core.TeamOffline.SYNC in t.calls)
    }

    @Test
    fun x22_signOut_listsEachMarkNotSent() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        assertEquals("Not sent yet, and erased by signing out: Mark Worker E1 present, without signal.", com.example.erp.app.unsentWords(outbox.waiting, list = true))
        assertNull("no check-in header for a team mark", outbox.pendingCheckIn())
    }

    @Test
    fun x17_tooOldToSend_isNotSent_itsFileGoes_andItsRowSaysWhoRecordsTheDay() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(TeamMarks.keep(app, teamMark(), PhoneFaces.wipeToken(), 0))
        val s = Server()
        flush(s)
        assertTrue("nothing sent", s.calls.isEmpty())
        assertTrue(outbox.waiting.isEmpty())
        assertTrue(outbox.told.isEmpty())
        assertFalse(TeamMarks.anyWaiting(app))
        assertEquals(com.example.erp.core.TeamOffline.tooOldWords("Worker E1"), TeamMarks.shown(app, me).single().words)
    }

    @Test
    fun aKeptMark_isOneOutboxItem_sentWithItsExactBytes_thenChecking() {
        registeredWithFaces()
        wiredOutbox()
        val mark = teamMark()
        assertTrue(keep(mark))
        val item = outbox.waiting.single()
        assertEquals(listOf(mark.requestId, com.example.erp.core.TeamOffline.SYNC, mark.key), listOf(item.id, item.method, item.doc))
        assertEquals("only the capture's ID in the outbox; the photo stays in its own sealed file", mapOf("capture_id" to mark.captureId), item.args)
        assertEquals("Mark Worker E1 present, without signal", item.what)
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, syncAnswer(JSONObject().put("capture_id", mark.captureId).put("result", "created").put("state", "Checking")))
        flush(s)
        val sent = s.args.getValue(com.example.erp.core.TeamOffline.SYNC)
        assertEquals(listOf(mark.requestId, "false", mark.captures, "[]"), listOf(sent["request_id"], sent["complete"], sent["captures"], sent["attempts"]))
        assertEquals("the tracking header is the request ID", mark.requestId, s.tracking.getValue(com.example.erp.core.TeamOffline.SYNC))
        assertTrue(outbox.waiting.isEmpty())
        assertTrue("untold in the outbox: My team's rows tell", outbox.told.isEmpty())
        assertEquals(com.example.erp.core.TeamOffline.CHECKING, TeamMarks.shown(app, me).single().words)
        assertFalse(TeamMarks.anyWaiting(app))
    }

    /**
     * BG-1 (Opus review of 3a36a0bd): a kept mark gets its send copy through TeamMarks.Sender.sendCopy: its sync exactly
     * (photos included), aged from its proven time, only while a token is held; `phone_revoked` takes every team copy.
     */
    @Test
    fun bg1_aKeptMarksSendCopyIsItsSyncAndGoesWhenThePhoneIsRevoked() {
        // The store is one per process and keeps the first test's application (its token is read there): a fresh one.
        com.example.erp.app.OutboxStoreTest.newStore()
        registeredWithFaces()
        wiredOutbox()
        // A phone that tells its boot count (Robolectric does not; without one nothing is copied, cleanup 2.83).
        outbox.phoneClock = { com.example.erp.core.ClockMark(System.currentTimeMillis(), 1_000, 3) }
        val chipBefore = com.example.erp.app.SendSafe.chip
        com.example.erp.app.SendSafe.chip = com.example.erp.app.PlayedChip()
        try {
            assertTrue(com.example.erp.app.SendSafe.ready(app))
            val mark = teamMark()
            assertTrue(keep(mark))
            assertNull("no token: no copy", com.example.erp.app.SendBox.ids(app)?.firstOrNull())
            outbox.remove(mark.requestId)
            TeamMarks.wipe(app)
            assertTrue(com.example.erp.app.SendBox.keepToken(app, com.example.erp.core.SendToken("S".repeat(43), me, System.currentTimeMillis())))
            assertTrue(keep(mark))
            val item = outbox.waiting.single()
            val copy = com.example.erp.app.SendBox.items(app)!!.items.single()
            assertEquals(com.example.erp.core.TeamOffline.syncArgs(PhoneFaces.deviceId(app), mark), copy.args)
            assertEquals("aged from the mark's own time", mark.takenAtMs, copy.madeAt)
            assertEquals("its clocks are the proven time, never the phone's wall clock", PhoneFaces.provenNowMs(app), copy.mark!!.wallMs)
            val s = Server()
            s.on(FacePhone.STATUS, { Reply.Answer(403, "x", mapOf("code" to "phone_revoked")) })
            PhoneFaces.refusedFace(app, Reply.Answer(403, "x", mapOf("code" to "phone_revoked")), PhoneFaces.Asked(PhoneFaces.wipeToken(), me))
            assertTrue("revoked: no team copy left", com.example.erp.app.SendBox.ids(app)!!.isEmpty())
        } finally {
            // The chip as it was before, also when the wipe throws.
            try {
                com.example.erp.app.SendSafe.wipe(app)
                com.example.erp.app.OutboxStoreTest.newStore()
            } finally {
                com.example.erp.app.SendSafe.chip = chipBefore
            }
        }
    }

    /** P216 (S9): the app paused by the server: both marks kept under their IDs with their photos, one request only. */
    @Test
    fun aPausedApp_keepsEveryMark_itsIdAndPhoto_andStopsThePass() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        assertTrue(keep(teamMark(id = "capture-0000000000000002", employee = "E2").copy(requestId = "request-0000000000000002")))
        val ids = outbox.waiting.map { it.id }
        val files = marksDir.listFiles().orEmpty().map { it.name }.sorted()
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, { Reply.Answer(503, com.example.erp.core.SignIn.PAUSED, mapOf("code" to com.example.erp.core.SignIn.CLIENT_REVOKED)) })
        flush(s)
        assertEquals("the pass stops at the first", 1, s.calls.count { it == com.example.erp.core.TeamOffline.SYNC })
        assertEquals("both kept, the same IDs", ids, outbox.waiting.map { it.id })
        assertEquals("no photo deleted", files, marksDir.listFiles().orEmpty().map { it.name }.sorted())
        assertTrue(TeamMarks.anyWaiting(app))
    }

    @Test
    fun x20_limitReachedInTheAnswer_isSentLaterWithANewRequestId_theSameBytes() {
        registeredWithFaces()
        wiredOutbox()
        val mark = teamMark()
        assertTrue(keep(mark))
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, syncAnswer(JSONObject().put("capture_id", mark.captureId).put("result", "refused").put("code", "limit_reached")))
        flush(s)
        val again = outbox.waiting.single()
        assertNotEquals(mark.requestId, again.id)
        assertFalse(again.tried)
        val t = Server()
        t.on(com.example.erp.core.TeamOffline.SYNC, syncAnswer(JSONObject().put("capture_id", mark.captureId).put("result", "created").put("state", "Checking")))
        flush(t)
        val sent = t.args.getValue(com.example.erp.core.TeamOffline.SYNC)
        assertEquals(listOf(again.id, mark.captures), listOf(sent["request_id"], sent["captures"]))
    }

    @Test
    fun aLostAnswer_asksRequestStatusFirst_thenReadsTheFirstAnswerBySendingAgainUnderTheSameId() {
        registeredWithFaces()
        wiredOutbox()
        val mark = teamMark()
        assertTrue(keep(mark))
        flush(Server()) // no connection: noted as tried
        val s = Server()
        s.on(com.example.erp.core.Requests.STATUS, ok(mapOf("state" to "done", "received" to "true")))
        // The server's first answer, given again for the same request ID: recorded, not assumed Checking.
        s.on(com.example.erp.core.TeamOffline.SYNC, ok(phoneAnswer() + mapOf("repeated" to "true", "attempts" to "[]",
            "captures" to JSONArray().put(JSONObject().put("capture_id", mark.captureId).put("result", "created").put("state", "Matched").put("name", "FC-1")).toString())))
        flush(s)
        assertEquals(listOf(com.example.erp.core.Requests.STATUS, com.example.erp.core.TeamOffline.SYNC), s.calls.toList())
        assertEquals(mark.requestId, s.args.getValue(com.example.erp.core.TeamOffline.SYNC)["request_id"])
        assertTrue(outbox.waiting.isEmpty())
        assertEquals("Recorded for Worker E1.", TeamMarks.shown(app, me).single().words)
    }

    @Test
    fun aWholeSyncRefusedForGood_isToldOnItsRow_andTheWipeCodesWipe() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, no(403, "not_your_worker"))
        flush(s)
        assertTrue(outbox.waiting.isEmpty())
        assertEquals("Not recorded for Worker E1: this worker is not one you mark.", TeamMarks.shown(app, me).single().words)
        assertTrue(keep(teamMark(id = "capture-0000000000000002", employee = "E2").copy(requestId = "request-0000000000000002")))
        val t = Server()
        t.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_revoked"))
        flush(t)
        assertNull(PhoneFaces.faces(app))
        assertFalse("refused for good: its photo went", TeamMarks.anyWaiting(app))
        assertTrue(outbox.waiting.isEmpty())
        assertEquals(com.example.erp.core.TeamOffline.removedWords("Worker E2"), outbox.told.single().sentence)
    }

    /**
     * X32 (S7, TM-W1; S7 review): `marks_final` beside the code: told at once on the outbox, never sent again, and the
     * mark itself stays stored (a server mistake must not cost real attendance) until the normal wipes.
     */
    @Test
    fun x32_aMarkThatCanNeverGo_isToldAtOnce_notTriedAgain_andStaysStored() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, { Reply.Answer(403, "x", mapOf("code" to "phone_not_attested", "marks_final" to "true")) })
        flush(s)
        assertTrue("not tried again", outbox.waiting.isEmpty())
        val told = outbox.told.single()
        assertFalse(told.ok)
        assertEquals("Worker E1: this mark can't be sent. Mark the worker again.", told.sentence)
        val row = TeamMarks.shown(app, me).single()
        assertEquals("still stored and shown", "Worker E1: this mark can't be sent. Mark the worker again.", row.words)
        assertFalse("the worker can be marked again", row.open)
        assertFalse("no complete sync waits for it", TeamMarks.anyWaiting(app))
        // Neither a later run nor the mend gives it an outbox item again.
        TeamMarks.Sender(app).mend()
        assertTrue(outbox.waiting.isEmpty())
        val t = Server()
        flush(t)
        assertEquals("nothing sent again", null, t.args[com.example.erp.core.TeamOffline.SYNC])
        // The normal wipe takes it.
        TeamMarks.wipe(app)
        assertTrue(TeamMarks.shown(app, me).isEmpty())
    }

    private val finalFile get() = File(marksDir, "final-capture-0000000000000001.sealed")
    private val finalRow = "Worker E1: this mark can't be sent. Mark the worker again."

    /** Mark E1 without signal (its age limit [limitDays]), refused with `marks_final`; the outbox's clock is trusted. */
    private fun finalMark(limitDays: Int = 3, fresh: Boolean = true) {
        if (fresh) {
            registeredWithFaces()
            wiredOutbox()
        }
        outbox.phoneClock = { com.example.erp.core.ClockMark(clock.wall, clock.up, clock.boot) }
        outbox.keepClock(0)
        assertTrue(TeamMarks.keep(app, teamMark(), PhoneFaces.wipeToken(), limitDays))
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, { Reply.Answer(403, "x", mapOf("code" to "phone_not_attested", "marks_final" to "true")) })
        flush(s)
        assertTrue(finalFile.exists())
    }

    private fun later(ms: Long) {
        clock.wall += ms
        clock.up += ms
    }

    /** X32 (review 1): OK on the row (what My team's OK runs) hides it; the mark itself stays stored. */
    @Test
    fun x32_okHidesTheRow_theMarkStaysStored() {
        finalMark()
        TeamMarks.dismiss(app, "capture-0000000000000001")
        assertTrue("hidden", TeamMarks.shown(app, me).isEmpty())
        assertTrue("still stored", finalFile.exists())
        assertEquals("P370: and named before a sign-out", 1, TeamMarks.finalCount(app))
        TeamMarks.dismiss(app, "capture-0000000000000001")
        assertTrue(TeamMarks.shown(app, me).isEmpty())
        assertTrue(finalFile.exists())
    }

    /** X32 (review 7, recheck 1): it goes at its age limit, also past `wipe_after_days` (7), when My team is never opened. */
    @Test
    fun x32_aFinalMarkGoesAtTheAgeLimit_alsoPastSevenDays() {
        finalMark()
        TeamMarks.Sender(app).mend()
        assertTrue("within its limit it stays", finalFile.exists())
        later(10 * day)
        TeamMarks.Sender(app).mend()
        assertFalse("past the limit: gone, its photo with it", finalFile.exists())
        assertTrue(TeamMarks.shown(app, me).isEmpty())
    }

    /** X32 (recheck 1): `phone_revoked` (a withdrawal) deletes no final mark, which still goes at its age limit. */
    @Test
    fun x32_afterPhoneRevoked_theFinalMarkStays_thenGoesAtItsAgeLimit() {
        finalMark()
        assertTrue(keep(teamMark(id = "capture-0000000000000002", employee = "E2").copy(requestId = "request-0000000000000002")))
        val t = Server()
        t.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_revoked"))
        flush(t)
        assertNull("withdrawn", PhoneFaces.faces(app))
        TeamMarks.Sender(app).mend()
        assertTrue("not deleted by the withdrawal", finalFile.exists())
        later(4 * day)
        TeamMarks.Sender(app).mend()
        assertFalse(finalFile.exists())
    }

    /** X32 (recheck 1): an untrusted clock (a restart since the last start answer) keeps it, hidden. */
    @Test
    fun x32_anUntrustedClock_keepsItHidden() {
        finalMark()
        restart(later = 10 * day)
        TeamMarks.Sender(app).mend()
        assertTrue("not deleted on a clock it cannot trust", finalFile.exists())
        assertTrue("hidden", TeamMarks.shown(app, me).isEmpty())
    }

    /** X32 (recheck 5): past the offline limit (`wipe_after_days`) the row is hidden; within its age limit it stays. */
    @Test
    fun x32_pastTheOfflineLimit_theRowIsHidden_theMarkStays() {
        finalMark(limitDays = 30)
        assertEquals(finalRow, TeamMarks.shown(app, me).single().words)
        later(8 * day)
        TeamMarks.Sender(app).mend()
        assertTrue(finalFile.exists())
        assertTrue("hidden", TeamMarks.shown(app, me).isEmpty())
    }

    /** X32 (recheck 2, 5): a seen mark goes with its final mark, so the same capture refused again is shown. */
    @Test
    fun x32_theSeenMarkGoesWithItsMark() {
        finalMark()
        TeamMarks.dismiss(app, "capture-0000000000000001")
        later(4 * day)
        TeamMarks.Sender(app).mend()
        assertFalse(finalFile.exists())
        finalMark(fresh = false)
        assertEquals("no seen mark left behind", finalRow, TeamMarks.shown(app, me).single().words)
    }

    /** X32 (recheck 2): a seen mark whose final file is gone (any way) is dropped, never left with a name. */
    @Test
    fun x32_aSeenMarkWithoutItsFile_isDropped() {
        finalMark()
        TeamMarks.dismiss(app, "capture-0000000000000001")
        assertTrue(finalFile.delete())
        assertTrue(TeamMarks.shown(app, me).isEmpty())
        finalMark(fresh = false)
        assertEquals(finalRow, TeamMarks.shown(app, me).single().words)
    }

    @Test
    fun afterAWithdrawal_theMarkIsStillSent_theServersCodeDecides_andTheOwnCheckInGoes() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        FaceKit.withdraw(app)
        assertTrue("kept by the withdrawal", TeamMarks.anyWaiting(app))
        val id = "own-0000000000000001"
        val own = com.example.erp.core.Pending(
            id, com.example.erp.core.Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"$id\",\"offline\":true}"), "Check in at Site A, without signal",
            com.example.erp.core.Outbox.ownDoc("SITE-A", java.time.LocalDate.of(2026, 12, 6)), "in|SITE-A|2026-12-06", me, System.currentTimeMillis(),
            com.example.erp.core.Outbox.ONE_DAY_MS, false, "eyJ1Ijoi.AQID",
        )
        assertTrue(outbox.keep(own))
        // A 403 without a code (a gateway): the mark is kept for later; the own check-in still goes.
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, { Reply.Answer(403, "x", emptyMap()) })
        s.on(com.example.erp.core.Attendance.CHECK_IN, { Reply.Answer(200, null, mapOf("name" to "FAE-1")) })
        flush(s)
        assertTrue("sent without a registration: the server decides", com.example.erp.core.TeamOffline.SYNC in s.calls)
        assertTrue(com.example.erp.core.Attendance.CHECK_IN in s.calls)
        assertTrue(TeamMarks.anyWaiting(app))
        assertEquals(listOf(com.example.erp.core.TeamOffline.SYNC), outbox.waiting.map { it.method })
        assertTrue(outbox.told.none { !it.ok })
        // `phone_revoked`: refused for good, told once, its photo gone.
        val t = Server()
        t.on(com.example.erp.core.Requests.STATUS, ok(mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")))
        t.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_revoked"))
        flush(t)
        assertTrue(outbox.waiting.isEmpty())
        assertFalse(TeamMarks.anyWaiting(app))
        assertEquals(com.example.erp.core.TeamOffline.removedWords("Worker E1"), outbox.told.single { !it.ok }.sentence)
        val u = Server()
        flush(u)
        assertTrue("it does not loop", u.calls.isEmpty())
    }

    @Test
    fun aNoAccessWipe_andAKeepAtTheSameTime_neverWaitForEachOther() {
        registeredWithFaces()
        wiredOutbox()
        // Daemon threads with a short wait: a deadlock fails this test, it never holds up the rest.
        val a = kotlin.concurrent.thread(isDaemon = true) {
            repeat(30) { n -> keep(teamMark(id = "capture-00000000000001%02d".format(n), employee = "E$n").copy(requestId = "request-00000000000001%02d".format(n))) }
        }
        val b = kotlin.concurrent.thread(isDaemon = true) { repeat(30) { outbox.forget() } }
        a.join(10_000)
        b.join(10_000)
        assertFalse("no deadlock", a.isAlive || b.isAlive)
        // No worker's name outlives its mark: every team item left has its sealed file.
        assertTrue(outbox.waiting.all { File(marksDir, "${it.args["capture_id"]}.sealed").exists() })
        outbox.forget()
        assertTrue(outbox.waiting.isEmpty())
        assertFalse(TeamMarks.anyWaiting(app))
        assertTrue(marksDir.list().orEmpty().none { it.endsWith(".sealed") })
    }

    @Test
    fun theSendersAnswers_phoneNotRegisteredKeeps_facePartNotGrantedTellsOnce() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        val item = outbox.waiting.single()
        val sender = TeamMarks.Sender(app)
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_not_registered"), no(403, "face_part_not_granted"))
        assertEquals(com.example.erp.core.Settled.Keep(stop = false), sender.send(item, s.line.transport))
        assertTrue(TeamMarks.anyWaiting(app))
        val removed = sender.send(item, s.line.transport) as com.example.erp.core.Settled.Done
        assertEquals(com.example.erp.core.TeamOffline.removedWords("Worker E1"), removed.told.sentence)
        assertFalse(TeamMarks.anyWaiting(app))
        assertEquals("told once: its file went, so the item goes untold", com.example.erp.core.Settled.Replaced(null), sender.send(item, s.line.transport))
    }

    @Test
    fun s2_aRefusalForGoodAfterAWipe_waitsAndTellsNothing() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        val item = outbox.waiting.single()
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_revoked"))
        s.onCall = { if (it == com.example.erp.core.TeamOffline.SYNC) PhoneFaces.countWipe() }
        assertEquals(com.example.erp.core.Settled.Keep(stop = false), TeamMarks.Sender(app).send(item, s.line.transport))
        assertTrue(outbox.told.isEmpty())
    }

    @Test
    fun x24_beforeARoleWipe_aRemovedPhoneUploadsNothing_otherwiseTheMarksGoUp() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        val revoked = Server()
        revoked.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_revoked"))
        TeamMarks.lastSync(app, revoked.line.transport, revoked.line.reader, com.example.erp.core.Tracer(), { true }) {}
        assertEquals("the probe only", 1, revoked.calls.size)
        assertEquals("false", revoked.args.getValue(com.example.erp.core.TeamOffline.SYNC)["complete"])
        assertEquals("[]", revoked.args.getValue(com.example.erp.core.TeamOffline.SYNC)["captures"])
        val ended = Server()
        ended.on(com.example.erp.core.TeamOffline.SYNC, syncAnswer(), syncAnswer(JSONObject().put("capture_id", "capture-0000000000000001").put("result", "created").put("state", "Checking")))
        TeamMarks.lastSync(app, ended.line.transport, ended.line.reader, com.example.erp.core.Tracer(), { true }) {}
        assertEquals(2, ended.calls.size)
        assertTrue(outbox.waiting.isEmpty())
    }

    /** A `face_sync` answer for every capture the call sent: created and checking; [wipe]: the phone's part says wipe. */
    private fun echo(a: Map<String, String?>, wipe: Boolean): Reply {
        val sent = JSONArray(a["captures"] ?: "[]")
        val captures = JSONArray((0 until sent.length()).map { JSONObject().put("capture_id", sent.getJSONObject(it).getString("capture_id")).put("result", "created").put("state", "Checking") })
        return Reply.Answer(200, null, phoneAnswer(facePart = !wipe, wipe = wipe) + mapOf("captures" to captures.toString(), "attempts" to "[]"))
    }

    private fun keepEight() = (1..8).map { n ->
        teamMark(id = "capture-000000000000000$n", employee = "E$n").copy(requestId = "request-000000000000000$n").also { assertTrue(keep(it)) }
    }

    @Test
    fun b1_aWipeOrderedInASyncAnswer_sendsEveryMarkFirst_throughTheRealPath() {
        registeredWithFaces()
        wiredOutbox()
        val marks = keepEight()
        val s = Server()
        // As the app wires it (Account.teamLastSync): the last sync sends through the same server.
        PhoneFaces.beforeRoleWipe += PhoneFaces.LastSync { c, _, same, progress -> TeamMarks.lastSync(c, s.line.transport, s.line.reader, com.example.erp.core.Tracer(), same, progress) }
        s.answer = { method, a ->
            when (method) {
                com.example.erp.core.TeamOffline.SYNC -> echo(a, wipe = true)
                com.example.erp.core.Requests.STATUS -> Reply.Answer(200, null, mapOf("state" to "done", "received" to "true"))
                else -> null
            }
        }
        flush(s)
        PhoneFaces.wipeThread!!.join(30_000)
        val sent = s.every.mapNotNull { it["captures"] }.flatMap { c -> JSONArray(c).let { j -> (0 until j.length()).map { j.getJSONObject(it).getString("capture_id") } } }.toSet()
        assertEquals("every mark went up before the wipe", marks.map { it.captureId }.toSet(), sent)
        assertNull("then the wipe", PhoneFaces.faces(app))
        assertFalse(TeamMarks.anyWaiting(app))
        assertTrue(outbox.waiting.isEmpty())
        val each = s.every.mapNotNull { it["captures"] }.flatMap { c -> JSONArray(c).let { j -> (0 until j.length()).map { j.getJSONObject(it).getString("capture_id") } } }
        assertEquals("each mark sent once, none twice, none lost", marks.map { it.captureId }.sorted(), each.sorted())
    }

    @Test
    fun b2_aWithdrawalKeepsTheMarks_aSignOutOrKeyEraseTakesThem() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        FaceKit.withdraw(app)
        assertNull(PhoneFaces.faces(app))
        assertTrue(TeamMarks.anyWaiting(app))
        assertEquals(1, outbox.waiting.size)
        PhoneFaces.wipe(app, files = true)
        assertFalse(TeamMarks.anyWaiting(app))
        assertFalse(marksDir.exists())
        // `no_access` (Account): the outbox goes, and the marks with it.
        assertTrue(keep())
        assertEquals(1, outbox.forget())
        assertFalse(TeamMarks.anyWaiting(app))
    }

    @Test
    fun b3_aLockWhileSending_keepsTheMarkAndNeverThrows() {
        registeredWithFaces()
        wiredOutbox()
        val mark = teamMark()
        assertTrue(keep(mark))
        val s = Server()
        s.answer = { method, a -> if (method == com.example.erp.core.TeamOffline.SYNC) echo(a, wipe = false).also { Session.lock() } else null }
        flush(s)
        Session.open(ByteArray(32) { 7 })
        assertEquals("kept, sent again next time", 1, outbox.waiting.size)
        assertTrue(File(marksDir, "${mark.captureId}.sealed").exists())
    }

    @Test
    fun b3_aFullStorageWhileSending_keepsTheMarkAndNeverThrows() {
        registeredWithFaces()
        wiredOutbox()
        val mark = teamMark()
        assertTrue(keep(mark))
        // The rows' file cannot be written (as a full storage): a folder with a file in it stands where it goes.
        File(marksDir, "rows.sealed").apply { mkdirs() }.resolve("x").writeText("x")
        val s = Server()
        s.answer = { method, a ->
            when (method) {
                com.example.erp.core.TeamOffline.SYNC -> echo(a, wipe = false)
                com.example.erp.core.Requests.STATUS -> Reply.Answer(200, null, mapOf("state" to "done", "received" to "true"))
                else -> null
            }
        }
        flush(s)
        assertEquals(1, outbox.waiting.size)
        assertTrue(File(marksDir, "${mark.captureId}.sealed").exists())
        File(marksDir, "rows.sealed").deleteRecursively()
        flush(s)
        assertTrue(outbox.waiting.isEmpty())
        assertEquals(com.example.erp.core.TeamOffline.CHECKING, TeamMarks.shown(app, me).single().words)
    }

    @Test
    fun b4_aMarkWithoutItsOutboxItem_getsItAgain_andIsSent_andHalfWritesGo() {
        registeredWithFaces()
        wiredOutbox()
        val mark = teamMark()
        assertTrue(keep(mark))
        outbox.remove(mark.requestId) // as a stop between the two writes
        File(marksDir, "capture-0000000000000009.sealed.new").writeText("half")
        assertTrue(outbox.waiting.isEmpty())
        val s = Server()
        s.answer = { method, a -> if (method == com.example.erp.core.TeamOffline.SYNC) echo(a, wipe = false) else null }
        flush(s)
        assertEquals(mark.requestId, s.args.getValue(com.example.erp.core.TeamOffline.SYNC)["request_id"])
        assertFalse(TeamMarks.anyWaiting(app))
        assertFalse(File(marksDir, "capture-0000000000000009.sealed.new").exists())
    }

    @Test
    fun b4_aMarkNotReadableNow_keepsItsItem() {
        registeredWithFaces()
        wiredOutbox()
        val mark = teamMark()
        assertTrue(keep(mark))
        val item = outbox.waiting.single()
        val sender = TeamMarks.Sender(app)
        Session.lock()
        assertEquals(com.example.erp.core.Settled.Keep(stop = true), sender.send(item, Server().line.transport))
        Session.open(ByteArray(32) { 7 })
        // The storage cannot read it now (a folder stands in its place for the test): kept, nothing sent.
        val file = File(marksDir, "${mark.captureId}.sealed")
        val bytes = file.readBytes()
        file.delete()
        file.resolve("x").apply { parentFile!!.mkdirs() }.writeText("x")
        val s = Server()
        assertEquals(com.example.erp.core.Settled.Keep(stop = false), sender.send(item, s.line.transport))
        assertTrue(s.calls.isEmpty())
        file.deleteRecursively()
        file.writeBytes(bytes)
        assertEquals(1, outbox.waiting.size)
        assertEquals(com.example.erp.core.TeamOffline.WAITING, TeamMarks.shown(app, me).single().words)
    }

    /** OB5: "not signed in" to one mark holds that mark; no signal stops the run. */
    @Test
    fun ob5_aMarkAnsweredNotSignedIn_holdsOnlyItself() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        val item = outbox.waiting.single()
        val s = Server()
        for (status in listOf(401, 302)) {
            s.answer = { _, _ -> Reply.Answer(status) }
            assertEquals(com.example.erp.core.Outbox.NOT_SIGNED_IN, TeamMarks.Sender(app).send(item, s.line.transport))
        }
        s.answer = { _, _ -> Reply.NoConnection("none") }
        assertEquals(com.example.erp.core.Settled.Keep(stop = true), TeamMarks.Sender(app).send(item, s.line.transport))
        assertTrue(TeamMarks.anyWaiting(app))
    }

    @Test
    fun x17_aPhoneClockSetAhead_neverAgesAMarkOut() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        clock.wall += 30 * day // the wall clock only: the true time has not moved
        val s = Server()
        s.answer = { method, a -> if (method == com.example.erp.core.TeamOffline.SYNC) echo(a, wipe = false) else null }
        flush(s)
        assertTrue("sent, not aged out", com.example.erp.core.TeamOffline.SYNC in s.calls)
        assertEquals(com.example.erp.core.TeamOffline.CHECKING, TeamMarks.shown(app, me).single().words)
    }

    @Test
    fun theMarkingSession_closesAfterThirtyMinutes() {
        assertFalse(TeamMarks.markingNow())
        TeamMarks.failedCheck()
        assertTrue(TeamMarks.markingNow())
        TeamMarks.lastFailedCheck = System.nanoTime() / 1_000_000 - 31 * 60_000L
        assertFalse(TeamMarks.markingNow())
    }

    @Test
    fun x8_aPhoneThatNeverSentItsClosingSync_saysToOpenMyTeamWithSignal() {
        registeredWithFaces()
        assertEquals(PhoneFaces.NEVER_SYNCED, PhoneFaces.stopWords(app))
        PhoneFaces.marksTeam(app, true)
        val s = Server()
        s.on(FacePhone.STATUS, ok(phoneAnswer()))
        s.on(com.example.erp.core.TeamOffline.SYNC, closingSync())
        PhoneFaces.contactNow(app, s.line)
        assertNull(PhoneFaces.stopWords(app))
        clock.netAhead = 2 * day
        assertNotEquals("past the days: never the first-time sentence", PhoneFaces.NEVER_SYNCED, PhoneFaces.stopWords(app))
    }

    // ---------- the face files (FaceFiles.runNow) ----------

    private class Env(var free: Long = 10_000_000_000, var online: Boolean = true, var metered: Boolean = false) : FilesEnv {
        override fun free(dir: File) = free
        override fun online(context: Context) = online
        override fun metered(context: Context) = metered
    }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }
    private val bodies = FaceAddon.ENGINE.associateWith { "file $it".toByteArray() }

    private fun manifest(extra: Map<String, ByteArray> = emptyMap()): Map<String, String?> {
        val rows = JSONArray()
        for ((n, b) in bodies + extra) rows.put(JSONObject().put("name", n).put("kind", "face").put("version", "1").put("size", b.size).put("sha256", sha(b)).put("required", true))
        return mapOf("face_part" to "true", "files" to rows.toString())
    }

    private fun files(fetch: (String, File, Long) -> Fetched, fields: Map<String, String?> = manifest()): FaceLine {
        val t = Transport { _, _, _ -> Reply.Answer(200, null, fields) }
        return FaceLine(t, t, { _, args, part, size, _ -> fetch(args["name"]!!, part, size) })
    }

    private val whole = { name: String, part: File, _: Long -> part.writeBytes(bodies.getValue(name)); Fetched.Whole }

    @Test
    fun filesAreFetchedCheckedAndKept() {
        FaceFiles.pins = emptyMap()
        val now = FaceFiles.runNow(app, files(whole), mobileData = false, Env())
        assertEquals(FilesNow.Kind.READY, now.kind)
        assertTrue(FaceFiles.ready(app))
        assertEquals(bodies.getValue("strangers.bin").size, FaceFiles.raw(app, "strangers.bin").size)
        assertTrue("kept apart from the record", File(FaceFiles.dir(app), "files/strangers.bin").exists())
    }

    @Test
    fun aFileWithAnotherSumIsDeletedNotKept() {
        FaceFiles.pins = emptyMap()
        val now = FaceFiles.runNow(app, files({ _, part, size -> part.writeBytes(ByteArray(size.toInt())); Fetched.Whole }), false, Env())
        assertEquals(FaceAddon.DAMAGED, now.words)
        assertFalse(FaceFiles.ready(app))
    }

    @Test
    fun tooLittleSpaceOrMobileDataStopsBeforeAnything() {
        FaceFiles.pins = emptyMap()
        var asked = 0
        val counting = { name: String, part: File, size: Long -> asked++; whole(name, part, size) }
        assertTrue(FaceFiles.runNow(app, files(counting), false, Env(free = 1)).words.startsWith("The face files need"))
        assertEquals(FilesNow.Kind.ASK_DATA, FaceFiles.runNow(app, files(counting), false, Env(metered = true)).kind)
        assertEquals(0, asked)
        assertEquals("the person chose mobile data", FilesNow.Kind.READY, FaceFiles.runNow(app, files(counting), true, Env(metered = true)).kind)
    }

    @Test
    fun aRangeRefusedIsAskedOnceMoreFromTheStartThenStops() {
        FaceFiles.pins = emptyMap()
        var refusals = 1
        val once = { name: String, part: File, size: Long -> if (refusals-- > 0) Fetched.RangeRefused else whole(name, part, size) }
        assertEquals(FilesNow.Kind.READY, FaceFiles.runNow(app, files(once), false, Env()).kind)
        FaceFiles.deleteAll(app)
        assertEquals(FaceAddon.DAMAGED, FaceFiles.runNow(app, files({ _, _, _ -> Fetched.RangeRefused }), false, Env()).words)
    }

    @Test
    fun aMoveToMobileDataAfterTheFirstFileStopsAndAsks() {
        FaceFiles.pins = emptyMap()
        val env = Env()
        var asked = 0
        val switching = { name: String, part: File, size: Long -> asked++; env.metered = true; whole(name, part, size) }
        val now = FaceFiles.runNow(app, files(switching), false, env)
        assertEquals(FilesNow.Kind.ASK_DATA, now.kind)
        assertEquals(1, asked)
        assertTrue(now.done > 0)
    }

    /** P331 (the review of b33d59e38): the sign-in ends (a sign-out is asked for) while a file comes: no further file is asked for. */
    @Test
    fun p331_noFurtherFileOnceTheSignInEnds() {
        FaceFiles.pins = emptyMap()
        var same = true
        var asked = 0
        val line = files({ name, part, size -> asked++; same = false; whole(name, part, size) })
        val now = FaceFiles.runNow(app, FaceLine(line.reader, line.transport, line.fetch) { same }, false, Env())
        assertEquals(1, asked)
        assertEquals(FilesNow.Kind.NONE to "", now.kind to now.words)
    }

    @Test
    fun aWholeThatIsShortIsDamaged() {
        FaceFiles.pins = emptyMap()
        val now = FaceFiles.runNow(app, files({ _, part, _ -> part.writeBytes("x".toByteArray()); Fetched.Whole }), false, Env())
        assertEquals(FaceAddon.DAMAGED, now.words)
    }

    @Test
    fun aPartOfAnOlderFileIsNeverContinued() {
        FaceFiles.pins = emptyMap()
        val parts = File(FaceFiles.dir(app), "parts").apply { mkdirs() }
        val old = File(parts, "${"0".repeat(64)}.part").apply { writeText("older file") }
        val started = mutableListOf<Long>()
        FaceFiles.runNow(app, files({ name, part, size -> started += part.length(); whole(name, part, size) }), false, Env())
        assertFalse(old.exists())
        assertTrue("every file asked from its own start", started.all { it == 0L })
    }

    @Test
    fun aFileNoLongerListedIsDeleted() {
        FaceFiles.pins = emptyMap()
        val old = mapOf("old.bin" to "old".toByteArray())
        FaceFiles.runNow(app, files({ name, part, _ -> part.writeBytes((bodies + old).getValue(name)); Fetched.Whole }, manifest(old)), false, Env())
        assertTrue(FaceFiles.kept(app).containsKey("old.bin"))
        assertEquals(FilesNow.Kind.READY, FaceFiles.runNow(app, files(whole), false, Env()).kind)
        assertFalse(FaceFiles.kept(app).containsKey("old.bin"))
        assertFalse(File(FaceFiles.dir(app), "files/old.bin").exists())
    }

    // ---------- an order to delete is matched to its call ----------

    private val orders get() = listOf(no(403, "phone_revoked"), no(403, "face_part_not_granted"), ok(phoneAnswer(facePart = false, wipe = true) + mapOf("captures" to "[]", "attempts" to "[]")))

    /** Each order as the answer to [me]'s kept mark; [during] runs while that call is on its way, then [then]. */
    private fun orders(during: () -> Unit, then: () -> Unit) {
        try {
            for (order in orders) {
                PhoneFaces.wipe(app, files = true)
                registeredWithFaces()
                wiredOutbox()
                assertTrue(keep())
                val s = Server()
                s.on(com.example.erp.core.TeamOffline.SYNC, order)
                s.onCall = { if (it == com.example.erp.core.TeamOffline.SYNC) { s.onCall = {}; during() } }
                flush(s)
                assertTrue(com.example.erp.core.TeamOffline.SYNC in s.calls)
                PhoneFaces.wipeThread?.join(10_000)
                then()
            }
        } finally {
            outbox.user = { me }
        }
    }

    /** The faces made anew for [next]. */
    private fun newFacesFor(next: String) {
        PhoneFaces.wipe(app, files = true)
        outbox.user = { next }
        registeredWithFaces()
    }

    @Test
    fun anOrderToDeleteIsMatchedToItsCall() = orders({ newFacesFor("next@example.com") }) {
        assertEquals(setOf("E1", "E2"), PhoneFaces.faces(app)?.workers?.keys)
        assertNotNull(PhoneFaces.held(app))
    }

    @Test
    fun anOrderToDeleteIsObeyedAfterSigningInAgain() = orders({ newFacesFor(me) }) {
        assertNull(PhoneFaces.faces(app))
        assertNull(PhoneFaces.held(app))
    }

    @Test
    fun aRefusalWithAnOrderToDeleteIsObeyedAlsoAfterALock() {
        registeredWithFaces()
        wiredOutbox()
        assertTrue(keep())
        val s = Server()
        s.on(com.example.erp.core.TeamOffline.SYNC, no(403, "phone_revoked"))
        s.onCall = { if (it == com.example.erp.core.TeamOffline.SYNC) Session.lock() }
        flush(s)
        Session.open(ByteArray(32) { 7 })
        assertNull(PhoneFaces.faces(app))
        assertNull(PhoneFaces.held(app))
    }

    /** The phone's own check: its order is matched the same way (here by the phone reports). */
    @Test
    fun anOrderOnThePhonesCheckIsMatchedToItsCall() {
        try {
            for (next in listOf("next@example.com", me)) for (order in orders) {
                PhoneFaces.wipe(app, files = true)
                registeredWithFaces()
                wiredOutbox()
                val s = Server()
                s.on(FacePhone.STATUS, order)
                s.onCall = {
                    PhoneFaces.wipe(app, files = true)
                    outbox.user = { next }
                    com.example.erp.app.PhoneReportsTest.seed(app)
                }
                PhoneFaces.contactNow(app, s.line)
                assertEquals(next, next != me, com.example.erp.app.PhoneReportsTest.anyHeld(app))
            }
        } finally {
            outbox.user = { me }
            com.example.erp.app.PhoneReports.forget(app)
        }
    }

    /** The phone reports and the send copies go in one step with the look. */
    @Test
    fun anOrderToDeleteIsDoneInOneStep() {
        val lockBefore = com.example.erp.app.PhoneReports.lock
        val chipBefore = com.example.erp.app.SendSafe.chip
        val chip = com.example.erp.app.PlayedChip()
        val waiting = mutableListOf<Thread>()
        /** True while the lock is held. */
        fun held(): Boolean = kotlin.concurrent.thread { PhoneFaces.unlessWiped(-1) {} }.let { waiting += it; it.join(200); it.isAlive }
        val reports = mutableListOf<Boolean>()
        val copies = mutableListOf<Boolean>()
        try {
            registeredWithFaces()
            com.example.erp.app.SendSafe.chip = chip
            assertTrue(com.example.erp.app.SendSafe.ready(app))
            assertTrue(com.example.erp.app.SendBox.keepToken(app, com.example.erp.core.SendToken("S".repeat(43), me, System.currentTimeMillis())))
            assertTrue(com.example.erp.app.SendBox.keep(app, com.example.erp.core.Pending("req-0000000000000001", com.example.erp.core.TeamOffline.SYNC, emptyMap(), "", "team|E1", "team|E1", me, System.currentTimeMillis())))
            com.example.erp.app.PhoneReports.lock = object : com.example.erp.app.PhoneReports.Lock by com.example.erp.app.PlayedReportLock() {
                override fun forget(): Boolean {
                    reports += held()
                    return true
                }
            }
            chip.onUnwrap = { copies += held() }
            PhoneFaces.refusedFace(app, no(403, "face_part_not_granted")(), PhoneFaces.Asked(PhoneFaces.wipeToken(), me))
            chip.onUnwrap = {}
            assertTrue("reports: $reports", reports.isNotEmpty() && reports.all { it })
            assertTrue("copies: $copies", copies.isNotEmpty() && copies.all { it })
            assertTrue(com.example.erp.app.SendBox.ids(app)!!.isEmpty())
        } finally {
            waiting.forEach { it.join(10_000) }
            chip.onUnwrap = {}
            com.example.erp.app.PhoneReports.lock = lockBefore
            try {
                com.example.erp.app.SendSafe.wipe(app)
            } finally {
                com.example.erp.app.SendSafe.chip = chipBefore
            }
        }
    }

    /** The face calls of the attendance screens, each refused with the order to delete; [during] runs while it is on its way. */
    private fun screenOrders(during: () -> Unit, then: (String) -> Unit) {
        var onCall = {}
        val refuse = Transport { _, _, _ -> onCall(); no(403, "face_part_not_granted")() }
        val server = com.example.erp.app.ServerAttendance(refuse, refuse, com.example.erp.core.Tracer(), withdrawFace = { com.example.erp.app.faceOrder(app) })
        val calls = mapOf<String, () -> Unit>(
            "identify" to { server.identify("S1", "data:x", "att-1", null, emptyList()) },
            "face_sites" to { server.facePeople(null, "ME") },
            "face_people" to { server.facePeople(listOf("S1"), "ME") },
            "save" to { server.saveFace(com.example.erp.core.FaceRegistration.ENROL, mapOf("employee" to "E1", "request_id" to "r1")) },
        )
        try {
            for ((name, call) in calls) {
                PhoneFaces.wipe(app, files = true)
                outbox.user = { me }
                registeredWithFaces()
                assertNotNull(name, PhoneFaces.held(app))
                onCall = during
                call()
                then(name)
            }
        } finally {
            outbox.user = { me }
        }
    }

    @Test
    fun anOrderOnAScreensCallIsMatchedToItsCall() = screenOrders({ newFacesFor("next@example.com") }) {
        assertEquals(it, setOf("E1", "E2"), PhoneFaces.faces(app)?.workers?.keys)
        assertNotNull(it, PhoneFaces.held(app))
    }

    /** Nothing happened meanwhile, the same person signed in again, or the app locked: obeyed. */
    @Test
    fun anOrderOnAScreensCallIsObeyedWhenItMatches() {
        for (during in listOf<() -> Unit>({}, { newFacesFor(me) }, { Session.lock() })) screenOrders(during) {
            Session.open(ByteArray(32) { 7 })
            assertNull(it, PhoneFaces.faces(app))
            assertNull(it, PhoneFaces.held(app))
        }
    }
}
