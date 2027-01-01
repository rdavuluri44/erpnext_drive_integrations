package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.util.Log
import androidx.fragment.app.FragmentActivity
import com.example.erp.core.Asserted
import com.example.erp.core.AttestationCheck
import com.example.erp.core.Attendance
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.LateSave
import com.example.erp.core.WebAuthn
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.SecureRandom
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.util.Base64

/** How one use of the app's own sign-in key ended. */
sealed interface KeyOutcome<out T> {
    class Done<T>(val value: T) : KeyOutcome<T>

    /** The person closed the fingerprint question. Nothing was made or signed. */
    data object Cancelled : KeyOutcome<Nothing>

    /**
     * No usable key on this phone for that account: never made here, or destroyed by the chip after a fingerprint was
     * added (or erased after the set misses). The route starts the approved sign-up.
     */
    data object Gone : KeyOutcome<Nothing>

    /**
     * This phone holds a key for the sign-in service, but the service's request names other keys and not this one.
     * Nothing was signed and the key is kept: the service's word alone never takes a key away.
     */
    data object NotNamed : KeyOutcome<Nothing>

    /** This phone already holds a key the server names as registered (`excludeCredentials`; WebAuthn's InvalidStateError). Nothing made. */
    data object AlreadyRegistered : KeyOutcome<Nothing>

    /** The server does not take ES256 (-7), the only kind of key this app makes (WebAuthn's NotSupportedError). Nothing made. */
    data object NotSupported : KeyOutcome<Nothing>

    /**
     * It did not work this time; [sentence] says why in plain words. A key already made is kept. [mayBeLost]: the look for the key got
     * no answer below Android 12, where a lost key looks the same ([KeyLookFailed]); never for a key that was found.
     */
    class Trouble(val sentence: String, val mayBeLost: Boolean = false) : KeyOutcome<Nothing>
}

/** Below Android 12 the key store gave no answer to the look for a key ([ChipKey.held]), so whether it is there is not known. */
internal class KeyLookFailed(cause: Exception) : GeneralSecurityException(cause)

/**
 * The phone's chip as the sign-in key uses it. The real one is [KeystoreChip]; the computer has no chip, so the
 * tests use a software stand-in that lives in the test folder only.
 */
internal interface KeyChip {
    /** Makes the key under [alias], with [challenge] inside its attestation; its public half and the attestation chain, leaf first. */
    fun make(alias: String, challenge: ByteArray): Pair<ECPublicKey, List<ByteArray>>

    /** A signer ready for one fingerprint match; null when there is no key under [alias] or it was destroyed, [KeyPermanentlyInvalidatedException] when only its use shows that. Every other error is a passing fault: the key stays. */
    fun signer(alias: String): Signature?

    fun delete(alias: String)

    fun aliases(): List<String>
}

/** One strong-fingerprint question around a signature: [PhoneLock.sign] on the phone, a stand-in in the tests. */
internal typealias AskFingerprint = (title: String, signature: Signature, done: (LockResult) -> Unit, onMatch: (Signature) -> LockResult) -> Unit

/**
 * b97: the app key's questions, each asked through MainActivity's one guard (the app-wide "a question is open" flag,
 * `askOnce`, `FingerprintQuestion.close`: a page left closes its question and nothing is saved from it). [checkIn]:
 * the signed check-in of P172, its key's outcome. [late]: the one question of a save kept to send later: the late
 * document signed with it where the key can sign, else the plain question ([askSigned]).
 */
class KeyQuestions(
    val checkIn: (signed: String, done: (KeyOutcome<ByteArray>) -> Unit) -> Unit,
    val late: (what: String, late: LateSave, document: String, done: (LateAnswer) -> Unit) -> Unit,
)

/**
 * b97 (MD: one fingerprint per save, never a second touch), as `askDecision`: [sign] has the app key sign through the
 * question [question] opens; its outcome goes to [signed], then [answer] gets the question's answer once. Where the key
 * cannot sign before any question is opened (no confirmed key, no lock key, another sign-in service, the chip not
 * answering), [plain] is asked instead (null: [answer] gets Cancelled and [signed] says why). Once the key's question
 * was opened, its answer is the answer: never a second question. Gives back how to close the open question.
 */
internal fun askSigned(
    sign: (ask: AskFingerprint, done: (KeyOutcome<ByteArray>) -> Unit) -> Unit,
    question: (title: String, signature: java.security.Signature, done: (LockResult) -> Unit, onMatch: (java.security.Signature) -> LockResult) -> () -> Unit,
    plain: ((done: (LockResult) -> Unit) -> () -> Unit)?,
    signed: (KeyOutcome<ByteArray>) -> Unit,
    answer: (LockResult) -> Unit,
): () -> Unit {
    var close: () -> Unit = {}
    var opened = false
    sign({ title, signature, done, onMatch -> opened = true; close = question(title, signature, done, onMatch) }) { outcome ->
        signed(outcome)
        when {
            outcome is KeyOutcome.Done -> answer(LockResult.Confirmed)
            !opened && plain != null && outcome !is KeyOutcome.Cancelled -> close = plain(answer) // Cancelled before a question: it ended meanwhile
            !opened || outcome is KeyOutcome.Cancelled -> answer(LockResult.Cancelled)
            outcome is KeyOutcome.Trouble -> answer(LockResult.Trouble(outcome.sentence))
            else -> answer(LockResult.Erased)
        }
    }
    return { close() }
}

/**
 * b97: a late save's answer from the key's [outcome] and the guarded question's [result]: signed only when both say so;
 * the plain question confirmed: kept without a late signature; else the words the plain question gives ([missWords]:
 * the tries left, as MainActivity's own question says them), never the check-in's "no key" sentence.
 */
internal fun lateAnswer(outcome: KeyOutcome<ByteArray>?, result: LockResult, missWords: () -> String?): LateAnswer = when {
    result is LockResult.Confirmed && outcome is KeyOutcome.Done -> LateAnswer.Signed(outcome.value)
    result is LockResult.Confirmed -> LateAnswer.Confirmed
    else -> LateAnswer.No((result as? LockResult.Trouble)?.sentence ?: missWords() ?: NOT_SIGNED)
}

