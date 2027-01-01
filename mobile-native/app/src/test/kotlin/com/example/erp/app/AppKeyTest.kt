package com.example.erp.app

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyPermanentlyInvalidatedException
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.OtherApprovals
import com.example.erp.core.SignedDecision
import com.example.erp.core.WebAuthn
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.ProviderException
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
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
import org.robolectric.shadows.ShadowLooper.idleMainLooper

/**
 * One test per app row of the path table in `AppKey.kt` (PK15-PK24, PK28-PK33), against a software chip: the computer has no
 * key store. Only a real phone shows the attestation chain, StrongBox, the fingerprint question and the chip
 * destroying a key when a fingerprint is added.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AppKeyTest {
    private val app = RuntimeEnvironment.getApplication()
    private val chip = SoftChip()
    private var lockKey = true
    private val rp = "example.com"
    private val web = "https://$rp"
    private val scope = KeyScope.of(rp)!!
    private var scopeInUse: KeyScope? = scope
    private var clock = 7L
    /** b109: the key the sign-up names as this person's enrolled one (`SignupStore.enrolledKey`); [registered] sets it. */
    private var owned: ByteArray? = null
    private val key = AppKey(app, chip, lockReady = { lockKey }, owner = { owned }, scope = { scopeInUse }, now = { clock })
    private var asked = 0
    private val titles = mutableListOf<String>()

    /** A match: the stand-in for one real fingerprint. */
    private val touch: AskFingerprint = { title, signature, done, onMatch ->
        asked++
        titles += title
        done(onMatch(signature))
    }
    private val cancel: AskFingerprint = { _, _, done, _ ->
        asked++
        done(LockResult.Cancelled)
    }

    @Before
    fun clean() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        java.io.File(app.noBackupFilesDir, AppKey.COUNTERS).delete()
        java.io.File(app.noBackupFilesDir, AppKey.COUNTERS + ".new").delete()
    }

    private fun create(user: ByteArray = byteArrayOf(1), algorithms: List<Long> = listOf(-7L), excluded: List<ByteArray> = emptyList()) =
        CreateRequest.own(scope, rp, web, ByteArray(32) { 1 }, user, algorithms, excluded)!!
    private fun get(vararg allow: ByteArray) = GetRequest.own(scope, rp, web, ByteArray(32) { 2 }, allow.toList())!!

    private fun make(user: ByteArray = byteArrayOf(1), ask: AskFingerprint = touch, request: CreateRequest = create(user)): KeyOutcome<Created> {
        var result: KeyOutcome<Created>? = null
        key.makeCredential(request, ask) { result = it }
        return result!!
    }

    /** Made, and the server took it (the route's upload succeeded). */
    private fun registered(user: ByteArray = byteArrayOf(1)): Created =
        (make(user) as KeyOutcome.Done).value.also { assertTrue(key.confirmed(it.credentialId)); owned = it.credentialId }

    private fun signIn(request: GetRequest, ask: AskFingerprint = touch, title: String = AppKey.SIGN, route: AppKey.Route = AppKey.Route.OWN, with: AppKey = key): KeyOutcome<com.example.erp.core.Asserted> {
        var result: KeyOutcome<com.example.erp.core.Asserted>? = null
        with.getAssertion(request, ask, title, route) { result = it }
        if (result == null) pausePasses()
        return result!!
    }

    /** The time between the two looks at a key called destroyed at its use ([ChipKey.use]). */
    private fun pausePasses() = idleMainLooper(ChipKey.LOOK_AGAIN_MS, java.util.concurrent.TimeUnit.MILLISECONDS)

    /** The counter inside the signed authenticator data (bytes 33 to 36, big-endian). */
    private fun counterOf(signed: com.example.erp.core.Asserted): Long = signed.authenticatorData.copyOfRange(33, 37).fold(0L) { n, b -> (n shl 8) or (b.toLong() and 0xFF) }

    /** Signs [payload] as a document's `signed` part (base64url without padding), as every caller does (CI-2). */
    private fun signed(purpose: AppKey.Purpose, payload: ByteArray, ask: AskFingerprint = touch): KeyOutcome<ByteArray> = signedText(purpose, WebAuthn.b64url(payload), ask)

    private fun signedText(purpose: AppKey.Purpose, signed: String, ask: AskFingerprint = touch): KeyOutcome<ByteArray> {
        var result: KeyOutcome<ByteArray>? = null
        key.sign(purpose, signed, ask, "Sign your check-in") { result = it }
        return result!!
    }

    @Test
    fun pk35APayloadIsSignedUnderItsPurposeByTheConfirmedKeyAfterTheFingerprint() {
        val payload = """{"site":"SITE-A"}""".toByteArray()
        assertEquals("no key yet", KeyOutcome.Gone, signed(AppKey.Purpose.CHECK_IN, payload))
        val made = registered()
        val signature = (signed(AppKey.Purpose.CHECK_IN, payload) as KeyOutcome.Done).value
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(made.credentialId)]!!
        assertTrue("ECDSA P-256 over the prefix, then the decoded payload", verify(pair, "unformat-check-in-v1\n".toByteArray() + payload, signature))
        assertEquals("Sign your check-in", titles.last())
        assertEquals(KeyOutcome.Cancelled, signed(AppKey.Purpose.CHECK_IN, payload, cancel))
    }

    /** CI-2: a `signed` part that is not base64url without padding is never signed, and no fingerprint is asked. */
    @Test
    fun pk35ASignedPartThatIsNotBase64UrlIsNotSigned() {
        registered()
        val asked = titles.size
        for (bad in listOf("eyJhIjoxfQ==", "eyJhIjoxfQ+", "not base64!", "eyJhIjoxfR")) {
            val outcome = signedText(AppKey.Purpose.CHECK_IN, bad)
            assertEquals(bad, AppKey.NOT_A_DOCUMENT, (outcome as KeyOutcome.Trouble).sentence)
        }
        assertEquals("no fingerprint asked", asked, titles.size)
    }

    /** P172 (core Attendance O31): the check-in's `signed` signed by the key verifies over the contract's input. */
    @Test
    fun pk35TheSignedCheckInVerifiesOverTheContractsInput() {
        assertEquals(com.example.erp.core.Attendance.CHECK_IN_PREFIX, AppKey.Purpose.CHECK_IN.prefix)
        val made = registered()
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(made.credentialId)]!!
        val fields = com.example.erp.core.Attendance.checkInFields(
            "SITE-A", com.example.erp.core.PlaceRead.Fix(17.0, 78.0, 12.0, java.time.LocalDateTime.of(2026, 12, 6, 9, 0)), "data:image/jpeg;base64,AAAA",
            "req-0000000000000001", 0, com.example.erp.core.CueSeen(com.example.erp.core.Cue.BLINK, "cue-1"),
        )
        val signedText = com.example.erp.core.Attendance.signed("a@example.com", fields)!!
        val signature = (signedText(AppKey.Purpose.CHECK_IN, signedText) as KeyOutcome.Done).value
        val json = java.util.Base64.getUrlDecoder().decode(signedText)
        assertTrue("CI-2: over the prefix and the decoded JSON bytes", verify(pair, "unformat-check-in-v1\n".toByteArray() + json, signature))
        assertTrue(verify(pair, com.example.erp.core.Attendance.signatureInput(signedText)!!, signature))
        assertFalse("never over the ASCII of `signed`", verify(pair, ("unformat-check-in-v1\n" + signedText).toByteArray(Charsets.US_ASCII), signature))
    }

    /** Second review, S3: the sign-in key never signs bytes the caller chose freely, so never a sign-in's bytes. */
    @Test
    fun pk35WhatIsSignedAlwaysStartsWithOneOfItsFixedPrefixes() {
        assertEquals(
            listOf(
                "unformat-check-in-v1\n", "unformat-boundary-v1\n",
                // P298: a zone's fence drawn on the map (the server's DRAWN_CONTEXT).
                "unformat-drawn-zone-v1\n",
                // BG-6 (the owner's contract 4aec240c266b): the four late-save signatures.
                "unformat-late-self-correct-v1\n", "unformat-late-self-check-out-v1\n", "unformat-late-task-add-v1\n", "unformat-late-task-act-v1\n",
                // S10: the decision's.
                "unformat-decision-v1\n",
                // #225: a drawing or a walk that is its own zone's approval too (the server's *_APPROVE_CONTEXT).
                "unformat-drawn-zone-approve-v1\n", "unformat-boundary-approve-v1\n",
            ),
            AppKey.Purpose.entries.map { it.prefix },
        )
        val made = registered()
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(made.credentialId)]!!
        // A payload shaped like a sign-in's bytes (authenticator data, then the client data's hash).
        val shaped = WebAuthn.signedBytes(WebAuthn.assertionData(rp, 1), ByteArray(32) { 9 })
        for (purpose in AppKey.Purpose.entries) {
            val signature = (signed(purpose, shaped) as KeyOutcome.Done).value
            assertTrue(purpose.name, verify(pair, purpose.prefix.toByteArray() + shaped, signature))
            assertFalse("never the payload alone", verify(pair, shaped, signature))
            assertFalse("CI-2: never the ASCII of `signed`", verify(pair, (purpose.prefix + WebAuthn.b64url(shaped)).toByteArray(Charsets.US_ASCII), signature))
        }
    }

    /** b97: each late save's purpose is core `LateSave`'s prefix (the owner's LATE_KINDS: `unformat-<kind>-v1\n`). */
    @Test
    fun b97EachLateSaveSignsUnderItsOwnPrefix() {
        for (late in com.example.erp.core.LateSave.entries) assertEquals(late.name, late.prefix, AppKey.Purpose.of(late).prefix)
        assertEquals(4, com.example.erp.core.LateSave.entries.map { AppKey.Purpose.of(it) }.toSet().size)
    }

    private var plainAsked = 0
    private var plainMatches = true
    private var missWords: String? = null

    /** What MainActivity's `keySigned` does for a late save: askOnce around askSigned, then lateAnswer. Null: not answered yet. */
    private var leave: () -> Unit = {}

    private fun late(document: String, ask: AskFingerprint = touch, kind: com.example.erp.core.LateSave = com.example.erp.core.LateSave.SELF_CHECK_OUT): LateAnswer? {
        var result: LateAnswer? = null
        var outcome: KeyOutcome<ByteArray>? = null
        leave = askOnce<LockResult>({ answer ->
            askSigned(
                { a, signed -> key.sign(AppKey.Purpose.of(kind), document, a, PhoneLock.CONFIRM, signed) },
                { t, signature, done, onMatch -> ask(t, signature, done, onMatch); {} },
                { done -> plainAsked++; done(if (plainMatches) LockResult.Confirmed else LockResult.Trouble("Not recognised.")); {} },
                { outcome = it }, answer,
            )
        }, LockResult.Trouble(FINGERPRINT_NOT_OPENED), LockResult.Cancelled, { false }) { r -> result = lateAnswer(outcome, r) { missWords } }
        return result
    }

    /** The offline check-out as the screen keeps it, and its late document (core `BackgroundSend.lateSigned`). */
    private val checkOut = com.example.erp.core.Attendance.offlineCheckOutFields(
        "FAE-1", com.example.erp.core.PlaceRead.Fix(17.0, 78.0, 8.0, java.time.LocalDateTime.of(2026, 12, 6, 17, 55)),
        "req-0000000000000009", -3, java.time.LocalDateTime.of(2026, 12, 6, 18, 0),
    )
    private val checkOutDocument = com.example.erp.core.BackgroundSend.lateSigned(com.example.erp.core.LateSave.SELF_CHECK_OUT, checkOut, "a@example.com")!!

    /**
     * b97: with a confirmed key, the save's one fingerprint signs the late document: one question, never the plain one,
     * and the signature verifies as the owner's `_late_check` verifies it (prefix, newline, the exact bytes of `late_signed`).
     */
    @Test
    fun b97TheSavesOneFingerprintSignsItsLateDocument() {
        val made = registered()
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(made.credentialId)]!!
        asked = 0
        val answer = late(checkOutDocument) as LateAnswer.Signed
        assertEquals("exactly one fingerprint question", 1, asked)
        assertEquals("never the plain question beside it", 0, plainAsked)
        assertEquals("the plain question's title; the save's sentence is its second line", PhoneLock.CONFIRM, titles.last())
        val raw = java.util.Base64.getUrlDecoder().decode(checkOutDocument)
        assertTrue(verify(pair, "unformat-late-self-check-out-v1\n".toByteArray() + raw, answer.signature))
        assertFalse("never under the check-in's prefix", verify(pair, "unformat-check-in-v1\n".toByteArray() + raw, answer.signature))
        // The owner's signed_content: every field sent but NOT_SIGNED, plus `photo_sha256` (null) and `user`; the request ID and
        // `device_captured_at` present (else `signature_mismatch`).
        val document = org.json.JSONObject(String(raw, Charsets.UTF_8))
        val sent = org.json.JSONObject(com.example.erp.core.Attendance.json(checkOut))
        assertEquals(sent.keys().asSequence().toSet() + setOf("photo_sha256", "user"), document.keys().asSequence().toSet())
        for (field in sent.keys()) assertEquals(field, sent.get(field).toString(), document.get(field).toString())
        assertTrue(document.isNull("photo_sha256"))
        assertEquals("a@example.com", document.getString("user"))
        assertEquals("req-0000000000000009", document.getString("request_id"))
        assertTrue(document.getString("device_captured_at").isNotEmpty())
    }

    /** b97: no key that can sign (none, no lock key): the plain question once, no key question; kept without a late signature. */
    @Test
    fun b97WithoutAKeyThatSignsThePlainQuestionOnce() {
        assertEquals(LateAnswer.Confirmed, late(checkOutDocument))
        assertEquals(0, asked)
        assertEquals(1, plainAsked)
        registered()
        asked = 0
        lockKey = false
        plainMatches = false
        assertEquals("Not recognised.", (late(checkOutDocument) as LateAnswer.No).why)
        assertEquals("no key question", 0, asked)
        assertEquals(2, plainAsked)
    }

    /** b97: the key's question asked and cancelled or missed: that is the answer; never a second (plain) question. */
    @Test
    fun b97AFailedKeyQuestionIsNeverAskedAgainPlainly() {
        registered()
        asked = 0
        assertEquals(NOT_SIGNED, (late(checkOutDocument, cancel) as LateAnswer.No).why)
        val missed: AskFingerprint = { _, _, done, _ -> asked++; done(LockResult.Trouble("missed")) }
        assertEquals("missed", (late(checkOutDocument, missed) as LateAnswer.No).why)
        // Review 3: closed after misses: the tries left, as the plain question says them, never the check-in's "no key".
        missWords = "Not signed. 4 tries left."
        assertEquals("Not signed. 4 tries left.", (late(checkOutDocument, cancel) as LateAnswer.No).why)
        val erased: AskFingerprint = { _, _, done, _ -> asked++; done(LockResult.Erased) }
        assertEquals("Not signed. 4 tries left.", (late(checkOutDocument, erased) as LateAnswer.No).why)
        assertEquals(4, asked)
        assertEquals(0, plainAsked)
    }

    /** b97, review 1: the page left while the key's question is open: closed at once, and a later match saves nothing. */
    @Test
    fun b97APageLeftDuringTheKeyQuestionSavesNothing() {
        registered()
        var match: (() -> Unit)? = null
        val held: AskFingerprint = { _, signature, done, onMatch -> match = { done(onMatch(signature)) } }
        var result: LateAnswer? = null
        var outcome: KeyOutcome<ByteArray>? = null
        leave = askOnce<LockResult>({ answer ->
            askSigned({ a, signed -> key.sign(AppKey.Purpose.LATE_SELF_CHECK_OUT, checkOutDocument, a, PhoneLock.CONFIRM, signed) }, { t, s, d, m -> held(t, s, d, m); {} }, null, { outcome = it }, answer)
        }, LockResult.Trouble(FINGERPRINT_NOT_OPENED), LockResult.Cancelled, { false }) { r -> result = lateAnswer(outcome, r) { null } }
        assertNull("still open", result)
        leave() // FingerprintQuestion.left: the page went
        assertEquals(NOT_SIGNED, (result as LateAnswer.No).why)
        match!!()
        assertTrue("the late match is dropped", result is LateAnswer.No)
    }

    /** b97, review 1: the signed check-in through the same guard: no key is said as before; a page left is Cancelled. */
    @Test
    fun b97TheSignedCheckInsOutcomeThroughTheGuard() {
        assertEquals(KeyOutcome.Gone, keyOutcome(KeyOutcome.Gone, LockResult.Cancelled))
        assertEquals(KeyOutcome.Cancelled, keyOutcome(null, LockResult.Cancelled))
        assertEquals(KeyOutcome.Cancelled, keyOutcome(KeyOutcome.Done(byteArrayOf(1)), LockResult.Cancelled))
        assertEquals("Another fingerprint question is open. Try again.", (keyOutcome(null, LockResult.Trouble("Another fingerprint question is open. Try again.")) as KeyOutcome.Trouble).sentence)
        assertEquals(KeyOutcome.Gone, keyOutcome(KeyOutcome.Gone, LockResult.Erased))
        val done = KeyOutcome.Done(byteArrayOf(2))
        assertEquals(done, keyOutcome(done, LockResult.Confirmed))
    }

    /** N1: a damaged count file does not stop a new key; the new key counts from its own start, the old key never restarts. */
    @Test
    fun pk34ANewKeyReplacesADamagedCountFileAndTheOldKeyStaysWithoutACount() {
        val file = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS)
        val old = registered()
        file.writeText("garbage\n")
        val made = (make(byteArrayOf(2)) as KeyOutcome.Done).value
        assertTrue(key.confirmed(made.credentialId))
        assertEquals(listOf(WebAuthn.b64url(made.credentialId) + " 0"), file.readLines())
        assertEquals(1L, counterOf((signIn(get(made.credentialId)) as KeyOutcome.Done).value))
        assertEquals("the old key's count never restarts", AppKey.NO_COUNT, (signIn(get(old.credentialId)) as KeyOutcome.Trouble).sentence)
    }

    @Test
    fun pk34TheCounterIsOddForTheOwnSignInEvenForAComputerAndAlwaysGrows() {
        val made = registered()
        val own = { counterOf((signIn(get(made.credentialId)) as KeyOutcome.Done).value) }
        val computer = { counterOf((signIn(get(made.credentialId), route = AppKey.Route.COMPUTER) as KeyOutcome.Done).value) }
        assertEquals(listOf(1L, 2L, 3L, 4L, 5L, 7L, 8L, 10L), listOf(own(), computer(), own(), computer(), own(), own(), computer(), computer()))
        // A cancelled fingerprint spends its number: the next one is still above it, never the same again.
        signIn(get(made.credentialId), ask = cancel)
        assertEquals(13L, own())
    }

    @Test
    fun pk34NoCounterIsReusedAfterARestartOrAStopBeforeTheAnswer() {
        val made = registered()
        assertEquals(1L, counterOf((signIn(get(made.credentialId)) as KeyOutcome.Done).value))
        // The app's process ended after the signing: a new AppKey reads the kept counter, never sends 1 again.
        val again = AppKey(app, chip, lockReady = { lockKey }, owner = { owned }, scope = { scopeInUse }, now = { clock })
        assertEquals(3L, counterOf((signIn(get(made.credentialId), with = again) as KeyOutcome.Done).value))
        assertEquals(4L, counterOf((signIn(get(made.credentialId), route = AppKey.Route.COMPUTER, with = again) as KeyOutcome.Done).value))
    }

    @Test
    fun pk34ALostOrDamagedCountNeverRestartsAtZero() {
        val file = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS)
        val made = registered()
        file.delete() // the count is gone, the key is not
        assertEquals(AppKey.NO_COUNT, (signIn(get(made.credentialId)) as KeyOutcome.Trouble).sentence)
        file.writeText("garbage\n")
        assertEquals(AppKey.NO_COUNT, (signIn(get(made.credentialId)) as KeyOutcome.Trouble).sentence)
    }

    /** S-a: a count that could not be written this time (a full phone) is not a lost count: the key and its count stay. */
    @Test
    fun pk34ACountThatCannotBeWrittenIsNotALostCount() {
        val made = registered()
        assertEquals(1L, counterOf((signIn(get(made.credentialId)) as KeyOutcome.Done).value))
        // Nothing can be written: the place of the file's next copy is taken by a folder.
        val blocked = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS + ".new")
        assertTrue(blocked.mkdir())
        val before = asked
        assertEquals(AppKey.NOT_KEPT, (signIn(get(made.credentialId)) as KeyOutcome.Trouble).sentence)
        assertEquals("no fingerprint asked, nothing signed", before, asked)
        assertTrue(blocked.delete())
        assertEquals("the count went on from where it was", 3L, counterOf((signIn(get(made.credentialId)) as KeyOutcome.Done).value))
    }

    /** S-a: a count file that could not be read this time is not a lost count either. */
    @Test
    fun pk34ACountFileThatCannotBeReadIsNotALostCount() {
        val file = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS)
        val made = registered()
        val kept = file.readText()
        // Reading fails: a folder stands where the file was.
        assertTrue(file.delete() && file.mkdir())
        assertEquals(AppKey.NOT_KEPT, (signIn(get(made.credentialId)) as KeyOutcome.Trouble).sentence)
        assertTrue(file.delete())
        file.writeText(kept)
        assertEquals(1L, counterOf((signIn(get(made.credentialId)) as KeyOutcome.Done).value))
    }

    @Test
    fun pk34TheCounterGoesWithTheKey() {
        val file = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS)
        val made = registered()
        signIn(get(made.credentialId))
        assertEquals("in the no-backup folder, one line per key", listOf(WebAuthn.b64url(made.credentialId) + " 1"), file.readLines())
        key.forget()
        assertFalse("wiped with the keys", file.exists())
        val next = registered()
        assertEquals("a new key starts again at 1", 1L, counterOf((signIn(get(next.credentialId)) as KeyOutcome.Done).value))
    }

    private fun records() = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).all

    private fun verify(pair: KeyPair, bytes: ByteArray, signature: ByteArray) =
        Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update(bytes) }.verify(signature)

    private fun arm(ask: AskFingerprint = touch): KeyOutcome<AppKey.Armed> {
        var result: KeyOutcome<AppKey.Armed>? = null
        key.arm(ask, PhoneLock.CONFIRM) { result = it }
        return result!!
    }

    /**
     * b109: a confirmed record the sign-up does not name as this person's enrolled key (none named, another ID, or the
     * named one still new) signs nothing: [AppKey.sign] and [AppKey.arm] answer Gone and no fingerprint is asked. So a
     * walk's or a check-in's key question ends as on a phone without a key, a late save gets only the plain question
     * (kept without a late signature), and a decision only the lock's (never signed).
     */
    @Test
    fun b109_aRecordTheSignUpDoesNotNameSignsNothing() {
        val made = registered()
        val payload = """{"site":"SITE-A"}""".toByteArray()
        for (named in listOf(null, ByteArray(32) { 9 })) {
            owned = named
            asked = 0
            assertEquals(KeyOutcome.Gone, signed(AppKey.Purpose.CHECK_IN, payload))
            assertEquals(KeyOutcome.Gone, signed(AppKey.Purpose.BOUNDARY, payload))
            assertEquals(KeyOutcome.Gone, arm())
            assertEquals("no fingerprint asked", 0, asked)
            plainAsked = 0
            assertEquals("a late save: the plain question only, no late signature", LateAnswer.Confirmed, late(checkOutDocument))
            assertEquals(0, asked)
            assertEquals(1, plainAsked)
        }
        // The named key, but still new (not confirmed): nothing either.
        owned = (make(byteArrayOf(1)) as KeyOutcome.Done).value.credentialId
        assertEquals(KeyOutcome.Gone, signed(AppKey.Purpose.CHECK_IN, payload))
        // The named, confirmed key signs as before.
        owned = made.credentialId
        assertTrue(signed(AppKey.Purpose.CHECK_IN, payload) is KeyOutcome.Done)
        assertTrue("the record stays", WebAuthn.b64url(made.credentialId) in records())
    }

    /** b109: a key the sign-up gives up goes with its record, confirmed or not; it never signs again. */
    @Test
    fun b109_aGivenUpKeyGoesWithItsRecord() {
        val made = registered()
        assertTrue(key.giveUp(made.credentialId))
        assertFalse(WebAuthn.b64url(made.credentialId) in records())
        assertFalse(AppKey.PREFIX + WebAuthn.b64url(made.credentialId) in chip.keys)
        asked = 0
        assertEquals(KeyOutcome.Gone, signed(AppKey.Purpose.CHECK_IN, """{"a":1}""".toByteArray()))
        assertEquals(0, asked)
        assertTrue("nothing left to give up: done", key.giveUp(made.credentialId))
    }

    /**
     * b109: the keep list of the start's clean-up (`SignupStore.keysToKeep`), in the state of an app killed between
     * the key's confirmation and `taken`: the name kept, `enrolled` false, the record confirmed: kept, not given up.
     */
    @Test
    fun b109_aKeyKilledBetweenConfirmedAndTakenIsKeptAtStart() {
        val store = SignupStore(app)
        store.forget()
        try {
            val made = (make() as KeyOutcome.Done).value
            store.making("a@example.com", made.credentialId)
            assertTrue(key.confirmed(made.credentialId))
            assertFalse(store.enrolled)
            assertEquals(0, key.keepOnly(SignupStore.keysToKeep(app)))
            assertTrue(WebAuthn.b64url(made.credentialId) in records())
            store.taken()
            assertEquals(0, key.keepOnly(SignupStore.keysToKeep(app)))
            store.forget()
            assertEquals("nothing named any more: given up", 1, key.keepOnly(SignupStore.keysToKeep(app)))
        } finally {
            store.forget()
        }
    }

    /** b109: a record that cannot be removed: giveUp says so (false) and the key stays, for the caller to try again. */
    @Test
    fun b109_aGiveUpThatCannotRemoveTheRecordSaysSo() {
        val flaky = FlakyPrefs(app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE))
        val shaky = AppKey(app, chip, lockReady = { true }, owner = { null }, scope = { scope }, now = { clock }, records = flaky)
        val made = registered()
        flaky.failRemove = true
        assertFalse(shaky.giveUp(made.credentialId))
        assertTrue(AppKey.PREFIX + WebAuthn.b64url(made.credentialId) in chip.keys)
        flaky.failRemove = false
        assertTrue(shaky.giveUp(made.credentialId))
        assertFalse(AppKey.PREFIX + WebAuthn.b64url(made.credentialId) in chip.keys)
    }

    /**
     * b109: the start's clean-up: a confirmed record the sign-up names neither as enrolled nor as the key being made
     * goes (it could no longer sign a computer's sign-in); the named ones and a new key stay.
     */
    @Test
    fun b109_theStartGivesUpConfirmedRecordsTheSignUpDoesNotName() {
        val old = registered(byteArrayOf(1))
        val other = registered(byteArrayOf(2))
        val mine = registered(byteArrayOf(3))
        val fresh = (make(byteArrayOf(3)) as KeyOutcome.Done).value
        assertEquals(2, key.keepOnly(listOf(mine.credentialId)))
        assertEquals(setOf(mine, fresh).map { WebAuthn.b64url(it.credentialId) }.toSet(), records().keys)
        assertFalse("never signs a sign-in again", signIn(get(old.credentialId)) is KeyOutcome.Done)
        assertFalse(signIn(get(other.credentialId)) is KeyOutcome.Done)
        assertEquals("nothing more the next time", 0, key.keepOnly(listOf(mine.credentialId)))
    }

    /** S10, SD4: the decision's one question unlocks one signature, over the DECISION prefix and the document, used once. */
    @Test
    fun sd4_oneFingerprintUnlocksOneDecisionSignatureUnderItsOwnPrefix() {
        assertEquals("no key yet", KeyOutcome.Gone, arm())
        assertEquals("nothing asked without a key", 0, asked)
        val made = registered()
        val before = asked
        val armed = (arm() as KeyOutcome.Done).value
        assertEquals("one question", before + 1, asked)
        assertEquals(PhoneLock.CONFIRM, titles.last())
        val document = SignedDecision.document("a@example.com", OtherApprovals.DECIDE, "req-0000000000000001", "{}", "2026-12-11T10:00:00+05:30", 0)
        val signature = armed.sign(document)!!
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(made.credentialId)]!!
        assertTrue(verify(pair, "unformat-decision-v1\n".toByteArray() + java.util.Base64.getUrlDecoder().decode(document), signature))
        assertEquals(SignedDecision.PREFIX, AppKey.Purpose.DECISION.prefix)
        assertNull("one signature per fingerprint", armed.sign(document))
        assertEquals(KeyOutcome.Cancelled, arm(cancel))
        assertNull("a document not made here is never signed", (arm() as KeyOutcome.Done).value.sign("not base64!"))
    }

    /** S10, SD2 and SD5: signed once over its fields in order (the clock difference when known); every try of the same request carries the same header. */
    @Test
    fun sd5_aDecisionIsSignedOnceAndEveryTryCarriesTheSameHeader() {
        val made = registered()
        var since = 1_000L
        val decisions = Decisions(since = { since }, wall = { 1_800_000_000_000L }, zone = { java.time.ZoneId.of("Asia/Kolkata") })
        val id = "req-0000000000000001"
        val body = SignedDecision.body(mapOf("name" to "PE-1", "request_id" to id))
        assertNull("no fingerprint given: nothing signed", decisions.header(OtherApprovals.DECIDE, id, body, "a@example.com", -2, null))
        decisions.arm((arm() as KeyOutcome.Done).value, "Approve PE-1")
        val header = decisions.header(OtherApprovals.DECIDE, id, body, "a@example.com", -2, null)!!
        val (document, signature) = header.substringBeforeLast('.') to java.util.Base64.getUrlDecoder().decode(header.substringAfterLast('.'))
        val json = org.json.JSONObject(String(java.util.Base64.getUrlDecoder().decode(document)))
        assertEquals("a@example.com", json.getString("user"))
        assertEquals(OtherApprovals.DECIDE, json.getString("method"))
        assertEquals(id, json.getString("request_id"))
        assertEquals(SignedDecision.digest(body), json.getString("body_sha256"))
        assertEquals("2027-01-15T13:30:00+05:30", json.getString("signed_at"))
        assertEquals(-2, json.getInt("clock_offset_s"))
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(made.credentialId)]!!
        assertTrue(verify(pair, SignedDecision.PREFIX.toByteArray() + java.util.Base64.getUrlDecoder().decode(document), signature))
        assertEquals("a Try again or a renewal's second try: the same header, never signed again", header, decisions.header(OtherApprovals.DECIDE, id, body, "a@example.com", -2, null))
        assertEquals(header, decisions.made(id))
        assertNull("another decision without its own fingerprint: nothing", decisions.header(OtherApprovals.DECIDE, "req-0000000000000002", body, "a@example.com", -2, null))
        assertEquals("the outbox's kept header goes unchanged", "eyJ1Ijoi.MEUCIQ", decisions.header(OtherApprovals.DECIDE, "req-0000000000000003", body, "a@example.com", -2, "eyJ1Ijoi.MEUCIQ"))
        decisions.arm((arm() as KeyOutcome.Done).value, "Approve PE-1")
        since += Decisions.ARMED_MS + 1
        assertNull("a fingerprint given too long ago signs nothing", decisions.header(OtherApprovals.DECIDE, "req-0000000000000004", body, "a@example.com", -2, null))
        decisions.forget()
        assertNull("nothing stays after the lock", decisions.made(id))
    }

    /** S10, SD5: a request ID signed once is never signed again for another body or call; a key that cannot sign sends nothing. */
    @Test
    fun sd5_theSameRequestIdWithAnotherBodyIsNeverSignedAndAFailedSignatureSendsNothing() {
        registered()
        val decisions = Decisions(since = { 1_000L })
        val id = "req-0000000000000001"
        val body = SignedDecision.body(mapOf("name" to "PE-1", "request_id" to id))
        decisions.arm((arm() as KeyOutcome.Done).value, "Approve PE-1")
        val header = decisions.header(OtherApprovals.DECIDE, id, body, "a@example.com", null, null)!!
        decisions.arm((arm() as KeyOutcome.Done).value, "Approve PE-1")
        assertEquals("another body under the same ID: refused, never signed", Decisions.NOT_SIGNED, decisions.header(OtherApprovals.DECIDE, id, body.replace("PE-1", "PE-2"), "a@example.com", null, null))
        assertEquals("another call under the same ID: refused", Decisions.NOT_SIGNED, decisions.header(OtherApprovals.DECIDE + "x", id, body, "a@example.com", null, null))
        assertEquals(header, decisions.header(OtherApprovals.DECIDE, id, body, "a@example.com", null, null))
        // A signature the chip cannot finish (here: never started) signs nothing, and nothing goes unsigned instead.
        decisions.arm(AppKey.Armed(Signature.getInstance("SHA256withECDSA")), "Approve PE-3")
        assertEquals(Decisions.NOT_SIGNED, decisions.header(OtherApprovals.DECIDE, "req-0000000000000003", body, "a@example.com", null, null))
    }

    /** S10, SD4: the armed signature keeps the question it was given for, and is dropped once its 60 seconds ran out or a new question opens. */
    @Test
    fun sd4_theArmedSignatureKeepsItsQuestionAndIsDroppedWhenItsTimeRunsOut() {
        registered()
        var since = 1_000L
        val decisions = Decisions(since = { since })
        decisions.arm((arm() as KeyOutcome.Done).value, "Approve PE-1")
        assertEquals("Approve PE-1", decisions.armedFor())
        since += Decisions.ARMED_MS + 1
        assertNull("past its time: dropped", decisions.armedFor())
        since -= Decisions.ARMED_MS + 1
        assertNull("dropped for good, not back when the clock is", decisions.armedFor())
        decisions.arm((arm() as KeyOutcome.Done).value, "Approve PE-1")
        decisions.disarm()
        assertNull("a new question: the unused one goes", decisions.armedFor())
        assertNull(decisions.header(OtherApprovals.DECIDE, "req-0000000000000001", "{}", "a@example.com", null, null))
    }

    private class Asked(val result: KeyOutcome<AppKey.Armed>, val opens: Boolean, val inside: LockResult? = null)

    /** Runs [askDecision] with the key's answer [asked]; what the person was asked and told. */
    private fun decide(asked: Asked, decisions: Decisions = Decisions(), noKey: String = NO_KEY_DECISION): Triple<List<String>, List<LockResult>, Decisions> {
        val questions = mutableListOf<String>()
        val told = mutableListOf<LockResult>()
        askDecision(
            "Approve PE-1",
            { ask, done -> if (asked.opens) ask(PhoneLock.CONFIRM, Signature.getInstance("SHA256withECDSA"), { done(asked.result) }) { LockResult.Confirmed } else done(asked.result) },
            { title, _, done, _ -> questions += "key: $title"; done(asked.inside ?: LockResult.Confirmed); {} },
            decisions,
            answer = { told += it },
            noKey = noKey,
        )
        return Triple(questions, told, decisions)
    }

    /** S10, SD4: one question per decision; b109: a phone without an enrolled app key stops at the phone, no question. */
    @Test
    fun sd4_theDecisionQuestionFallsBackOnlyWhenThereIsNoKeyAndAsksOnce() {
        val armed = AppKey.Armed(Signature.getInstance("SHA256withECDSA"))
        decide(Asked(KeyOutcome.Done(armed), opens = true)).let { (questions, told, decisions) ->
            assertEquals(listOf("key: ${PhoneLock.CONFIRM}"), questions)
            assertEquals(listOf<LockResult>(LockResult.Confirmed), told)
            assertEquals("armed with its question", "Approve PE-1", decisions.armedFor())
        }
        decide(Asked(KeyOutcome.Gone, opens = false)).let { (questions, told, decisions) ->
            assertEquals("no app key: no question at all", emptyList<String>(), questions)
            assertEquals(NO_KEY_DECISION, (told.single() as LockResult.Trouble).sentence)
            assertTrue(NO_KEY_DECISION.endsWith(NO_KEY_WAY))
            assertTrue(NO_KEY_ACTION.endsWith(NO_KEY_WAY))
            assertNull("nothing armed", decisions.armedFor())
        }
        decide(Asked(KeyOutcome.Gone, opens = false), noKey = NO_KEY_ACTION).let { (questions, told, _) ->
            assertEquals("b109: a step that is not an approval: its neutral words, no question", emptyList<String>(), questions)
            assertEquals(NO_KEY_ACTION, (told.single() as LockResult.Trouble).sentence)
        }
        decide(Asked(KeyOutcome.Trouble(AppKey.MANY), opens = false)).let { (questions, told, _) ->
            assertEquals("the key's trouble: no second question", emptyList<String>(), questions)
            assertEquals(AppKey.MANY, (told.single() as LockResult.Trouble).sentence)
        }
        decide(Asked(KeyOutcome.Cancelled, opens = true)).let { (questions, told, _) ->
            assertEquals(1, questions.size)
            assertEquals(listOf<LockResult>(LockResult.Cancelled), told)
        }
        decide(Asked(KeyOutcome.Gone, opens = true)).let { (questions, told, _) ->
            assertEquals("the misses erased the key inside the question: never the lock's question after it", 1, questions.size)
            assertEquals(listOf<LockResult>(LockResult.Erased), told)
        }
    }

    @Test
    fun pk15AKeyIsMadeWithTheClientDataHashInItsAttestation() {
        val made = (make() as KeyOutcome.Done).value
        val alias = AppKey.PREFIX + WebAuthn.b64url(made.credentialId)
        assertEquals("the contract's 32 random bytes", 32, made.credentialId.size)
        assertEquals(setOf(alias), chip.keys.keys)
        assertArrayEquals("the attestation challenge is the client data's hash", create().clientData.hash, chip.challenges[alias])
        assertEquals(WebAuthn.FLAGS_MADE, made.authenticatorData[32])
        assertArrayEquals(WebAuthn.registrationData(rp, create().aaguid, made.credentialId, chip.keys[alias]!!.public as ECPublicKey), made.authenticatorData)
        assertTrue(verify(chip.keys[alias]!!, made.authenticatorData + WebAuthn.sha256(made.clientDataJson!!), made.signature))
        assertArrayEquals("x5c[0] is the key's leaf", chip.keys[alias]!!.public.encoded, java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(made.chain[0].inputStream()).publicKey.encoded)
        assertEquals("root", String(made.chain[1]))
        assertEquals("kept as new until the server takes it", mapOf(WebAuthn.b64url(made.credentialId) to "$rp AQ new 7"), records())
        assertTrue(key.confirmed(made.credentialId))
        assertEquals(mapOf(WebAuthn.b64url(made.credentialId) to "$rp AQ"), records())
        assertEquals(listOf(AppKey.MAKE), titles)
        assertTrue("the owner's AAGUID", made.authenticatorData.copyOfRange(37, 53).contentEquals(WebAuthn.aaguid(KeyScope.AAGUID)))
    }

    @Test
    fun pk16ACancelledFingerprintLeavesNothingBehind() {
        assertEquals(KeyOutcome.Cancelled, make(ask = cancel))
        assertTrue(chip.keys.isEmpty())
        assertTrue(records().isEmpty())
        val missed: AskFingerprint = { _, _, done, _ -> done(LockResult.Trouble("missed")) }
        assertEquals("missed", (make(ask = missed) as KeyOutcome.Trouble).sentence)
        assertTrue(chip.keys.isEmpty())
        assertTrue(records().isEmpty())
        // No lock key: nothing is made and no fingerprint asked, so a miss can never erase a lock key that never existed.
        lockKey = false
        asked = 0
        assertEquals(AppKey.NO_LOCK, (make() as KeyOutcome.Trouble).sentence)
        assertEquals(AppKey.NO_LOCK, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(0, asked)
        assertTrue(chip.keys.isEmpty())
    }

    @Test
    fun pk17TheOldKeyStaysUntilTheServerTookTheNewOne() {
        val first = registered()
        assertEquals(KeyOutcome.Cancelled, make(ask = cancel))
        assertEquals("a cancelled new key never costs the old one", 1, chip.keys.size)
        // A new key made while the old one exists, and the upload fails: both stay, and the old key still signs.
        val second = (make() as KeyOutcome.Done).value
        assertEquals(2, chip.keys.size)
        assertArrayEquals("the server named only the old key", first.credentialId, (signIn(get(first.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertArrayEquals("no names: the confirmed key, not the new one", first.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        // The route reports the server took it: only now the old key goes.
        assertTrue(key.confirmed(second.credentialId))
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(second.credentialId)), chip.keys.keys)
        assertEquals("the old key is gone; the new one is not named, and stays", KeyOutcome.NotNamed, signIn(get(first.credentialId)))
        assertArrayEquals(second.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        assertTrue("an unknown key is not confirmed", !key.confirmed(ByteArray(16) { 9 }))
    }

    @Test
    fun pk18EachAccountHasItsOwnKey() {
        val a = registered(byteArrayOf(1))
        val b = registered(byteArrayOf(2))
        assertEquals(2, chip.keys.size)
        val signed = (signIn(get(b.credentialId)) as KeyOutcome.Done).value
        assertArrayEquals(b.credentialId, signed.credentialId)
        assertArrayEquals(byteArrayOf(2), signed.userHandle)
        val pair = chip.keys[AppKey.PREFIX + WebAuthn.b64url(b.credentialId)]!!
        assertTrue("signed with b's key", verify(pair, signed.authenticatorData + get().clientData.hash, signed.signature))
        assertArrayEquals(WebAuthn.assertionData(rp, 1), signed.authenticatorData)
        assertArrayEquals(a.credentialId, (signIn(get(a.credentialId)) as KeyOutcome.Done).value.credentialId)
    }

    @Test
    fun pk19NoKeyHereMeansGoneWithoutAFingerprint() {
        assertEquals(KeyOutcome.Gone, signIn(get()))
        assertEquals("no key here, whatever the server names", KeyOutcome.Gone, signIn(get(ByteArray(16) { 9 })))
        assertEquals(0, asked)
    }

    /** SF3: the server naming other keys is not a lost key: nothing is signed and the key and its record stay. */
    @Test
    fun pk19AKeyTheServerDidNotNameIsNotGoneAndIsKept() {
        val made = registered()
        val before = asked
        assertEquals(KeyOutcome.NotNamed, signIn(get(ByteArray(16) { 9 })))
        assertEquals("no fingerprint asked", before, asked)
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(made.credentialId)), chip.keys.keys)
        assertEquals(setOf(WebAuthn.b64url(made.credentialId)), records().keys)
        assertArrayEquals("and it signs when it is named", made.credentialId, (signIn(get(made.credentialId)) as KeyOutcome.Done).value.credentialId)
    }

    /** A count file that could not be read this time is left alone: no key's count is started or removed over it. */
    @Test
    fun pk34ACountFileThatCannotBeReadIsNotWrittenOver() {
        val file = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS)
        val counters = Counters(file)
        assertTrue(counters.start("a") && counters.put("a", 5))
        val kept = file.readText()
        // Reading fails: a folder stands where the file was.
        assertTrue(file.delete() && file.mkdir())
        assertFalse(counters.start("b"))
        assertFalse(counters.remove("a"))
        assertTrue("nothing was written in its place", file.isDirectory && !java.io.File(app.noBackupFilesDir, AppKey.COUNTERS + ".new").exists())
        assertTrue(file.delete())
        file.writeText(kept)
        assertEquals(mapOf("a" to 5L), counters.read())
    }

    @Test
    fun pk20AKeyTheChipDestroyedIsDeletedWithItsRecord() {
        val made = (make() as KeyOutcome.Done).value
        chip.destroyed += AppKey.PREFIX + WebAuthn.b64url(made.credentialId)
        assertEquals(KeyOutcome.Gone, signIn(get()))
        assertTrue(chip.keys.isEmpty())
        assertTrue(records().isEmpty())
        assertEquals(1, asked)
    }

    @Test
    fun pk21AChipFaultIsTroubleAndKeepsAKeyAlreadyMade() {
        chip.failMaking = true
        assertEquals(AppKey.NOT_MADE, (make() as KeyOutcome.Trouble).sentence)
        assertTrue(chip.keys.isEmpty())
        chip.failMaking = false
        make()
        chip.failSigning = true
        assertEquals(AppKey.CHIP, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(1, chip.keys.size)
        assertEquals(1, records().size)
    }

    /** The same keys and records, read through the phone's own key store code ([KeystoreChip]) from the played store. */
    private val stored = AppKey(
        app, object : KeyChip by chip { override fun signer(alias: String) = KeystoreChip(app).signer(alias) },
        lockReady = { lockKey }, owner = { owned }, scope = { scopeInUse }, now = { clock },
    )

    /** Every use of the sign-in key: a sign-in, a signed document, an armed decision. Each gives its outcome. */
    private fun uses(): Map<String, KeyOutcome<Any>> = buildMap {
        put("sign-in", signIn(get(), with = stored))
        stored.sign(AppKey.Purpose.CHECK_IN, WebAuthn.b64url("{}".toByteArray()), touch, "Sign") { put("document", it) }
        stored.arm(touch, "Confirm") { put("decision", it) }
    }

    /** A key store that fails for a moment says nothing about the key: the record and the key stay, and it signs again after. */
    @Test
    fun aPassingFaultOfTheKeyStoreKeepsTheSignInKey() {
        registered()
        val (keys, kept) = chip.keys.toMap() to records()
        val before = asked
        for (fault in listOf(PlayedKeys.fault(), PlayedKeys.fault(PlayedKeys.NO_CHIP), java.security.KeyStoreException("no answer"), ProviderException("no answer"))) {
            PlayedKeys.holds = { throw fault }
            repeat(3) {
                uses().forEach { (use, outcome) -> assertEquals("$use, $fault", AppKey.CHIP, (outcome as? KeyOutcome.Trouble)?.sentence) }
            }
            assertEquals("no fingerprint asked", before, asked)
            assertEquals(keys, chip.keys)
            assertEquals(kept, records())
        }
        PlayedKeys.holds = { chip.keys[it]?.private }
        uses().forEach { (use, outcome) -> assertTrue("$use signs again", outcome is KeyOutcome.Done) }
    }

    /** Below Android 12 a sign-in key that is not found stays with its record, as the lock's; destroyed, or not found from 12 on, it goes. */
    @Test
    fun belowAndroid12ASignInKeyNotFoundStays() {
        registered()
        val (keys, kept) = chip.keys.toMap() to records()
        val before = asked
        for (version in listOf(28, 30)) onAndroid(version) {
            PlayedKeys.holds = { null }
            repeat(3) { uses().forEach { (use, outcome) -> assertEquals("$use, Android $version", "Restart your phone.", (outcome as? KeyOutcome.Trouble)?.sentence) } }
            assertEquals("no fingerprint asked", before, asked)
            assertEquals(keys, chip.keys)
            assertEquals(kept, records())
        }
        PlayedKeys.holds = good
        uses().forEach { (use, outcome) -> assertTrue("$use signs again", outcome is KeyOutcome.Done) }
        for ((version, answer) in listOf<Pair<Int, (String) -> java.security.Key?>>(30 to { _ -> throw PlayedKeys.destroyed() }, 31 to { _ -> null })) onAndroid(version) {
            registered()
            PlayedKeys.holds = answer
            assertEquals("Android $version", KeyOutcome.Gone, signIn(get(), with = stored))
            assertTrue("Android $version", records().isEmpty())
        }
    }

    /** "May be lost" only where the look itself got no answer, below Android 12; never for a key that was found, ready or not. */
    @Test
    fun onlyALookWithoutAnAnswerBelowAndroid12SaysTheKeyMayBeLost() {
        registered()
        fun mark(ask: AskFingerprint = touch): Boolean {
            val outcome = signIn(get(), ask, with = stored) as KeyOutcome.Trouble
            return outcome.mayBeLost
        }
        val afterTheMatch: AskFingerprint = { _, signature, done, _ ->
            val asked = androidx.biometric.BiometricPrompt.CryptoObject(signature)
            done(PhoneLock.answer(asked, asked) { throw ProviderException("no answer") })
        }
        for ((version, lost) in listOf(28 to true, 30 to true, 31 to false)) onAndroid(version) {
            PlayedKeys.holds = { throw PlayedKeys.fault() }
            assertEquals("Android $version: the look fails", lost, mark())
            PlayedKeys.holds = { refusing { ProviderException("no answer") } }
            assertFalse("Android $version: found, not made ready", mark())
            PlayedKeys.holds = good
            assertFalse("Android $version: failed after the match", mark(afterTheMatch))
        }
        onAndroid(30) {
            PlayedKeys.holds = { null }
            assertTrue("not found at both looks", mark())
        }
        assertEquals("kept", 1, records().size)
    }

    /** A sign-in key that is there, but its use answers [why]. */
    private fun refusing(why: () -> Exception) = object : java.security.interfaces.ECPrivateKey {
        private fun no(): Nothing = throw why()
        override fun getAlgorithm() = "EC"
        override fun getFormat() = "PKCS#8"
        override fun getEncoded(): ByteArray = no()
        override fun getS(): java.math.BigInteger = no()
        override fun getParams(): java.security.spec.ECParameterSpec = no()
    }

    /** Each use of the sign-in key from the played store, started; its outcome comes when it comes. */
    private val each = listOf<Pair<String, ((KeyOutcome<Any>) -> Unit) -> Unit>>(
        "sign-in" to { done -> stored.getAssertion(get(), touch, AppKey.SIGN, AppKey.Route.OWN, done) },
        "document" to { done -> stored.sign(AppKey.Purpose.CHECK_IN, WebAuthn.b64url("{}".toByteArray()), touch, "Sign", done) },
        "decision" to { done -> stored.arm(touch, "Confirm", done) },
    )

    private fun outcomeOf(start: ((KeyOutcome<Any>) -> Unit) -> Unit): KeyOutcome<Any> {
        var outcome: KeyOutcome<Any>? = null
        start { outcome = it }
        if (outcome == null) pausePasses()
        return outcome!!
    }

    /** The store's sign-in key says [first] at its first use and [second] from the second look on. Gives the looks. */
    private fun keySays(first: (String) -> java.security.Key?, second: (String) -> java.security.Key?): PlayedKeys.Looks {
        val looks = PlayedKeys.Looks()
        PlayedKeys.holds = { alias -> if (looks.now() == 1) first(alias) else second(alias) }
        return looks
    }

    private val destroyed: (String) -> java.security.Key? = { refusing { KeyPermanentlyInvalidatedException() } }
    private val noAnswer: (String) -> java.security.Key? = { refusing { ProviderException("no answer") } }
    private val good: (String) -> java.security.Key? = { chip.keys[it]?.private }

    /** (a) Destroyed at the first look, good at the second: at each use the key stays, and it signs after its one question. */
    @Test
    fun aSignInKeyCalledDestroyedOnceStaysAndSigns() {
        registered()
        val (keys, kept) = chip.keys.toMap() to records()
        for ((use, start) in each) {
            val before = asked
            val looks = keySays(destroyed, good)
            var outcome: KeyOutcome<Any>? = null
            start { outcome = it }
            idleMainLooper()
            assertNull("$use: the second look comes later, not on a held-up screen", outcome)
            assertEquals("$use: no question in the pause", before, asked)
            assertEquals(use, 1, looks.count)
            pausePasses()
            assertTrue(use, outcome is KeyOutcome.Done)
            assertEquals("$use: looked twice", 2, looks.count)
            assertEquals("$use: one question", before + 1, asked)
            assertEquals(use, keys, chip.keys)
            assertEquals(use, kept, records())
        }
    }

    /** (b) Destroyed, then a fault or no key found: the key and its record stay, and the chip's sentence is said. */
    @Test
    fun aSignInKeyCalledDestroyedAndThenAnythingElseStays() {
        registered()
        val (keys, kept) = chip.keys.toMap() to records()
        val before = asked
        val seconds = listOf<Pair<String, (String) -> java.security.Key?>>("no answer at its use" to noAnswer, "a fault" to { _ -> throw PlayedKeys.fault() }, "not found" to { _ -> null })
        for ((why, second) in seconds) for ((use, start) in each) {
            val looks = keySays(destroyed, second)
            assertEquals("$use, $why", AppKey.CHIP, (outcomeOf(start) as? KeyOutcome.Trouble)?.sentence)
            assertTrue("$use, $why: looked again", looks.count >= 2)
            assertEquals("$use, $why: no fingerprint asked", before, asked)
            assertEquals("$use, $why", keys, chip.keys)
            assertEquals("$use, $why", kept, records())
        }
    }

    /** (c) Destroyed at both looks: the key and its record go at the second one, and not earlier; no question. */
    @Test
    fun aSignInKeyCalledDestroyedTwiceGoesAtTheSecondLook() {
        for ((use, start) in each) {
            registered()
            val before = asked
            val looks = keySays(destroyed, destroyed)
            var outcome: KeyOutcome<Any>? = null
            start { outcome = it }
            idleMainLooper()
            assertNull(use, outcome)
            assertEquals("$use: nothing went in the pause", 1, chip.keys.size)
            assertEquals(use, 1, records().size)
            pausePasses()
            assertEquals(use, KeyOutcome.Gone, outcome)
            assertEquals("$use: looked exactly twice", 2, looks.count)
            assertEquals("$use: no question", before, asked)
            assertTrue(use, chip.keys.isEmpty() && records().isEmpty())
        }
    }

    /** (d) A fault at the first look is told at once: only "destroyed" is looked at again. */
    @Test
    fun aSignInKeysFaultIsNotLookedAtAgain() {
        registered()
        for ((first, times) in listOf(noAnswer to 1, destroyed to 2)) for ((use, start) in each) {
            val looks = keySays(first, noAnswer)
            assertEquals(use, AppKey.CHIP, (outcomeOf(start) as? KeyOutcome.Trouble)?.sentence)
            pausePasses()
            assertEquals(use, times, looks.count)
            assertEquals(use, 1, records().size)
        }
    }

    /** What ends the question in the pause (its page closed, the app locked, a sign-out): no second look, no erase of its own, no question, also no plain one. */
    @Test
    fun aSignInKeysQuestionEndedInThePauseDoesNothingMore() {
        val question = { t: String, s: Signature, d: (LockResult) -> Unit, m: (Signature) -> LockResult -> touch(t, s, d, m); {} }
        val document = { answer: (LockResult) -> Unit ->
            askSigned({ a, signed -> stored.sign(AppKey.Purpose.LATE_SELF_CHECK_OUT, checkOutDocument, a, PhoneLock.CONFIRM, signed) }, question, { done -> plainAsked++; done(LockResult.Confirmed); {} }, {}, answer)
        }
        val decision = { answer: (LockResult) -> Unit -> askDecision("Approve PE-1", { a, done -> stored.arm(a, PhoneLock.CONFIRM, done) }, question, DECISIONS, answer) }
        val closed = {}
        try {
            for (open in listOf(document, decision)) for (end in listOf("nothing", "page", "lock", "sign-out")) {
                if (records().isEmpty()) registered()
                Session.open(ByteArray(32))
                plainAsked = 0
                val before = asked
                val looks = keySays(destroyed, good)
                val answers = mutableListOf<LockResult>()
                // As MainActivity's guard: the way to close it is set once the question was started, and taken back at its answer.
                FingerprintQuestion.close = closed
                val close = askOnce<LockResult>(open, LockResult.Trouble(FINGERPRINT_NOT_OPENED), LockResult.Cancelled, { false }) { FingerprintQuestion.close = closed; answers += it }
                FingerprintQuestion.close = close
                idleMainLooper()
                assertEquals(end, emptyList<LockResult>(), answers)
                when (end) {
                    "page" -> FingerprintQuestion.left(true)
                    "lock" -> Session.lock()
                    "sign-out" -> stored.forget()
                }
                pausePasses()
                val goesOn = end == "nothing"
                assertEquals(end, listOf(if (goesOn) LockResult.Confirmed else LockResult.Cancelled), answers)
                assertEquals(end, if (goesOn) 2 else 1, looks.count)
                assertEquals("$end: the key's question", if (goesOn) before + 1 else before, asked)
                assertEquals("$end: never the plain question", 0, plainAsked)
                assertEquals("$end: the key stays, but for the sign-out", if (end == "sign-out") 0 else 1, records().size)
                if (!goesOn) assertNull("$end: no decision can be signed", DECISIONS.armedFor())
                DECISIONS.disarm()
            }
        } finally {
            FingerprintQuestion.close = {}
            Session.lock()
        }
    }

    /** A page closed in the pause only puts it off: the next use removes a sign-in key that is really gone. */
    @Test
    fun afterAPageClosedInThePauseTheNextUseRemovesASignInKeyThatIsGone() {
        registered()
        val looks = keySays(destroyed, destroyed)
        val closed = {}
        try {
            val close = askOnce<LockResult>({ answer ->
                askDecision("Approve PE-1", { a, done -> stored.arm(a, PhoneLock.CONFIRM, done) }, { t, s, d, m -> touch(t, s, d, m); {} }, DECISIONS, answer)
            }, LockResult.Trouble(FINGERPRINT_NOT_OPENED), LockResult.Cancelled, { false }) { FingerprintQuestion.close = closed }
            FingerprintQuestion.close = close
            idleMainLooper()
            FingerprintQuestion.left(true)
            pausePasses()
            assertEquals(1, looks.count)
            assertEquals("the key stays for now", 1, records().size)
            assertEquals(KeyOutcome.Gone, outcomeOf { stored.arm(touch, "Confirm", it) })
            assertEquals("the next use looks twice itself", 3, looks.count)
            assertTrue(chip.keys.isEmpty() && records().isEmpty())
        } finally {
            FingerprintQuestion.close = {}
        }
    }

    /** A key that is really gone still goes, at each use: destroyed (as the store or only the signing says it), or not found twice. */
    @Test
    fun aSignInKeyThatIsReallyGoneStillGoesWithItsRecord() {
        var looks = 0
        val signs = listOf<Pair<String, (String) -> java.security.Key?>>(
            "destroyed" to { _ -> throw PlayedKeys.destroyed() }, "damaged" to { _ -> throw PlayedKeys.fault(PlayedKeys.DAMAGED) }, "not found" to { _ -> null }, "not found, then destroyed" to { _ -> if (looks++ % 2 == 0) null else throw PlayedKeys.destroyed() }, "destroyed at its use" to { _ -> refusing { KeyPermanentlyInvalidatedException() } },
        )
        for ((why, answer) in signs) for ((use, start) in each) {
            registered()
            val before = asked
            PlayedKeys.holds = answer
            assertEquals("$use, $why", KeyOutcome.Gone, outcomeOf(start))
            assertEquals("$use, $why: no fingerprint asked", before, asked)
            assertTrue("$use, $why", chip.keys.isEmpty() && records().isEmpty())
        }
    }

    @Test
    fun pk29ANamedNewKeyIsNotProofTheServerEnrolledIt() {
        val a = registered()
        val b = (make() as KeyOutcome.Done).value // made, perhaps held by the server, perhaps never enrolled (contract 5.8)
        val both = setOf(a, b).map { AppKey.PREFIX + WebAuthn.b64url(it.credentialId) }.toSet()
        // Both named: the confirmed key signs, both are kept.
        assertArrayEquals(a.credentialId, (signIn(get(a.credentialId, b.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertEquals(both, chip.keys.keys)
        // Only the new key named: it signs, nothing is deleted.
        assertArrayEquals(b.credentialId, (signIn(get(b.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertEquals(both, chip.keys.keys)
        assertEquals("$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
        // Excluded at making through the QR route: AlreadyRegistered, and still nothing confirmed or deleted.
        assertEquals(KeyOutcome.AlreadyRegistered,
            make(request = CreateRequest.fromHybrid(scope, rp, ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(b.credentialId))!!))
        assertEquals(both, chip.keys.keys)
        assertEquals("$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
        // The route's word that the server accepted B: only now A goes.
        assertTrue(key.confirmed(b.credentialId))
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(b.credentialId)), chip.keys.keys)
        assertEquals(KeyOutcome.NotNamed, signIn(get(a.credentialId)))
        assertEquals("B is kept", setOf(AppKey.PREFIX + WebAuthn.b64url(b.credentialId)), chip.keys.keys)
    }

    @Test
    fun pk29AnExcludeListTouchesNoKeyOfAnyPerson() {
        val a = registered(byteArrayOf(1))
        val other = (make(byteArrayOf(2)) as KeyOutcome.Done).value
        val before = chip.keys.keys.toSet()
        // The spec refuses when any listed key is held here, whoever's it is, and nothing is confirmed or deleted.
        assertEquals(KeyOutcome.AlreadyRegistered, make(request = create(byteArrayOf(1), excluded = listOf(other.credentialId))))
        assertEquals(before, chip.keys.keys)
        assertEquals("$rp Ag new 7", records()[WebAuthn.b64url(other.credentialId)])
        assertTrue(AppKey.PREFIX + WebAuthn.b64url(a.credentialId) in chip.keys)
    }

    @Test
    fun confirmingRemovesEachOlderRecordBeforeItsKeyAndMarksTheNewKeyLast() {
        val a = registered()
        val b = (make() as KeyOutcome.Done).value
        val prefs = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE)
        val seen = mutableListOf<String>()
        chip.onDelete = { alias ->
            seen += "record of the deleted key: " + prefs.getString(alias.removePrefix(AppKey.PREFIX), null)
            seen += "the new key: " + prefs.getString(WebAuthn.b64url(b.credentialId), null)
        }
        assertTrue(key.confirmed(b.credentialId))
        assertEquals(listOf("record of the deleted key: null", "the new key: $rp AQ new 7"), seen)
        assertEquals("$rp AQ", prefs.getString(WebAuthn.b64url(b.credentialId), null))
        assertTrue(AppKey.PREFIX + WebAuthn.b64url(a.credentialId) !in chip.keys)
    }

    @Test
    fun pk30AnotherRelyingPartyIsRefusedBeforeTheChipIsAsked() {
        registered()
        val callsBefore = chip.calls
        val askedBefore = asked
        val other = KeyScope.of("other.example")!!
        val make = make(request = CreateRequest.fromHybrid(other, "other.example", ByteArray(32), byteArrayOf(1), listOf(-7L), emptyList())!!)
        assertEquals(AppKey.WRONG_SERVICE, (make as KeyOutcome.Trouble).sentence)
        assertEquals(AppKey.WRONG_SERVICE, (signIn(GetRequest.fromHybrid(other, "other.example", ByteArray(32), emptyList())!!) as KeyOutcome.Trouble).sentence)
        val otherAaguid = KeyScope.of(rp, "11111111-2222-3333-4444-555555555555")!!
        assertEquals("another AAGUID than this build's", AppKey.WRONG_SERVICE,
            (make(request = CreateRequest.own(otherAaguid, rp, web, ByteArray(32) { 1 }, byteArrayOf(1), listOf(-7L), emptyList())!!) as KeyOutcome.Trouble).sentence)
        scopeInUse = null
        assertEquals("no sign-in host set", AppKey.WRONG_SERVICE, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(AppKey.WRONG_SERVICE, (make() as KeyOutcome.Trouble).sentence)
        assertEquals("no chip call", callsBefore, chip.calls)
        assertEquals("no fingerprint asked", askedBefore, asked)
    }

    @Test
    fun pk31AKeyTheServerRefusedIsDiscardedOnlyWhileNew() {
        val a = registered(byteArrayOf(1))
        val other = registered(byteArrayOf(2))
        val made = (make(byteArrayOf(1)) as KeyOutcome.Done).value
        assertTrue(key.discard(made.credentialId))
        assertTrue(!key.discard(made.credentialId))
        assertTrue("a confirmed key is never discarded", !key.discard(a.credentialId))
        assertEquals("the confirmed key and the other person's key stay",
            setOf(a, other).map { AppKey.PREFIX + WebAuthn.b64url(it.credentialId) }.toSet(), chip.keys.keys)
        assertEquals(2, records().size)
    }

    @Test
    fun pk32TheAppsOwnEnrolmentReplacesThePersonsKeyTheServerHolds() {
        val a = registered()
        val b = (make(request = create(excluded = listOf(a.credentialId))) as KeyOutcome.Done).value
        assertEquals("A kept until the server took B", 2, chip.keys.size)
        assertArrayEquals(a.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        assertTrue(key.confirmed(b.credentialId))
        assertEquals(setOf(AppKey.PREFIX + WebAuthn.b64url(b.credentialId)), chip.keys.keys)
        // The QR route keeps the spec's refusal.
        assertEquals(KeyOutcome.AlreadyRegistered,
            make(request = CreateRequest.fromHybrid(scope, rp, ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(b.credentialId))!!))
    }

    @Test
    fun pk33SeveralNewKeysOfOnePersonTheNewestSigns() {
        clock = 10
        val first = (make() as KeyOutcome.Done).value
        clock = 20
        val second = (make() as KeyOutcome.Done).value
        assertArrayEquals(second.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
        assertArrayEquals(second.credentialId, (signIn(get(first.credentialId, second.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertArrayEquals("named alone, the older one signs", first.credentialId, (signIn(get(first.credentialId)) as KeyOutcome.Done).value.credentialId)
        assertEquals(2, chip.keys.size)
        // New keys of two people: still MANY.
        make(byteArrayOf(2))
        assertEquals(AppKey.MANY, (signIn(get()) as KeyOutcome.Trouble).sentence)
    }

    @Test
    fun pk33AClockSetBackCannotReorderTheNewKeys() {
        clock = 1000
        make()
        clock = 5 // the phone's clock was set back
        val later = (make() as KeyOutcome.Done).value
        assertEquals("$rp AQ new 1001", records()[WebAuthn.b64url(later.credentialId)])
        assertArrayEquals("the last one made signs", later.credentialId, (signIn(get()) as KeyOutcome.Done).value.credentialId)
    }

    @Test
    fun pk32AnExcludeListNamingAnotherPersonTooStillRefuses() {
        val a = registered(byteArrayOf(1))
        val other = (make(byteArrayOf(2)) as KeyOutcome.Done).value
        val before = chip.keys.keys.toSet()
        assertEquals(KeyOutcome.AlreadyRegistered, make(request = create(byteArrayOf(1), excluded = listOf(a.credentialId, other.credentialId))))
        assertEquals(before, chip.keys.keys)
    }

    @Test
    fun pk32ThePasskeyServiceRouteKeepsTheSpecsRefusal() {
        val a = registered()
        val supplied = CreateRequest.supplied(scope, rp, web, ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(a.credentialId))!!
        assertTrue(!supplied.enrolment)
        assertTrue(create().enrolment)
        assertEquals(KeyOutcome.AlreadyRegistered, make(request = supplied))
        assertEquals(1, chip.keys.size)
    }

    @Test
    fun pk24OldOrBrokenRecordFormsAreDamagedAndNeverSign() {
        val id = WebAuthn.b64url(ByteArray(32) { 3 })
        chip.keys[AppKey.PREFIX + id] = chip.pair()
        val prefs = app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE)
        for (broken in listOf("$rp AQ new", "$rp AQ new x", "$rp AQ new 99999999999999999999", "$rp AQ new -5", "$rp AQ ", "$rp AQ new 7 ", "$rp AQ old 7", "$rp  AQ")) {
            prefs.edit().clear().putString(id, broken).commit()
            assertEquals(broken, AppKey.DAMAGED, (signIn(get()) as KeyOutcome.Trouble).sentence)
            assertEquals(broken, AppKey.DAMAGED, (signIn(get(ByteArray(32) { 3 })) as KeyOutcome.Trouble).sentence)
        }
        assertEquals("no fingerprint asked", 0, asked)
    }

    @Test
    fun confirmingAKeyAlreadyConfirmedDeletesNothing() {
        val a = registered()
        val b = (make() as KeyOutcome.Done).value
        assertTrue(key.confirmed(a.credentialId))
        assertEquals("B kept", 2, chip.keys.size)
        assertEquals("$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
    }

    @Test
    fun aRecordThatCannotBeRemovedKeepsItsKeyAndStopsTheConfirmation() {
        val flaky = FlakyPrefs(app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE))
        val shaky = AppKey(app, chip, lockReady = { true }, owner = { null }, scope = { scope }, now = { clock }, records = flaky)
        var made: KeyOutcome<Created>? = null
        shaky.makeCredential(create(), touch) { made = it }
        val a = (made as KeyOutcome.Done).value
        assertTrue(shaky.confirmed(a.credentialId))
        shaky.makeCredential(create(), touch) { made = it }
        val b = (made as KeyOutcome.Done).value
        flaky.failRemove = true
        assertTrue("stopped", !shaky.confirmed(b.credentialId))
        assertTrue("A's key kept", AppKey.PREFIX + WebAuthn.b64url(a.credentialId) in chip.keys)
        assertEquals("$rp AQ", records()[WebAuthn.b64url(a.credentialId)])
        assertEquals("B still new", "$rp AQ new 7", records()[WebAuthn.b64url(b.credentialId)])
        assertTrue(!shaky.discard(b.credentialId))
        assertTrue(AppKey.PREFIX + WebAuthn.b64url(b.credentialId) in chip.keys)
    }

    @Test
    fun theLocksEraseClearsTheRecordsBeforeDeletingTheKeys() {
        registered()
        make(byteArrayOf(2))
        val seen = mutableListOf<Int>()
        chip.onDelete = { seen += records().size }
        key.forget()
        assertEquals("no record left at any key's deletion", listOf(0, 0), seen)
    }

    @Test
    fun pk22TwoKeysAndNoNameIsTrouble() {
        registered(byteArrayOf(1))
        registered(byteArrayOf(2))
        assertEquals(AppKey.MANY, (signIn(get()) as KeyOutcome.Trouble).sentence)
    }

    @Test
    fun pk23SignOutDeletesEveryKeyAlsoOneWithoutARecord() {
        make(byteArrayOf(1))
        make(byteArrayOf(2))
        chip.keys[AppKey.PREFIX + "orphan"] = chip.pair()
        chip.keys["app-lock"] = chip.pair()
        key.forget()
        assertEquals("the lock's own key is PhoneLock's", setOf("app-lock"), chip.keys.keys)
        assertTrue(records().isEmpty())
        // The real wipe paths call it (sign-out and a different person through PhoneLock.forget, the misses and a
        // new fingerprint through erase), and a chip that does not answer still empties the records.
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().putString("x", "y").commit()
        PhoneLock(app).forget()
        assertTrue(records().isEmpty())
        val lock = java.io.File("src/main/kotlin/com/example/erp/app/PhoneLock.kt").readText()
        assertEquals(2, Regex("AppKey\\.forget\\(app\\)").findAll(lock).count())
    }

    /**
     * P323 (the owner's agent's review, 22 December 2026): a wipe of the sign-in keys that was not whole says so: the chip
     * does not delete, still lists a key or does not answer, or the records or the counts stay. The rest goes all the same.
     */
    @Test
    fun p323_aWipeOfTheKeysThatWasNotWholeSaysSo() {
        val counters = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS)
        fun of(chip: KeyChip, records: SharedPreferences? = null) =
            AppKey(app, chip, lockReady = { true }, owner = { null }, scope = { scope }, now = { clock }, records = records)
        val alias = AppKey.PREFIX + "orphan"
        fun fill() {
            make()
            chip.keys[alias] = chip.pair()
        }
        fill()
        assertTrue("whole", key.forget())
        assertTrue("nothing there is whole too", key.forget())

        fill()
        chip.onDelete = { if (it == alias) throw ProviderException("the chip failed") }
        assertFalse("a key the chip does not delete", key.forget())
        assertEquals("the other key went", setOf(alias), chip.keys.keys)
        assertTrue(records().isEmpty())
        assertFalse(counters.exists())
        chip.onDelete = {}
        assertTrue("then possible", key.forget())

        fill()
        assertFalse("a key still listed", of(object : KeyChip by chip { override fun delete(alias: String) = Unit }).forget())
        assertFalse("no answer", of(object : KeyChip by chip { override fun aliases(): List<String> = throw ProviderException("no answer") }).forget())
        assertTrue(key.forget())

        fill()
        val flaky = FlakyPrefs(app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE)).apply { failRemove = true }
        assertFalse("the records stay", of(chip, flaky).forget())
        assertTrue("the keys went", chip.keys.isEmpty())
        assertTrue(key.forget())

        fill()
        counters.delete()
        java.io.File(counters, "left").mkdirs() // a folder in its place cannot be deleted
        try {
            assertFalse("the counts stay", key.forget())
            assertTrue("the keys went", chip.keys.isEmpty())
        } finally {
            counters.deleteRecursively()
        }
        assertTrue(key.forget())

        // What a write of the counts stopped half-way left goes too, and is no whole wipe while it stays.
        val half = java.io.File(app.noBackupFilesDir, AppKey.COUNTERS + ".new")
        half.writeText("name 1")
        assertTrue(key.forget())
        assertFalse("the half-written counts went", half.exists())
        java.io.File(half, "left").mkdirs()
        try {
            assertFalse("the half-written counts stay", key.forget())
        } finally {
            half.deleteRecursively()
        }
    }

    /**
     * P323 (the owner's agent's re-review of 7bf1241f1): while a wipe is due, a key that was not deleted keeps its record, so
     * the rerun deletes it by name though the chip lists nothing. Nobody can use the kept record, and the next person's key
     * is made as on a new phone once the wipe finished.
     */
    @Test
    fun p323_aKeyThatStayedKeepsItsRecordForTheRerunAndNobodyCanUseIt() {
        val made = registered()
        val blind = AppKey(app, object : KeyChip by chip { override fun aliases(): List<String> = emptyList() },
            lockReady = { true }, owner = { owned }, scope = { scope }, now = { clock })
        val note = app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE)
        note.edit().putBoolean(Account.WIPE_STARTED, true).commit()
        Account.noteSaved = true
        try {
            chip.onDelete = { throw ProviderException("the chip failed") }
            repeat(2) { run ->
                assertFalse("run $run", blind.forget())
                assertEquals("the record stays", 1, records().size)
            }
            // The lock is there and the sign-up still names the key, the worst case: nothing is signed or asked.
            val before = asked
            assertEquals(KeyOutcome.Gone, signed(AppKey.Purpose.CHECK_IN, "{}".toByteArray()))
            assertEquals(KeyOutcome.Gone, signIn(get(made.credentialId)))
            assertEquals("no fingerprint asked", before, asked)
            assertEquals("the start's clean-up leaves it to the wipe", 0, key.keepOnly(emptyList()))
            assertEquals(1, records().size)
            chip.onDelete = {}
            assertTrue("then possible", blind.forget())
            assertTrue(chip.keys.isEmpty())
            assertTrue(records().isEmpty())
        } finally {
            chip.onDelete = {}
            Account.noteSaved = false
            note.edit().clear().commit()
        }
        val next = registered(byteArrayOf(2))
        assertTrue("the next person", signIn(get(next.credentialId)) is KeyOutcome.Done)
        assertEquals(1, records().size)
    }

    /**
     * P323 (the owner's agent's review of 7b9ecc983): the storage refused the wipe's note, so only this run knows of the wipe:
     * the records go before the keys, and once the app is closed a key that stayed has no record and signs nothing.
     */
    @Test
    fun p323_withoutASavedNoteTheRecordsGoFirstAndAKeyThatStayedIsUnusable() {
        val made = registered()
        Account.noteStuck = true
        Account.noteSaved = false
        val seen = mutableListOf<Int>()
        chip.onDelete = { seen += records().size; throw ProviderException("the chip failed") }
        try {
            assertFalse(key.forget())
        } finally {
            Account.noteStuck = false // the app was closed: nothing knows of the wipe any more
            chip.onDelete = {}
        }
        assertEquals("no record left when the key was tried", listOf(0), seen)
        assertTrue("the key stayed", AppKey.PREFIX + WebAuthn.b64url(made.credentialId) in chip.keys)
        val before = asked
        assertEquals(KeyOutcome.Gone, signed(AppKey.Purpose.CHECK_IN, "{}".toByteArray()))
        assertEquals(KeyOutcome.Gone, signIn(get(made.credentialId)))
        assertEquals("no fingerprint asked", before, asked)
    }

    @Test
    fun pk24ADamagedRecordSignsNothing() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().putString(WebAuthn.b64url(ByteArray(16)), "$rp not-base64!").commit()
        assertEquals(AppKey.DAMAGED, (signIn(get()) as KeyOutcome.Trouble).sentence)
        assertEquals(0, asked)
        // A new key for the person, once the server took it, clears it.
        registered()
        assertEquals(1, records().size)
        assertNull(records()[WebAuthn.b64url(ByteArray(16))])
        assertTrue(signIn(get()) is KeyOutcome.Done)
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AppKeyRequestTest {
    private val app = RuntimeEnvironment.getApplication()
    private val chip = SoftChip()
    private val key = AppKey(app, chip, lockReady = { true }, owner = { null }, scope = { KeyScope.of("example.com") })
    private val scope = KeyScope.of("example.com")!!
    private var asked = 0
    private val touch: AskFingerprint = { _, signature, done, onMatch ->
        asked++
        done(onMatch(signature))
    }

    @Test
    fun pk28AKeyTheServerAlreadyHoldsOrNoEs256MakesNothing() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        fun make(request: CreateRequest): KeyOutcome<Created> {
            var result: KeyOutcome<Created>? = null
            key.makeCredential(request, touch) { result = it }
            return result!!
        }
        val held = (make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), emptyList())!!) as KeyOutcome.Done).value
        assertEquals(1, asked)
        assertEquals(KeyOutcome.AlreadyRegistered, make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(held.credentialId))!!))
        assertEquals(KeyOutcome.NotSupported, make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-257L), emptyList())!!))
        assertTrue("an empty list means ES256 is taken", CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(2), emptyList(), emptyList())!!.takesEs256)
        assertEquals("no fingerprint asked, nothing made", 1, asked)
        assertEquals(1, chip.keys.size)
        // Another key named as registered (from another phone) does not stop this one, and deletes nothing here.
        assertTrue(make(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), listOf(ByteArray(32) { 5 }))!!) is KeyOutcome.Done)
        assertEquals("the earlier new key is kept until the route confirms one", 2, chip.keys.size)
        assertTrue(chip.keys.containsKey(AppKey.PREFIX + WebAuthn.b64url(held.credentialId)))
    }

    @Test
    fun theQrRoutesQuestionHasItsOwnTitle() {
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        val titles = mutableListOf<String>()
        val ask: AskFingerprint = { title, signature, done, onMatch ->
            titles += title
            done(onMatch(signature))
        }
        key.makeCredential(CreateRequest.fromHybrid(scope, "example.com", ByteArray(32), byteArrayOf(1), listOf(-7L), emptyList())!!, ask) {}
        key.getAssertion(GetRequest.fromHybrid(scope, "example.com", ByteArray(32), emptyList())!!, ask, AppKey.SIGN_ON_COMPUTER, AppKey.Route.COMPUTER) {}
        assertEquals(listOf(AppKey.MAKE, "Sign in on the computer"), titles)
    }
}

/** The phone's preferences, with a switch that makes every removal fail to write (a full or broken storage). */
private class FlakyPrefs(private val real: SharedPreferences) : SharedPreferences by real {
    var failRemove = false

    override fun edit(): SharedPreferences.Editor = Editor(real.edit())

    private inner class Editor(private val e: SharedPreferences.Editor) : SharedPreferences.Editor by e {
        private var removing = false

        override fun clear(): SharedPreferences.Editor = apply {
            removing = true
            e.clear()
        }

        override fun remove(key: String?): SharedPreferences.Editor = apply {
            removing = true
            e.remove(key)
        }

        override fun commit(): Boolean = if (failRemove && removing) false else e.commit()
    }
}

/** A software chip for the computer: the same calls as Android's key store, nothing in hardware (also the QR route's test). */
internal class SoftChip : KeyChip {
    val keys = mutableMapOf<String, KeyPair>()
    val challenges = mutableMapOf<String, ByteArray>()
    val destroyed = mutableSetOf<String>()
    var failMaking = false
    var failSigning = false
    var calls = 0
    var onDelete: (String) -> Unit = {}

    fun pair(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    override fun make(alias: String, challenge: ByteArray): Pair<ECPublicKey, List<ByteArray>> {
        calls++
        if (failMaking) throw ProviderException("the chip failed")
        val pair = pair()
        keys[alias] = pair
        challenges[alias] = challenge.copyOf()
        // b122: a real self-signed leaf, as the app checks its own attestation against x5c[0] (PK36).
        return pair.public as ECPublicKey to listOf(AndroidKeyAttestationTest.selfSigned(pair), "root".toByteArray())
    }

    override fun signer(alias: String): Signature? {
        calls++
        if (failSigning) throw ProviderException("the chip failed")
        if (alias in destroyed) throw KeyPermanentlyInvalidatedException()
        return keys[alias]?.let { Signature.getInstance("SHA256withECDSA").apply { initSign(it.private) } }
    }

    override fun delete(alias: String) {
        onDelete(alias)
        keys.remove(alias)
    }

    override fun aliases(): List<String> = keys.keys.toList()
}