/** b97: a signed document's outcome (the check-in's, the walk's) from the key's [outcome] and the guarded question's [result] (a page left: Cancelled). */
internal fun keyOutcome(outcome: KeyOutcome<ByteArray>?, result: LockResult): KeyOutcome<ByteArray> = when {
    result is LockResult.Confirmed && outcome is KeyOutcome.Done -> outcome
    result is LockResult.Cancelled -> outcome?.takeIf { it !is KeyOutcome.Done } ?: KeyOutcome.Cancelled
    result is LockResult.Trouble -> outcome?.takeIf { it is KeyOutcome.Trouble } ?: KeyOutcome.Trouble(result.sentence)
    result is LockResult.Erased -> KeyOutcome.Gone
    else -> KeyOutcome.Cancelled
}

/** b97: what the one fingerprint of a save kept to send later gave ([KeyQuestions.late]). */
sealed interface LateAnswer {
    /** The key signed the late document: sent with the record, so the background job may send it. Never logged. */
    class Signed(val signature: ByteArray) : LateAnswer

    /** The plain question was answered (the key could not sign): kept without a late signature, for the open app. */
    data object Confirmed : LateAnswer

    /** Nothing signed or confirmed; [why] for the person. Nothing is kept. */
    class No(val why: String) : LateAnswer
}

/**
 * The app's own sign-in key (P82, the owner 2 Dec 2026): one key per account, made in the phone's chip (StrongBox where the
 * phone has one, else its trusted environment), usable only for one strong fingerprint match each time, destroyed by
 * the chip when a fingerprint is added, never exported and never in a backup. The chip's rules are the lock's
 * ([ChipKey]). Its attestation carries the client data's hash, so the server can see the key was made in hardware
 * for this app (`android-key`).
 *
 * Called by nothing yet: the sign-in route (the passkey service on Android 14+, the app signing in for itself, or
 * the own QR route of the owner's trial) calls [makeCredential] and [getAssertion] once the owner's contract is posted. Nothing
 * here goes to the network. Aligned with the owner's P82 trial (`Keys.kt`, `Store.kt`, `CreateActivity.kt`) and contract: 32 random
 * bytes as the credential ID (the contract's recommendation; the trial used 16), the key named `passkey-<ID>`, the public details only in a plain file.
 *
 * Path table (`AppKeyTest`; the bytes' rows PK1-PK14 are in core `WebAuthn`):
 *
 * | Row  | Way in | Result |
 * |:--|:--|:--|
 * | PK15 | make a key for an account | a new key under a new name, its challenge the client data's hash; the record kept; the answer verifies with the key's public half |
 * | PK16 | fingerprint cancelled or missed at making; no lock key on the phone | no key and no record left behind; without the lock key nothing is made and no fingerprint asked, so a miss never erases a lock key that never existed (misses count in the lock's row: P82, 5 erase) |
 * | PK17 | make again for the same account | both keys kept until the route reports the server accepted the new one ([confirmed]: after enrolment step 3's redirect, or after the server accepted a sign-in with it); only then the older keys of that relying party and user go; a failed upload leaves the old key signing |
 * | PK18 | a different account | its own key; signing in for one never uses the other's |
 * | PK19 | sign in, no key here; or a key here, but not one the server names | no key: Gone; not named: NotNamed and the key kept; nothing signed, no fingerprint asked |
 * | PK20 | sign in after a fingerprint was added (the chip says at two looks that the key is destroyed) | key and record deleted, Gone |
 * | PK21 | the chip fails at making or signing for another reason | Trouble; a key already made is kept |
 * | PK22 | two keys of the same relying party, and the server names none | Trouble, nothing signed |
 * | PK23 | sign-out, a different person, the set misses, a new fingerprint (`PhoneLock.forget` and `erase`) | every sign-in key and record deleted, also a key without a record; the lock's own key untouched here. P323: while a wipe is due, a key that stayed keeps its record for the rerun, and no record is given out ([stored]) |
 * | PK24 | a damaged record | Trouble, nothing signed; cleared when a new key is confirmed |
 * | PK28 | the server names a key held here as registered, or takes no ES256 (an empty list means ES256 is taken) | AlreadyRegistered / NotSupported, nothing made, no fingerprint asked |
 * | PK29 | the server names a new key (a key it holds is not yet enrolled: contract 5.8) | nothing is confirmed or deleted here: a confirmed key named with it signs; only the new key named: it signs, and the old key stays until the route calls [confirmed] |
 * | PK30 | a request for another relying party than this build's, or no sign-in host set | Trouble, before any chip call or fingerprint question |
 * | PK31 | the server refused a key (`APP_KEY_REFUSED`) | [discard] deletes it here, only while it is new; a confirmed key and other accounts' keys stay |
 * | PK32 | the app's own enrolment (`CreateRequest.enrolment`, contract 2) while the person's key is held here and the server's exclude list names it | the new key is made; the old one stays until [confirmed]; other routes, and a list that also names another person's key, still AlreadyRegistered. The server removes a person's old key for a new one only in a re-key (contract 5.7 and 9; not built in the app yet): a first enrolment for a person who has an enrolled key is refused there (`already-enrolled`) |
 * | PK34 | a sign-in's counter (the owner's P173) | odd when the app signs itself in on this phone (3a, [Route.OWN]), even for a computer through the phone (3b, [Route.COMPUTER]); always above the last one sent with this key, kept before it is signed (a failed sign-in or a stop between signing and keeping never reuses one); wiped with the key. A count that is missing or damaged: Trouble NO_COUNT (the key never signs again); a count file that could not be read or written this time: Trouble NOT_KEPT, the key and its count stay |
 * | PK35 | sign a `signed` document for one of its fixed purposes (the signed check-in of P172, a boundary, and the four late-save signatures of BG-6) | the confirmed key, after the fingerprint, ECDSA P-256/SHA-256 over the purpose's prefix and then the JSON bytes `signed` decodes to (CI-2, the owner 6 Dec: never the ASCII of `signed`), never over the caller's bytes alone (so never over bytes shaped like a sign-in); `signed` not base64url without padding: Trouble, no fingerprint asked; no confirmed key, or (b109) not the one the sign-up names as this person's enrolled key: Gone, no fingerprint asked; cancelled: nothing signed |
 * | PK36 | the key's attestation (b122) | checked before it is kept or sent: a signature in loose DER whose r and s verify is re-encoded (lossless, "der fixed"); one that does not verify with x5c[0], or x5c[0] not the key in authData: the key deleted, one new key with one more fingerprint question; a second failure: Trouble SELF_CHECK, nothing kept or sent |
 * | PK33 | several new keys of one person named (or no names), no confirmed one | the newest new key signs (each record keeps a made-at number that only grows, whatever the clock does); keys of different people: Trouble MANY |
 *
 * Only a real phone shows: the attestation chain (Google's root, the TEE or StrongBox level, the challenge inside,
 * the app's package and signing key), StrongBox, the fingerprint question, and the chip destroying the key when a
 * fingerprint is added.
 */
@SuppressLint("UseKtx") // the suggested form hides whether a record was written
class AppKey internal constructor(
    context: Context,
    private val chip: KeyChip,
    private val lockReady: () -> Boolean,
    /**
     * b109: the credential ID of the key this phone's sign-up says is the person's and enrolled (`SignupStore`), or
     * null. [sign] and [arm] use only that record; any other confirmed record answers Gone, with no fingerprint asked.
     */
    private val owner: () -> ByteArray?,
    private val scope: () -> KeyScope? = { AppKey.scope() },
    private val now: () -> Long = System::currentTimeMillis,
    records: SharedPreferences? = null,
) {
    /** [owner] as above; left out (the wipe, the QR route's sign-ins): nothing is signed by [sign] or [arm]. */
    constructor(context: Context, owner: () -> ByteArray? = { null }) : this(context, KeystoreChip(context), { PhoneLock.hasKey(context) }, owner)

    private val app = context.applicationContext
    private val records = records ?: app.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    /**
     * PK34: each key's last sign-in counter, by the key's record name (a public number), in the no-backup folder (a
     * restored, older number would make every sign-in fail), written whole and atomically. Wiped with the key.
     */
    private val counters = Counters(java.io.File(app.noBackupFilesDir, COUNTERS))

    /** One fingerprint makes the key and signs its attestation. The route calls [confirmed] once the server took it. */
    fun makeCredential(activity: FragmentActivity, request: CreateRequest, title: String = MAKE, done: (KeyOutcome<Created>) -> Unit) =
        makeCredential(request, asker(activity), title, { what -> asker(activity, what) }, done)

    /**
     * One fingerprint signs one sign-in. [route]: the app's own sign-in on this phone ([Route.OWN], an odd counter), or
     * a computer through the phone ([Route.COMPUTER], an even counter; the own QR route also passes
     * [SIGN_ON_COMPUTER] as the [title]).
     */
    fun getAssertion(activity: FragmentActivity, request: GetRequest, title: String = SIGN, route: Route, done: (KeyOutcome<Asserted>) -> Unit) =
        getAssertion(request, asker(activity), title, route, done)

    /**
     * PK35: what the sign-in key may sign besides a sign-in, each with its own fixed first line. The key is a WebAuthn
     * key, so it never signs bytes a caller chose freely: what is signed always starts with one of these prefixes,
     * which no sign-in's bytes can (those start with the SHA-256 of the sign-in host's name). The four LATE_ ones are
     * the late-save signatures of BG-6 (the owner's contract 4aec240c266b): made with the fingerprint when a correction, an
     * offline check-out or a task write is saved to be sent later, so the send-only token alone can make none of them.
     */
    internal enum class Purpose(val prefix: String) {
        CHECK_IN("unformat-check-in-v1\n"),
        BOUNDARY("unformat-boundary-v1\n"),

        /** P298: a zone's fence drawn on the map (the server's site_boundary.DRAWN_CONTEXT); a walk's never passes for it. */
        DRAWN_ZONE("unformat-drawn-zone-v1\n"),
        LATE_SELF_CORRECT("unformat-late-self-correct-v1\n"),
        LATE_SELF_CHECK_OUT("unformat-late-self-check-out-v1\n"),
        LATE_TASK_ADD("unformat-late-task-add-v1\n"),
        LATE_TASK_ACT("unformat-late-task-act-v1\n"),

        /** S10 (core `SignedDecision`): a verify, approve or pay, signed through [arm]. */
        DECISION("unformat-decision-v1\n"),

        /**
         * #225 (owner, 24 December 2026): a drawn or walked new zone that its signer approves with the same fingerprint
         * (core `ZoneApproval`; the server's site_boundary.DRAWN_APPROVE_CONTEXT and WALK_APPROVE_CONTEXT). The question
         * says that it approves; a plain drawing or walk never passes for it.
         */
        DRAWN_ZONE_APPROVE("unformat-drawn-zone-approve-v1\n"),
        BOUNDARY_APPROVE("unformat-boundary-approve-v1\n"),
        ;

        companion object {
            /** b97: a late save's purpose (core `LateSave` names the same four prefixes; AppKeyTest holds them equal). */
            fun of(late: LateSave): Purpose = when (late) {
                LateSave.SELF_CORRECT -> LATE_SELF_CORRECT
                LateSave.SELF_CHECK_OUT -> LATE_SELF_CHECK_OUT
                LateSave.TASK_ADD -> LATE_TASK_ADD
                LateSave.TASK_ACT -> LATE_TASK_ACT
            }
        }
    }

    /**
     * PK35: the app key signs the [purpose]'s prefix followed by the JSON bytes that [document] (a document's `signed`
     * part, base64url without padding) decodes to (CI-2, the owner 6 Dec; core `Attendance.signatureInput`), ECDSA P-256 with SHA-256, after
     * one strong fingerprint match whose question says [title] (the signed check-in of P172 names what is signed). The
     * confirmed key of this build's sign-in service; none: Gone, more than one person's: Trouble. No counter and no
     * WebAuthn framing. Every signed document goes through here, so none can be signed over the ASCII of `signed`.
     */
    internal fun sign(activity: FragmentActivity, purpose: Purpose, document: String, title: String, done: (KeyOutcome<ByteArray>) -> Unit) =
        sign(purpose, document, asker(activity), title, done)

    internal fun sign(purpose: Purpose, document: String, ask: AskFingerprint, title: String, done: (KeyOutcome<ByteArray>) -> Unit) {
        val bytes = Attendance.signatureInput(document, purpose.prefix) ?: return done(KeyOutcome.Trouble(NOT_A_DOCUMENT))
        chosenSigner(done) { signer ->
            var signed: ByteArray? = null
            ask(title, signer, { result ->
                val value = signed
                done(if (result is LockResult.Confirmed && value != null) KeyOutcome.Done(value) else outcome(result))
            }) { matched ->
                matched.update(bytes)
                signed = matched.sign()
                LockResult.Confirmed
            }
        }
    }

    /**
     * S10 (core `SignedDecision` SD4): the decision's one fingerprint question ([title]) unlocks the key for one
     * signature, made right after by [Armed.sign] once the call's exact body is known (the screen builds it after the
     * question). The same key and checks as [sign]; what it signs always starts with the DECISION prefix.
     */
    internal fun arm(activity: FragmentActivity, title: String, done: (KeyOutcome<Armed>) -> Unit) = arm(asker(activity), title, done)

    internal fun arm(ask: AskFingerprint, title: String, done: (KeyOutcome<Armed>) -> Unit) {
        chosenSigner(done) { signer ->
            var held: Signature? = null
            ask(title, signer, { result ->
                val value = held
                done(if (result is LockResult.Confirmed && value != null) KeyOutcome.Done(Armed(value)) else outcome(result))
            }) { matched ->
                held = matched
                LockResult.Confirmed
            }
        }
    }

    /** One unlocked signature (SD4): signs one decision document, once; a second use, or a document not made here, signs nothing. */
    internal class Armed(private val signature: Signature) {
        private val used = java.util.concurrent.atomic.AtomicBoolean(false)

        fun sign(document: String): ByteArray? {
            val bytes = Attendance.signatureInput(document, Purpose.DECISION.prefix) ?: return null
            if (!used.compareAndSet(false, true)) return null
            return try {
                signature.update(bytes)
                signature.sign()
            } catch (e: Exception) { // the key store throws more kinds than it documents (a pruned operation: ProviderException)
                Log.e(TAG, "a decision could not be signed (${e.javaClass.simpleName})")
                null
            }
        }
    }

    /**
     * The confirmed key's signer for [then], or [done] with why there is none: Gone (none, destroyed, or b109: not the
     * [owner]'s, so a record the sign-up does not name as this person's enrolled key never signs), else [ready]'s answer.
     */
    private fun chosenSigner(done: (KeyOutcome<Nothing>) -> Unit, then: (Signature) -> Unit) {
        val rp = scope()?.rpId ?: return done(KeyOutcome.Trouble(WRONG_SERVICE))
        if (!lockReady()) return done(KeyOutcome.Trouble(NO_LOCK))
        val mine = owner() ?: return done(KeyOutcome.Gone)
        val record = stored().firstOrNull { !it.damaged && !it.fresh && it.rpId == rp && it.credentialId.contentEquals(mine) } ?: return done(KeyOutcome.Gone)
        ready(record, done, then)
    }

    /**
     * The signer of [record]'s key for [then] ([ChipKey.use]), or [done]: Gone (the key and its record deleted), Trouble (the chip
     * did not answer: both kept), or Cancelled (the question ended in the pause between two looks: both kept, nothing asked).
     */
    private fun ready(record: Stored, done: (KeyOutcome<Nothing>) -> Unit, then: (Signature) -> Unit) {
        var paused = false
        var question: (() -> Unit)? = null
        ChipKey.use(
            look = { chip.signer(PREFIX + record.name) },
            pause = { again ->
                paused = true
                // The caller has set how its question is closed by the next pass of the main loop; another one later: this one is over.
                Handler(Looper.getMainLooper()).postAtFrontOfQueue { question = FingerprintQuestion.close }
                val here = { question === FingerprintQuestion.close && stored().any { it.name == record.name } }
                ChipKey.later(app, here, ended = { done(KeyOutcome.Cancelled) }, again)
            },
        ) { looked ->
            val signer = looked.getOrNull()
            val error = looked.exceptionOrNull()
            when {
                signer != null -> then(signer)
                // Destroyed at its use, twice; or no key at the first look. No key only at the second look is left to the next use.
                error is KeyPermanentlyInvalidatedException || (error == null && !paused) -> {
                    Log.i(TAG, "the sign-in key is gone")
                    forgetOne(record.name)
                    done(KeyOutcome.Gone)
                }
                else -> {
                    Log.e(TAG, "the chip did not answer", error)
                    done(KeyOutcome.Trouble(CHIP, mayBeLost = error is KeyLookFailed))
                }
            }
        }
    }

    /** P173: what a sign-in's counter says (contract section 3). */
    enum class Route { OWN, COMPUTER }

    /** PK34: what asking for a key's next counter gave. */
    private sealed interface Count {
        /** The number to sign with, kept already. */
        class Next(val value: Long) : Count

        /** The key has no count any more (missing, damaged, or used up): it can never sign in again ([NO_COUNT]). */
        data object Lost : Count

        /** The count file could not be read or written this time (a full phone): the key and its count stay ([NOT_KEPT]). */
        data object NotKept : Count
    }

    /**
     * PK34: the smallest number above the last one kept for [name] with the route's parity (odd: the app's own
     * sign-in; even: a computer through the phone), written before it is used: a sign-in that fails or a stop after
     * the signing can only skip numbers, never send one twice or go back.
     */
    private fun nextCounter(name: String, route: Route): Count = synchronized(Counters) {
        // A key without its count (a file read well that has no entry for it, or damaged content) never guesses: it
        // cannot sign until a new key is made. A file that could not be read this time says nothing about the count.
        val last = try {
            counters.read()?.get(name)
        } catch (e: java.io.IOException) {
            return Count.NotKept
        } ?: return Count.Lost
        var next = last + 1
        if ((next % 2L == 1L) != (route == Route.OWN)) next++
        if (next > 0xFFFFFFFFL) return Count.Lost
        val kept = counters.put(name, next) && runCatching { counters.read()?.get(name) }.getOrNull() == next
        if (kept) Count.Next(next) else Count.NotKept
    }

    /** [what]: the question's second line (PK36's remake says why it asks again). */
    private fun asker(activity: FragmentActivity, what: String? = null): AskFingerprint = { title, signature, done, onMatch ->
        PhoneLock(app).sign(activity, title, signature, done, onMatch, what)
    }

    /** [remake]: how PK36's one remake asks, given its second line ([MAKE_AGAIN_WHAT]; the phone shows it under the title). */
    internal fun makeCredential(request: CreateRequest, ask: AskFingerprint, title: String = MAKE, remake: (what: String) -> AskFingerprint = { ask }, done: (KeyOutcome<Created>) -> Unit) {
        // PK25 again, here: only this build's sign-in host, before any chip call or fingerprint question.
        val scope = scope()
        if (scope == null || request.rpId != scope.rpId || !request.aaguid.contentEquals(scope.aaguid)) return done(KeyOutcome.Trouble(WRONG_SERVICE))
        // PK16: the sign-in key's misses count in the lock's row, so it is made only beside a lock key.
        if (!lockReady()) return done(KeyOutcome.Trouble(NO_LOCK))
        if (!request.takesEs256) return done(KeyOutcome.NotSupported)
        // PK28, PK29: a key held here that the server names as registered refuses (the spec), and nothing is confirmed
        // or deleted on that word alone. PK32: the app's own enrolment (contract 2) for the same person goes ahead,
        // and the old key stays here until confirmed(); every other route keeps the spec's refusal. The server removes
        // a person's old key when it accepts a new one only in a re-key (contract 5.7 and 9; not built in the app
        // yet): a first-enrolment invitation for a person who has an enrolled key is refused there (`already-enrolled`).
        val excludedHere = stored().filter { !it.damaged && it.rpId == request.rpId && request.excludes(it.credentialId) }
        val ownReKey = request.enrolment && excludedHere.all { it.userHandle.contentEquals(request.userHandle) }
        if (excludedHere.isNotEmpty() && !ownReKey) return done(KeyOutcome.AlreadyRegistered)
        makeChecked(request, ask, title, remake, done)
    }

    /**
     * PK36 (b122): one key made and its attestation checked by the app itself before anything is kept or sent
     * ([AttestationCheck], the server's signature and leaf-key checks). A signature in loose DER whose r and s verify is
     * re-encoded (lossless). One that does not verify: the key is deleted and, while [again] is set, a new key is made
     * once through it (a new name, one more fingerprint question, [MAKE_AGAIN]); a second failure stops with
     * [SELF_CHECK], nothing kept.
     */
    private fun makeChecked(request: CreateRequest, ask: AskFingerprint, title: String, again: ((what: String) -> AskFingerprint)?, done: (KeyOutcome<Created>) -> Unit) {
        val hash = request.clientData.hash
        val credentialId = ByteArray(ID_BYTES).also { SecureRandom().nextBytes(it) }
        val alias = PREFIX + WebAuthn.b64url(credentialId)
        val (authData, chain, signer) = try {
            val (key, madeChain) = chip.make(alias, hash)
            val ready = chip.signer(alias) ?: throw GeneralSecurityException("the key just made is not there")
            Triple(WebAuthn.registrationData(request.rpId, request.aaguid, credentialId, key), madeChain, ready)
        } catch (e: Exception) { // the phone's key store throws more kinds than it documents (as in PhoneLock)
            Log.e(TAG, "the sign-in key could not be made", e)
            deleteKey(alias)
            done(KeyOutcome.Trouble(NOT_MADE))
            return
        }
        var made: Created? = null
        var failedCheck = false
        ask(title, signer, { result ->
            val value = made
            if (result is LockResult.Confirmed && value != null) {
                done(KeyOutcome.Done(value))
            } else {
                deleteKey(alias)
                when {
                    failedCheck && again != null -> {
                        Log.w(TAG, "key self-check: failed, remade once")
                        // PhoneLock opens the new question one main-loop pass later, never inside this answer.
                        makeChecked(request, again(MAKE_AGAIN_WHAT), MAKE_AGAIN, null, done)
                    }
                    failedCheck -> {
                        Log.w(TAG, "key self-check: failed again, nothing sent")
                        done(KeyOutcome.Trouble(SELF_CHECK))
                    }
                    else -> done(outcome(result))
                }
            }
        }) { matched ->
            matched.update(WebAuthn.signedBytes(authData, hash))
            val signed = matched.sign()
            // PK36: never an attestation the app cannot verify itself; loose DER of the same r and s is re-encoded.
            val fixed = AttestationCheck.canonical(signed)
            val created = fixed?.let { Created(credentialId, request.clientData.json, authData, it, chain) }
            if (created == null || !AttestationCheck.of(created, hash).passes) {
                failedCheck = true
                return@ask LockResult.Trouble(SELF_CHECK)
            }
            if (!fixed.contentEquals(signed)) Log.w(TAG, "key self-check: der fixed")
            // Kept beside any older key, marked new, until the route reports the server took it ([confirmed]).
            // Made-at only grows (the clock may be set back): the newest key is always the last one made.
            val madeAt = maxOf(now(), (stored().maxOfOrNull { it.madeAt } ?: 0) + 1)
            // PK34: the key's count starts at 0 (the enrolment's) before its record exists, so no record lacks one.
            if (!synchronized(Counters) { counters.start(WebAuthn.b64url(credentialId)) }) return@ask LockResult.Trouble(NOT_KEPT)
            if (!records.edit().putString(WebAuthn.b64url(credentialId), request.rpId + " " + WebAuthn.b64url(request.userHandle) + " " + NEW + " " + madeAt).commit()) {
                return@ask LockResult.Trouble(NOT_KEPT)
            }
            made = created
            LockResult.Confirmed
        }
    }

    /**
     * PK17: the route's call once the server accepted the key [credentialId]: after enrolment step 3 answered
     * `xak-flow-redirect`, or after the server accepted a sign-in made with it. Never on the server merely naming the
     * key (contract 5.8: a key can be held there without being enrolled). The older keys of the same relying party and
     * user, and damaged records, go; the key is no longer new. False when no such key is here, or a removal failed.
     * A key already confirmed: nothing is done (true), so a newer new key is never deleted by it.
     */
    fun confirmed(credentialId: ByteArray): Boolean {
        val held = stored()
        val key = held.firstOrNull { !it.damaged && it.credentialId.contentEquals(credentialId) } ?: return false
        if (!key.fresh) return true
        // The older keys first (each record before its chip key), the new key marked confirmed last: a stop half-way
        // leaves the new key still new, and the next confirmation finishes the job.
        val older = held.filter { it.damaged || (it !== key && it.rpId == key.rpId && it.userHandle.contentEquals(key.userHandle)) }
        if (!older.all { forgetOne(it.name) }) return false
        return records.edit().putString(key.name, key.rpId + " " + WebAuthn.b64url(key.userHandle)).commit()
    }

    /**
     * b109: the sign-up gave up the key [credentialId] (a new key asked for, or the service no longer takes it): its
     * record and chip key go, confirmed or not. True when no record of it is left (none was here, or it was removed);
     * false only when its record could not be removed (the caller keeps its name and tries again).
     */
    fun giveUp(credentialId: ByteArray): Boolean {
        val key = stored().firstOrNull { !it.damaged && it.credentialId.contentEquals(credentialId) } ?: return true
        return forgetOne(key.name)
    }

    /**
     * b109: at start, every confirmed record that is not in [keep] (the sign-up's enrolled key and the key it is making)
     * is given up: left over from "Ask for a new key" under older builds, it could still sign a computer's sign-in.
     * New keys and damaged records are left to their own rules. Gives back how many went.
     */
    fun keepOnly(keep: List<ByteArray>): Int =
        stored().filter { !it.damaged && !it.fresh && keep.none { id -> id.contentEquals(it.credentialId) } }.count { forgetOne(it.name) }

    /**
     * The server refused this key (`APP_KEY_REFUSED`): the contract says delete it here too, which is only ever a new
     * key. A confirmed key stays (a refusal of it is the server's to fix, not a reason to lock the person out).
     */
    fun discard(credentialId: ByteArray): Boolean {
        val key = stored().firstOrNull { !it.damaged && it.fresh && it.credentialId.contentEquals(credentialId) } ?: return false
        return forgetOne(key.name)
    }

    internal fun getAssertion(request: GetRequest, ask: AskFingerprint, title: String = SIGN, route: Route, done: (KeyOutcome<Asserted>) -> Unit) {
        if (request.rpId != scope()?.rpId) return done(KeyOutcome.Trouble(WRONG_SERVICE))
        if (!lockReady()) return done(KeyOutcome.Trouble(NO_LOCK))
        val held = stored()
        // PK29: a confirmed key the server takes signs; a new key signs only when no confirmed one is taken. Nothing is
        // confirmed or deleted here: that is the route's call once the server accepted the sign-in.
        val named = held.filter { !it.damaged && it.rpId == request.rpId && request.allows(it.credentialId) }
        val confirmedOnes = named.filter { !it.fresh }
        // PK33: several new keys of one person and no confirmed one (attempts whose end never came): the newest one.
        val newest = named.maxByOrNull { it.madeAt }
        val onePerson = newest != null && named.all { it.userHandle.contentEquals(newest.userHandle) }
        val mine = when {
            confirmedOnes.isNotEmpty() -> confirmedOnes
            onePerson -> listOfNotNull(newest)
            else -> named
        }
        val record = when {
            mine.size > 1 -> return done(KeyOutcome.Trouble(MANY))
            mine.isEmpty() && held.any { it.damaged } -> return done(KeyOutcome.Trouble(DAMAGED))
            // PK19: a key is here, the server named others: not a lost key. It stays, and the route says so.
            mine.isEmpty() && held.any { it.rpId == request.rpId } -> return done(KeyOutcome.NotNamed)
            mine.isEmpty() -> return done(KeyOutcome.Gone)
            else -> mine.single()
        }
        ready(record, done) { signer ->
            val counter = when (val count = nextCounter(record.name, route)) {
                is Count.Next -> count.value
                Count.Lost -> return@ready done(KeyOutcome.Trouble(NO_COUNT))
                Count.NotKept -> return@ready done(KeyOutcome.Trouble(NOT_KEPT))
            }
            val authData = WebAuthn.assertionData(request.rpId, counter)
            var signed: Asserted? = null
            ask(title, signer, { result ->
                val value = signed
                done(if (result is LockResult.Confirmed && value != null) KeyOutcome.Done(value) else outcome(result))
            }) { matched ->
                matched.update(WebAuthn.signedBytes(authData, request.clientData.hash))
                signed = Asserted(record.credentialId, request.clientData.json, authData, matched.sign(), record.userHandle)
                LockResult.Confirmed
            }
        }
    }

    /**
     * PK23: every sign-in key of this app and every record go, also a key whose record was lost. P323: false when a
     * record, a counter or a key could not be removed, or the chip still lists a key or does not answer; each is tried all
     * the same. While a wipe is due ([Account.wipeDue]) and its note is on the storage ([Account.noteSaved]) the keys go
     * first and the records only when every key is gone (the owner's agent's re-review of 7bf1241f1): the rerun then deletes
     * a key that stayed by its name (Android's list is empty also when it cannot list), and [stored] gives no record out
     * meanwhile. Otherwise the records go first, whatever becomes of the keys, so a key that stayed has no record and is
     * unusable; a rerun then finds it only in the chip's list. So it is at the lock's erase, which is not run again, and at a
     * wipe whose note was refused before its steps (his review of 7b9ecc983), also when an earlier start's note is still on
     * the storage or the note is written after the steps: that is not known yet here.
     */
    internal fun forget(): Boolean {
        val inChip = listed().orEmpty()
        val named = records.all.keys.map { PREFIX + it }
        fun clear() = records.edit().clear().commit()
        val early = !(Account.wipeDue(app) && Account.noteSaved) && clear()
        val counted = synchronized(Counters) { counters.clear() }
        if (!counted) Log.e(TAG, "the sign-in counters could not be cleared")
        val deleted = (inChip + named).toSet().map(::deleteKey)
        val gone = deleted.all { it } && listed()?.isEmpty() == true
        val cleared = early || (gone && clear())
        if (!cleared) Log.e(TAG, "the sign-in key records stay")
        return gone && counted && cleared
    }

    /** The sign-in keys the chip lists; null when it does not answer. */
    private fun listed(): List<String>? = try {
        chip.aliases().filter { it.startsWith(PREFIX) }
    } catch (e: Exception) {
        Log.e(TAG, "the chip did not list its keys", e)
        null
    }

    /**
     * The record first, then the chip key: a stop in between leaves an unusable key that the next wipe finds. False
     * (and the key kept) when the record could not be removed, so no record ever names a key that is gone.
     */
    private fun forgetOne(name: String): Boolean {
        if (!records.edit().remove(name).commit()) {
            Log.e(TAG, "a sign-in key record could not be removed; its key is kept")
            return false
        }
        deleteKey(PREFIX + name)
        if (!synchronized(Counters) { counters.remove(name) }) Log.e(TAG, "a sign-in counter could not be removed")
        return true
    }

    private fun deleteKey(alias: String): Boolean = try {
        chip.delete(alias)
        true
    } catch (e: Exception) {
        // No route can reach this key again: callers remove the record too, and while a wipe is due, when forget() keeps it,
        // stored() gives none out. The next wipe tries every key again that has a record or that the chip lists (P323: it
        // stays unfinished until they are gone).
        Log.e(TAG, "a sign-in key could not be deleted", e)
        false
    }

    private fun outcome(result: LockResult): KeyOutcome<Nothing> = when (result) {
        LockResult.Cancelled -> KeyOutcome.Cancelled
        LockResult.Erased -> KeyOutcome.Gone
        is LockResult.Trouble -> KeyOutcome.Trouble(result.sentence)
        else -> KeyOutcome.Trouble(CHIP)
    }

    /** One record: `<credential ID>` -> `<relying party> <user handle>`, both public details, read strictly. */
    private class Stored(
        val name: String, val credentialId: ByteArray, val rpId: String, val userHandle: ByteArray, val fresh: Boolean, val madeAt: Long, val damaged: Boolean,
    )

    /**
     * `<credential ID>` -> `<relying party> <user handle>`, and ` new <made at, ms>` until [confirmed]. P323: none while a
     * wipe is due: a record it kept is the signed-out person's, and only [forget] may use it, to delete its key.
     */
    private fun stored(): List<Stored> = if (Account.wipeDue(app)) emptyList() else records.all.map { (name, value) ->
        val parts = (value as? String)?.split(' ')
        val id = decode(name)
        val handle = parts?.getOrNull(1)?.let(::decode)
        val fresh = parts?.getOrNull(2) == NEW
        val madeAt = parts?.getOrNull(3)?.takeIf { it.isNotEmpty() && it.all { c -> c in '0'..'9' } }?.toLongOrNull()
        if (parts == null || (parts.size != 2 && !(parts.size == 4 && fresh && madeAt != null)) || id == null || id.size != ID_BYTES ||
            handle == null || handle.size !in 1..64 || !WebAuthn.rpIdOk(parts[0])
        ) {
            Log.e(TAG, "a damaged sign-in key record")
            Stored(name, ByteArray(0), "", ByteArray(0), fresh = false, madeAt = 0, damaged = true)
        } else {
            Stored(name, id, parts[0], handle, fresh, madeAt ?: 0, damaged = false)
        }
    }

    private fun decode(text: String): ByteArray? = try {
        Base64.getUrlDecoder().decode(text).takeIf { WebAuthn.b64url(it) == text }
    } catch (e: IllegalArgumentException) {
        null
    }

    companion object {
        const val FILE = "app-key"
        const val COUNTERS = "app-key-counters"
        const val PREFIX = "passkey-"
        private const val ID_BYTES = 32 // the contract's recommendation (16 to 1023 allowed)
        private const val TAG = "AppKey"
        const val MAKE = "Make your sign-in key"

        /** PK36: the one remake's question, when the first key failed the app's own check. */
        const val MAKE_AGAIN = "Make your key again"
        const val MAKE_AGAIN_WHAT = "The first key did not come out right. Touch the sensor once more to make a new one."
        const val SELF_CHECK = "This phone made a sign-in key that did not pass its own check, twice, so nothing was sent. Tap Make my key to try again. If it happens again, ask your admin."
        const val SIGN = "Sign in with your fingerprint"
        const val SIGN_ON_COMPUTER = "Sign in on the computer"

        /** L5: the second line of the own QR route's fingerprint question. */
        const val SIGN_ON_COMPUTER_WHAT = "Only if you just scanned the code on the computer in front of you."
        private const val NEW = "new"
        const val NO_LOCK = "Make your fingerprint key for this app first, then try again."
        const val WRONG_SERVICE = "This request comes from a different login service, so your key was not used."
        const val NOT_MADE = "This phone could not lock a sign-in key to your fingerprint, so no key was made. Check that your fingerprint is saved in the phone's Settings."
        const val NO_COUNT = "This phone lost the count of its sign-in key, so it cannot sign in with it. Ask for a new key."
        const val NOT_KEPT = "This phone could not keep your sign-in key. Free some space on the phone and try again." // also: its count could not be read or kept this time
        const val CHIP = "Restart your phone." // the chip or its key store did not answer; never for a key that is gone
        const val MANY = "This phone holds sign-in keys of more than one person. Sign out, then sign in again."
        const val DAMAGED = "This phone's sign-in key record is damaged. Ask for a new key."
        const val NOT_A_DOCUMENT = "What was to be signed could not be read, so nothing was signed. Update the app."

        /** PK25: this build's scope, the private sign-in host and the owner's AAGUID; null (no key at all) when none is set. */
        fun scope(): KeyScope? = KeyScope.of(BuildConfig.SIGN_IN_HOST)

        /** Sign-out, a different person, the set misses, a new fingerprint: called by [PhoneLock] only. */
        fun forget(context: Context): Boolean = AppKey(context).forget()
    }
}

/** The real chip: Android's key store, StrongBox where present, the lock's rules ([ChipKey]). */
internal class KeystoreChip(context: Context) : KeyChip {
    private val hasStrongBox = context.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)

    private fun store() = KeyStore.getInstance(PhoneLock.STORE).apply { load(null) }

    override fun make(alias: String, challenge: ByteArray): Pair<ECPublicKey, List<ByteArray>> {
        val pair = ChipKey.preferStrongBox(hasStrongBox) { strongBox ->
            val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256)
                .setAttestationChallenge(challenge)
            ChipKey.everyUseStrongFingerprint(spec, strongBox)
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, PhoneLock.STORE).apply { initialize(spec.build()) }.generateKeyPair()
        }
        val store = store()
        val info = KeyFactory.getInstance(pair.private.algorithm, PhoneLock.STORE).getKeySpec(pair.private, KeyInfo::class.java)
        val chain = store.getCertificateChain(alias)
        // Anything weaker than asked, or a chain that does not belong to this key, is deleted at once.
        if (!ChipKey.asAsked(info) || chain.isNullOrEmpty() || !chain[0].publicKey.encoded.contentEquals(pair.public.encoded)) {
            store.deleteEntry(alias)
            throw GeneralSecurityException("the phone did not make the key as asked")
        }
        return pair.public as ECPublicKey to chain.map { it.encoded }
    }

    override fun signer(alias: String): Signature? {
        // As PhoneLock reads it: a fault of the store is thrown, and the callers keep the key.
        val key = try {
            ChipKey.held(alias)
        } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
            throw if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S && e !is KeyPermanentlyInvalidatedException) KeyLookFailed(e) else e
        } as? PrivateKey
        return key?.let { Signature.getInstance("SHA256withECDSA").apply { initSign(it) } }
    }

    override fun delete(alias: String) = store().deleteEntry(alias)

    override fun aliases(): List<String> = store().aliases().toList()
}

/**
 * PK34: the keys' last sign-in counters, one line `<record name> <count>` each, in one file of the no-backup folder.
 * Read strictly (a damaged file is no counts at all: nothing signs, nothing restarts at 0) and replaced whole through a
 * temporary file, so a stop half-way leaves the old file. The companion object is the one lock of every [AppKey].
 */
internal class Counters(private val file: java.io.File) {
    companion object

    private val next = java.io.File(file.parentFile, file.name + ".new")

    /** Null when the file's content is damaged; empty when there is none. Throws when it could not be read this time. */
    @Throws(java.io.IOException::class)
    fun read(): Map<String, Long>? {
        if (!file.exists()) return emptyMap()
        return file.readText().lines().filter { it.isNotEmpty() }.associate { line ->
            val parts = line.split(' ')
            val count = parts.getOrNull(1)?.toLongOrNull()
            if (parts.size != 2 || parts[0].isEmpty() || count == null || count !in 0..0xFFFFFFFFL) return null
            parts[0] to count
        }
    }

    fun put(name: String, count: Long): Boolean = change { all -> all?.plus(name to count) }

    /** Reads, changes and writes; false (and nothing written) when the file could not be read this time, or [to] gave null. */
    private fun change(to: (Map<String, Long>?) -> Map<String, Long>?): Boolean = try {
        to(read())?.let(::write) ?: false
    } catch (e: java.io.IOException) {
        false
    }

    /**
     * A key just made starts its own count at 0. A damaged file is replaced here (free space would not mend it): the
     * new key's name is new, so no existing key's count restarts; the other keys' counts were unreadable already and
     * stay missing ([AppKey.NO_COUNT]).
     */
    fun start(name: String): Boolean = change { all -> all.orEmpty() + (name to 0L) }

    fun remove(name: String): Boolean = change { all -> all.orEmpty() - name }

    /** P323: also what a write stopped half-way left. */
    fun clear(): Boolean = listOf(file, next).map { !it.exists() || it.delete() }.all { it }

    private fun write(all: Map<String, Long>): Boolean = try {
        java.io.FileOutputStream(next).use { out ->
            out.write(all.entries.joinToString("") { "${it.key} ${it.value}" + "\n" }.toByteArray())
            out.fd.sync()
        }
        // Replaces the old file in one step (File.renameTo refuses an existing target on some systems).
        java.nio.file.Files.move(next.toPath(), file.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING, java.nio.file.StandardCopyOption.ATOMIC_MOVE)
        syncFolder()
        true
    } catch (e: java.io.IOException) {
        false
    }

    /** The move itself is kept through a power cut only once the folder is synced. Best effort: the file is whole either way. */
    private fun syncFolder() {
        try {
            java.nio.channels.FileChannel.open(file.parentFile!!.toPath(), java.nio.file.StandardOpenOption.READ).use { it.force(true) }
        } catch (e: Exception) {
            // Some systems (the test computer) do not open a folder this way.
        }
    }
}
