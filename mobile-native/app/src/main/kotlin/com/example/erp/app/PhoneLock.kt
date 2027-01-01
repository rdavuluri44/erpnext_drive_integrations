package com.example.erp.app

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.security.KeyStoreException
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import android.util.Base64
import android.util.Log
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricPrompt
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.core.content.edit
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.Lifecycle
import com.example.erp.core.KeyLoss
import com.example.erp.core.KeyState
import com.example.erp.core.LockRules
import java.security.GeneralSecurityException
import java.security.Key
import java.security.KeyStore
import java.security.SecureRandom
import java.security.Signature
import java.security.UnrecoverableKeyException
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec

/** How one touch of the sensor ended. */
sealed interface LockResult {
    /** A match. [dataKey] is what the app's safe is locked with; it exists in memory only while the app is open. */
    class Opened(val dataKey: ByteArray) : LockResult

    /** The person closed the question. Nothing changed. */
    data object Cancelled : LockResult

    /** It did not work this time; [sentence] says why in plain words. The key is kept. */
    class Trouble(val sentence: String) : LockResult

    /** The key is gone (5 misses, or the phone's fingerprints changed). [PhoneLock.loss] says which. */
    data object Erased : LockResult

    /** A match that signed one decision ([PhoneLock.confirm]). */
    data object Confirmed : LockResult
}

/**
 * The fingerprint lock. A key is made inside the phone's secure chip and can be used only for the moment of one
 * strong fingerprint match: no PIN, no pattern. The chip destroys it when a fingerprint is added to the phone; the
 * app erases it after the set number of misses in a row (B45, 5 by default). That key locks a random data key, and the data key
 * is what opens the app: without a match there is nothing in the app's storage that can be read.
 */
class PhoneLock(context: Context) {
    private val app = context.applicationContext
    private val prefs = context.getSharedPreferences("lock", Context.MODE_PRIVATE)
    private val hasStrongBox = context.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)

    private fun store() = KeyStore.getInstance(STORE).apply { load(null) }

    val misses: Int get() = prefs.getInt(MISSES, 0)

    val loss: KeyLoss? get() = prefs.getString(LOSS, null)?.let { name -> KeyLoss.entries.find { it.name == name } }

    /**
     * Below Android 12 only: the last look for the lock's key got no answer, so the lock page says "Restart your phone." at once.
     * A look that finds the key ends it.
     */
    var silent = false
        private set

    /**
     * Below Android 12 only: the lock page offers "Set up again" ([setUpAgain]). The last look did not find the key, and the phone
     * was started again since the first look that did not find it (both boot counts known and different, never a guess).
     */
    var offered = false
        private set

    fun state(): KeyState {
        val begun = loss
        if (prefs.contains(WRAPPED)) {
            // An erase that was cut short after its first note is finished, whatever the key store says of a key already deleted.
            if (begun != null) erase(begun)
            // The locked data key is here but the chip no longer has its key: the phone removed it.
            // Erased only when the phone clearly says so ([ChipKey.held]); a key store that fails to answer leaves the key alone,
            // a locked app stays locked, and the next question asks the store again.
            else try {
                if (look() == null) erase(KeyLoss.NEW_FINGERPRINT) else answered()
            } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
                unanswered(e)
            }
        } else answered() // no key to ask about: a sign-out took it through another object of this class
        return when {
            prefs.contains(WRAPPED) -> KeyState.PRESENT
            loss != null -> KeyState.LOST
            else -> KeyState.NONE
        }
    }

    /**
     * With [loss]: a sign-in key the sign-in service had taken went with the lock's key, so an administrator has to
     * remove it there before a new one. False when no sign-in key was enrolled yet (the lock's key is made first).
     */
    val lostEnrolled: Boolean get() = prefs.getBoolean(LOST_ENROLLED, false)

    /** The person has read why the key is gone and asks for a new one. */
    fun forgetLoss() = prefs.edit(commit = true) { remove(LOSS); remove(LOST_ENROLLED) }

    /**
     * "Set up again" on the lock page, after its warning: the person's own choice, the only way a key that is not found below
     * Android 12 is ever given up. Nothing unless it is [offered], and the key store is asked once more first: a key that is
     * there again is kept, with the work, and the offer ends.
     */
    fun setUpAgain() {
        if (!offered || state() != KeyState.PRESENT) return
        if (offered) erase(KeyLoss.SET_UP_AGAIN) // still, after the look of [state]
    }

    /** A look for the key without an answer. The first "not found" notes the phone's boot count, which outlives the app's process. */
    private fun unanswered(why: Exception) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) return
        silent = true
        offered = false
        if (why !is ChipKey.NotFound) return
        val boot = Settings.Global.getInt(app.contentResolver, Settings.Global.BOOT_COUNT, -1)
        val first = prefs.getInt(SILENT_BOOT, -1)
        if (first < 0 && boot >= 0) prefs.edit(commit = true) { putInt(SILENT_BOOT, boot) }
        offered = first >= 0 && boot >= 0 && boot != first
    }

    /** The key was found, or there is none to look for: the next silence counts from its own first look. */
    private fun answered() {
        silent = false
        offered = false
        if (prefs.contains(SILENT_BOOT)) prefs.edit(commit = true) { remove(SILENT_BOOT) }
    }

    private fun erase(why: KeyLoss) {
        val first = loss ?: why // a later look at the empty store must not replace the real reason
        // Noted before anything goes, so a stop half-way (the erase then runs again, [state]) still knows it; never taken back by a later look.
        val enrolled = lostEnrolled || SignupStore(app).enrolled
        prefs.edit(commit = true) { putString(LOSS, first.name); if (enrolled) putBoolean(LOST_ENROLLED, true) }
        silent = false
        offered = false
        runCatching { store().deleteEntry(ALIAS) }
        Safe.wipe(app) // what the lost key protected can never be opened again
        SendSafe.wipe(app) // BG-1: the second safe and its key, and the job, go with it
        Session.lock() // also when the key went while the app was open
        com.example.erp.face.FaceKit.forget(app) // the face files were sealed with it too; after the lock, so none is written again (plan of 1 Dec)
        ChatStore.forget(app) // the chat store's key was in the safe: the store goes too (chat plan, C19)
        AppKey.forget(app) // the sign-in key too: after 5 misses the person onboards again (owner, 26 Nov, P82)
        ReceiverChip.forget(app) // and the number-check receiver's key (S6, b88)
        PhoneReports.forget(app) // P331: the unsent phone reports, their mark and name key (owner's review of PR #485)
        // And the sign-up's word that a key is enrolled, here and not only at the person's tap: else a stop of the app
        // in between would leave "Sign in with fingerprint" for a key that is gone, with no way on (second review, K1).
        SignupStore(app).forgetKey()
        prefs.edit(commit = true) { clear(); putString(LOSS, first.name); if (enrolled) putBoolean(LOST_ENROLLED, true) }
        // After the key is marked gone, so a signal arriving now is refused: no alert stays behind for a key that is gone.
        AlertCenter.clear(app)
    }

    /**
     * Sign-out, and a different person signing in: the key goes with everything it protected, and no "your key is
     * gone" page follows. P323 (the owner's agent's review, 22 December 2026): false while the chip has not let go of
     * one of this phone's keys, or does not answer; the wipe is then unfinished and runs again at the next start. The
     * locked data key goes here all the same, so a key left behind opens nothing.
     */
    @android.annotation.SuppressLint("UseKtx") // the suggested form hides whether the file was emptied
    fun forget(): Boolean {
        // P323 (Opus review of cfa697fe8, 4): a part that throws never keeps the later ones from going (the app's keys, the
        // lock's file, the alerts); the error goes on to the wipe at the end, which then counts as unfinished.
        var error: Throwable? = null
        fun part(run: () -> Boolean): Boolean = try {
            run()
        } catch (e: Throwable) {
            if (error == null || e is VirtualMachineError) error = e
            false
        }
        val key = part { ChipKey.gone(ALIAS) }
        val safe = part { Safe.wipe(app) }
        val send = part { SendSafe.wipe(app) } // BG-1: the second safe and its key, and the job
        part { Session.lock(); true }
        part { com.example.erp.face.FaceKit.forget(app) } // the face files go with the key (plan of 1 Dec)
        part { ChatStore.forget(app) } // and the chat store (chat plan, C19)
        val reports = part { PhoneReports.forget(app) } // P331: what is left of the phone reports (the owner and the MD, 22 Dec 2026)
        // The sign-up's word that a key is enrolled goes before the key itself: a stop of the app in between never
        // leaves "Sign in with fingerprint" for a key that is gone (second review, SF1). Erase has the other order (the
        // key first, then this word) and heals itself: its state() runs the erase again after a stop half-way.
        part { SignupStore(app).forgetKey(); true }
        val signInKey = part { AppKey.forget(app) } // and the app's own sign-in key (P82)
        val receiverKey = part { ReceiverChip.forget(app) } // and the number-check receiver's key (S6, b88)
        val lock = part { prefs.edit().clear().commit() }
        val alerts = part { AlertCenter.clear(app) }
        error?.let { throw it }
        // P323 (Opus re-review of a508a5c75, 3): false when a file could not be emptied or a key is still in the chip; the
        // wipe then counts as unfinished.
        return key && safe && send && reports && signInKey && receiverKey && lock && alerts
    }

    private fun generate(strongBox: Boolean) {
        val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
        ChipKey.everyUseStrongFingerprint(spec, strongBox)
        KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE).apply { init(spec.build()) }.generateKey()
    }

    /** Makes the chip's key, then reads back what the phone really did. Anything weaker than asked is deleted. */
    private fun makeChipKey(): SecretKey {
        ChipKey.preferStrongBox(hasStrongBox, ::generate)
        val key = store().getKey(ALIAS, null) as SecretKey
        val info = SecretKeyFactory.getInstance(key.algorithm, STORE).getKeySpec(key, KeyInfo::class.java) as KeyInfo
        if (!ChipKey.asAsked(info)) {
            store().deleteEntry(ALIAS)
            throw GeneralSecurityException("the phone did not lock the key as asked")
        }
        return key
    }

    /** One touch makes the key. Cancelled or failed: no key is left behind. */
    fun make(activity: FragmentActivity, done: (LockResult) -> Unit) {
        val cipher = try {
            Cipher.getInstance(AES_GCM).apply { init(Cipher.ENCRYPT_MODE, makeChipKey()) }
        } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
            runCatching { store().deleteEntry(ALIAS) }
            done(LockResult.Trouble("This phone could not lock a key to your fingerprint, so no key was made. Check that your fingerprint is saved in the phone's Settings."))
            return
        }
        ask(activity, "Make your key", cipher, countMisses = false, done = { result ->
            if (result !is LockResult.Opened) runCatching { store().deleteEntry(ALIAS) }
            done(result)
        }) { matched ->
            val dataKey = ByteArray(32).also { SecureRandom().nextBytes(it) }
            val locked = matched.iv + matched.doFinal(dataKey)
            Safe.wipe(app) // a new key starts with an empty safe
            SendSafe.wipe(app) // and an empty second safe (BG-1)
            com.example.erp.face.FaceKit.forget(app) // and with no face files (plan of 1 Dec)
            ChatStore.forget(app) // and with no chat store (chat plan, C19)
            prefs.edit(commit = true) { clear(); putString(WRAPPED, Base64.encodeToString(locked, Base64.NO_WRAP)) }
            LockResult.Opened(dataKey)
        }
    }

    /** One touch opens the app. A miss is counted and kept; the fifth in a row erases the key. */
    fun open(activity: FragmentActivity, done: (LockResult) -> Unit) {
        unlock(activity, "Open with your fingerprint", null, done) { LockResult.Opened(it) }
    }

    /**
     * One touch signs one decision. The question shows [what] is signed. It is the same proof as opening the app:
     * the chip releases the key only for a real match, and here the released data key is thrown away at once.
     * Misses count exactly as at the door, so a stranger with the open phone gets no free tries. Gives back how to
     * close the question (b77: when the page that asked goes; closing counts as cancelled, not as a miss).
     */
    fun confirm(activity: FragmentActivity, what: String, done: (LockResult) -> Unit): () -> Unit =
        unlock(activity, CONFIRM, what, done) {
            it.fill(0)
            LockResult.Confirmed
        }

    /**
     * b77: set while this lock erases the key inside a question (left set when the erase throws), so a caller that
     * catches a failed question never takes that throw for one: it is passed on as before.
     */
    @Volatile
    var erasing = false
        private set

    private fun unlock(activity: FragmentActivity, title: String, what: String?, done: (LockResult) -> Unit, result: (ByteArray) -> LockResult): () -> Unit {
        val wrapped = prefs.getString(WRAPPED, null)
        val locked = wrapped?.let { runCatching { Base64.decode(it, Base64.NO_WRAP) }.getOrNull() }
        val key = try {
            look() as? SecretKey
        } catch (e: Exception) { // a passing fault of the key store: the key is not lost, nothing is erased
            unanswered(e)
            done(LockResult.Trouble(AppKey.CHIP))
            return {}
        }
        if (locked == null || locked.size <= IV_BYTES || key == null) {
            erasing = true
            erase(KeyLoss.NEW_FINGERPRINT)
            erasing = false
            done(LockResult.Erased)
            return {}
        }
        var answered = false
        // Until the question is there (the pause of [ChipKey.use]) closing it only says so, once; the second look then does not run.
        var close: () -> Unit = { if (!answered) { answered = true; done(LockResult.Cancelled) } }
        fun ready(looked: Result<Cipher>) {
            answered = true
            val cipher = looked.getOrNull()
            if (cipher != null) {
                answered()
                close = ask(activity, title, cipher, countMisses = true, done = done, what = what) { matched ->
                    val dataKey = matched.doFinal(locked, IV_BYTES, locked.size - IV_BYTES)
                    prefs.edit(commit = true) { remove(MISSES) }
                    result(dataKey)
                }
                return
            }
            // Not a destroyed key. Keep it: erasing here would take a working key away for a passing fault.
            if (looked.exceptionOrNull() !is KeyPermanentlyInvalidatedException) return done(LockResult.Trouble(AppKey.CHIP))
            // The chip destroyed the key: a fingerprint was added, or the screen lock was removed.
            erasing = true
            erase(KeyLoss.NEW_FINGERPRINT)
            erasing = false
            done(LockResult.Erased)
        }
        ChipKey.use(
            look = { Cipher.getInstance(AES_GCM).apply { init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, locked, 0, IV_BYTES)) } },
            pause = { again ->
                val here = { !answered && !activity.isFinishing && !activity.isDestroyed && prefs.getString(WRAPPED, null) == wrapped }
                ChipKey.later(app, here, ended = { close() }, again)
            },
            then = ::ready,
        )
        return { close() }
    }

    /**
     * One touch signs with the app's own sign-in key ([AppKey], P82): the same strong-fingerprint question as the
     * door. Misses count in the same row as the door's and the set number erases the key (owner, 26 Nov: 5 misses in
     * a row erase the key and the person onboards again); a match resets the row. Gives back how to close the question
     * (the own QR route closes it when its sign-in ends first; closing counts as cancelled, not as a miss). [what]: the
     * question's second line (the own QR route's, [AppKey.SIGN_ON_COMPUTER_WHAT]); display only.
     */
    internal fun sign(
        activity: FragmentActivity, title: String, signature: Signature, done: (LockResult) -> Unit, onMatch: (Signature) -> LockResult, what: String? = null,
    ): () -> Unit =
        ask(activity, title, BiometricPrompt.CryptoObject(signature), countMisses = true, done = done, what = what) { crypto ->
            onMatch(crypto.signature!!).also { prefs.edit(commit = true) { remove(MISSES) } }
        }

    /**
     * One miss, written at once, so closing the app after a miss does not give the tries back. True when it erased:
     * the set number of misses in a row (B45), within the hard limits of [LockRules].
     */
    internal fun countMiss(): Boolean {
        val now = misses + 1
        prefs.edit(commit = true) { putInt(MISSES, now) }
        val erases = LockRules.erases(now, SettingsInUse.now.lockMisses)
        if (erases) erase(KeyLoss.MISSES)
        return erases
    }

    private fun ask(
        activity: FragmentActivity,
        title: String,
        cipher: Cipher,
        countMisses: Boolean,
        done: (LockResult) -> Unit,
        what: String? = null,
        onMatch: (Cipher) -> LockResult,
    ) = ask(activity, title, BiometricPrompt.CryptoObject(cipher), countMisses, done, what) { onMatch(it.cipher!!) }

    private fun ask(
        activity: FragmentActivity,
        title: String,
        crypto: BiometricPrompt.CryptoObject,
        countMisses: Boolean,
        done: (LockResult) -> Unit,
        what: String? = null,
        onMatch: (BiometricPrompt.CryptoObject) -> LockResult,
    ): () -> Unit {
        var finished = false
        var missedHere = false
        fun finish(result: LockResult) {
            if (!finished) {
                finished = true
                done(result)
            }
        }

        var shown: BiometricPrompt? = null
        fun open() {
            lateinit var prompt: BiometricPrompt
            prompt = BiometricPrompt(
                activity,
                ContextCompat.getMainExecutor(activity),
                object : BiometricPrompt.AuthenticationCallback() {
                    override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                        finish(answer(crypto, result.cryptoObject, onMatch))
                    }

                    override fun onAuthenticationFailed() {
                        if (!countMisses || finished) return
                        missedHere = true
                        if (countMiss()) {
                            finish(LockResult.Erased)
                            prompt.cancelAuthentication()
                        }
                    }

                    override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                        // Older Android versions report the miss that makes the phone lock its sensor only as a
                        // lockout, never as a miss. After a miss in this same question it is counted as one.
                        val lockout = errorCode == BiometricPrompt.ERROR_LOCKOUT || errorCode == BiometricPrompt.ERROR_LOCKOUT_PERMANENT
                        if (lockout && countMisses && missedHere && !finished && countMiss()) {
                            finish(LockResult.Erased)
                            return
                        }
                        finish(
                            when (errorCode) {
                                BiometricPrompt.ERROR_USER_CANCELED, BiometricPrompt.ERROR_NEGATIVE_BUTTON, BiometricPrompt.ERROR_CANCELED ->
                                    LockResult.Cancelled
                                BiometricPrompt.ERROR_LOCKOUT ->
                                    LockResult.Trouble("Too many tries on this phone. Wait half a minute, then try again.")
                                BiometricPrompt.ERROR_LOCKOUT_PERMANENT ->
                                    LockResult.Trouble("The phone has locked its fingerprint sensor. Unlock the phone once with its PIN or pattern, then try again.")
                                BiometricPrompt.ERROR_NO_BIOMETRICS ->
                                    LockResult.Trouble("No fingerprint is saved on this phone. Add yours in the phone's Settings.")
                                else -> LockResult.Trouble("The fingerprint sensor did not answer (code $errorCode). Try again.")
                            },
                        )
                    }
                },
            )
            val info = BiometricPrompt.PromptInfo.Builder()
                .setTitle(title)
                .apply { if (what != null) setDescription(what) }
                .setNegativeButtonText("Cancel")
                .setAllowedAuthenticators(BIOMETRIC_STRONG)
                .build()
            prompt.authenticate(info, crypto)
            shown = prompt
        }
        // b122: opened one main-loop pass later, never from inside an earlier question's answer: androidx sends that answer
        // and then removes its prompt, so a prompt opened at once reused the one being removed ("Client activity was
        // null") and its answer reached nobody. Closed before it opened: Cancelled, and it never opens.
        android.os.Handler(android.os.Looper.getMainLooper()).post {
            when {
                finished -> Unit
                activity.isFinishing || activity.isDestroyed -> finish(LockResult.Cancelled) // the screen went: an answer, never silence
                // b123: stopped with its state saved: androidx refuses to show the prompt then and never answers.
                activity.supportFragmentManager.isStateSaved || !activity.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED) ->
                    finish(LockResult.Cancelled)
                else -> open()
            }
        }
        return { if (!finished) shown?.cancelAuthentication() ?: finish(LockResult.Cancelled) } // a prompt reports ERROR_CANCELED: Cancelled
    }

    companion object {
        /** The chip failed after the match: the next try may be enough. */
        const val NOT_OPENED = "The phone's secure chip did not answer. Try again."

        /** b122: what a fingerprint answer for an earlier question gives ([answer]). */
        const val EARLIER = "The fingerprint answered an earlier question, so nothing was used. Try again."

        /**
         * b122: a match is used only with this question's own Signature or Cipher ([asked]). androidx keeps one callback per
         * screen: a question opened while an earlier system prompt is still alive (a second tap, touches that missed the
         * sensor) gets that earlier prompt's result, whose object belongs to another key and other bytes. Such an answer
         * signs and opens nothing ([EARLIER]); the real phone's refused key ("verifies=false sameKey=true") was this.
         */
        internal fun answer(asked: BiometricPrompt.CryptoObject, got: BiometricPrompt.CryptoObject?, onMatch: (BiometricPrompt.CryptoObject) -> LockResult): LockResult {
            if (got == null || got.signature !== asked.signature || got.cipher !== asked.cipher) {
                android.util.Log.w("PhoneLock", "other crypto object: stale result ignored")
                return LockResult.Trouble(EARLIER)
            }
            return runCatching { onMatch(got) }.getOrElse { LockResult.Trouble(NOT_OPENED) }
        }

        /** The title of a decision's fingerprint question (the lock's [confirm], and the app key's for a signed decision). */
        const val CONFIRM = "Confirm with your fingerprint"
        /** Whether this phone has its key, read without touching the key itself. For code that runs while the app is closed. */
        fun hasKey(context: Context): Boolean = context.getSharedPreferences("lock", Context.MODE_PRIVATE).contains(WRAPPED)

        /** Which key this is (its locked form, not a secret): a key erased and made anew is a different one. */
        fun keyId(context: Context): String? = context.getSharedPreferences("lock", Context.MODE_PRIVATE).getString(WRAPPED, null)

        /**
         * Every look for the lock's key ([ChipKey.held]). Below Android 12 a removed screen lock may show only as "not found", so an
         * open app locks at once then, on whatever thread looks; nothing is erased. Any other failure leaves it open: that is a passing fault.
         */
        internal fun look(): Key? = try {
            ChipKey.held(ALIAS)
        } catch (e: ChipKey.NotFound) {
            if (Session.isOpen) {
                Session.lock()
                if (!Looper.getMainLooper().isCurrentThread) lockedUnseen?.invoke()
            }
            throw e
        }

        /** The screen in front reads the lock again after a look off the main thread locked the app ([look]), so its page says why. */
        @Volatile
        internal var lockedUnseen: (() -> Unit)? = null

        /** An erase of the lock's key has begun; between its first note and its end the locked data key is still here ([hasKey]). */
        fun eraseBegun(context: Context): Boolean = context.getSharedPreferences("lock", Context.MODE_PRIVATE).contains(LOSS)
        const val STORE = "AndroidKeyStore"
        const val ALIAS = "app-lock"
        const val AES_GCM = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
        const val WRAPPED = "wrapped"
        const val MISSES = "misses"
        const val LOSS = "loss"
        private const val LOST_ENROLLED = "loss-enrolled"
        private const val SILENT_BOOT = "silent-boot"
    }
}

/**
 * The chip's rules for every key the app makes, the lock's and the app's own sign-in key ([AppKey]), in one place:
 * a fresh strong-biometric match for every use (no PIN), destroyed by the chip when a fingerprint is added,
 * StrongBox where the phone has one, and read back after making, so a key the phone made weaker is refused.
 */
internal object ChipKey {
    /** Below Android 12: the store said twice that it has no such key, which is no answer there ([held]). */
    class NotFound : GeneralSecurityException("not found, which is no answer below Android 12")

    fun everyUseStrongFingerprint(spec: KeyGenParameterSpec.Builder, strongBox: Boolean) {
        spec
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
        // A fresh match for every use. From Android 11 we can name "strong biometrics only"; on 9 and 10 "every
        // use" (-1) already means biometrics only, because a PIN cannot unlock a single-use key there.
        if (Build.VERSION.SDK_INT >= 30) spec.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
        else @Suppress("DEPRECATION") spec.setUserAuthenticationValidityDurationSeconds(-1)
        if (strongBox) spec.setIsStrongBoxBacked(true)
    }

    /** StrongBox where the phone has it; the phone's trusted environment where StrongBox says it cannot. */
    fun <T> preferStrongBox(hasStrongBox: Boolean, generate: (strongBox: Boolean) -> T): T =
        try {
            generate(hasStrongBox)
        } catch (e: StrongBoxUnavailableException) {
            generate(false)
        }

    /**
     * The key under [alias]; null only when the key store clearly says that it is gone: destroyed (Android's store throws
     * [UnrecoverableKeyException] without a cause), damaged for good ([damaged]), or not found at two looks with [LOOK_AGAIN_MS] between them. Every other
     * error is a passing fault of the store (from Android 12 on the same exception, with the store's error as its cause) and
     * is thrown on: the key may well be there, so the caller deletes nothing. `containsAlias` cannot tell: it answers false for every error.
     * Below Android 12 "not found" at both looks is no answer either, and thrown: there the store says the same when its own call
     * failed (agreed by the owner, 31 Dec 2026, for Android 9 to 11; docs/decisions.md). A key it calls destroyed is gone on every Android.
     */
    fun held(alias: String): Key? {
        fun look(): Key? = KeyStore.getInstance(PhoneLock.STORE).apply { load(null) }.getKey(alias, null)
        return try {
            look() ?: run {
                SystemClock.sleep(LOOK_AGAIN_MS) // on the main thread too, but only for a key that is about to be called lost
                look()
            } ?: if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) throw NotFound() else null
        } catch (e: UnrecoverableKeyException) {
            if (!lost(e)) throw e
            null
        }
    }

    /**
     * Whether [e] is the key store's clear word that a key is gone; every other error is a passing fault. The one place for it: the
     * lock's key, the sign-in key and the background sending's own key ([SendSafe.opened]) all ask here. Fetched: destroyed
     * (an error without a cause) or [damaged] for good; used: Android's own error for a destroyed key.
     */
    fun lost(e: Throwable?): Boolean = e is KeyPermanentlyInvalidatedException || (e is UnrecoverableKeyException && (e.cause == null || damaged(e)))

    /**
     * The one answer with a cause that is no passing fault: Android 13 and newer say "the key is corrupted and could not be
     * recovered" (`ERROR_KEY_CORRUPTED`). Any other code, and any older Android (no public code to read there), is a fault.
     */
    private fun damaged(e: UnrecoverableKeyException): Boolean =
        Build.VERSION.SDK_INT >= 33 && (e.cause as? KeyStoreException)?.numericErrorCode == KeyStoreException.ERROR_KEY_CORRUPTED

    /**
     * One use of a key: [look] makes it ready and [then] gets what came of it. A key called destroyed at its use
     * ([KeyPermanentlyInvalidatedException]) is looked at once more after [pause]; only that second look's answer counts. Every
     * other answer of the first look counts at once. [pause] waits [LOOK_AGAIN_MS] and runs the second look, or drops it.
     */
    fun <T> use(look: () -> T, pause: (again: () -> Unit) -> Unit, then: (Result<T>) -> Unit) {
        fun looked(): Result<T> = try {
            Result.success(look())
        } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
            Result.failure(e)
        }
        val first = looked()
        if (first.exceptionOrNull() is KeyPermanentlyInvalidatedException) pause { then(looked()) } else then(first)
    }

    /**
     * [use]'s pause for a question on the screen: the main thread goes on meanwhile. When the app was locked, a sign-out was
     * asked for or [here] says the question is over, [ended] runs instead of [again]: nothing is looked at, opened or erased.
     */
    fun later(app: Context, here: () -> Boolean, ended: () -> Unit, again: () -> Unit) {
        val open = Session.isOpen
        Handler(Looper.getMainLooper()).postDelayed({
            if ((open && !Session.isOpen) || Account.signOutDue(app) || !here()) ended() else again()
        }, LOOK_AGAIN_MS)
    }

    const val LOOK_AGAIN_MS = 300L

    /**
     * P323: the key under [alias] leaves the chip. True only when the chip took the deletion (a key that is not there is
     * taken too) and lists the key no more; false when it fails or does not answer, so a wipe never calls it done.
     */
    fun gone(alias: String): Boolean = try {
        val store = KeyStore.getInstance(PhoneLock.STORE).apply { load(null) }
        store.deleteEntry(alias)
        alias !in store.aliases().toList()
    } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
        Log.e("ChipKey", "a key could not be deleted", e)
        false
    }

    /** What the phone really did: in the chip, strong biometrics only, every use, destroyed by a new fingerprint, enforced by the chip. */
    fun asAsked(info: KeyInfo): Boolean {
        @Suppress("DEPRECATION")
        val inChip = if (Build.VERSION.SDK_INT >= 31) info.securityLevel.let {
            it == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT || it == KeyProperties.SECURITY_LEVEL_STRONGBOX
        } else info.isInsideSecureHardware
        val strongOnly = Build.VERSION.SDK_INT < 30 || info.userAuthenticationType == KeyProperties.AUTH_BIOMETRIC_STRONG
        @Suppress("DEPRECATION")
        val everyUse = info.userAuthenticationValidityDurationSeconds <= 0
        return inChip && strongOnly && everyUse && info.isUserAuthenticationRequired && info.isInvalidatedByBiometricEnrollment &&
            info.isUserAuthenticationRequirementEnforcedBySecureHardware
    }
}

/**
 * The open app: the data key, in memory only. It is gone when the app's process ends, when the app was left for
 * the set minutes (B44, 3 by default), and it is overwritten before it is dropped.
 */
object Session {
    private val handler = Handler(Looper.getMainLooper())
    private val lockLater = Runnable { lock() }
    private var leftAt: Long? = null

    /** [slept] when the app was last in front. */
    private var sleptInFront = slept()

    /** How long the phone has slept since it started: only the first of these two clocks counts sleep, and nobody can set either. */
    private fun slept() = SystemClock.elapsedRealtime() - SystemClock.uptimeMillis()

    /** The sleep since the app was last in front; it belongs to the time away. */
    private fun asleep() = (slept() - sleptInFront).coerceAtLeast(0)

    /**
     * Never held in Compose's own state: a screen being drawn sees that as it was when the drawing began, and would get a key
     * another thread has overwritten since. [turns] only has the screens drawn again.
     */
    @Volatile
    private var key: ByteArray? = null
    private var turns by mutableIntStateOf(0)

    val dataKey: ByteArray? get() = turns.let { key }

    /** Ask for the fingerprint by itself when the person arrives; after they closed the question, only on a tap. */
    var askOnArrival = true

    val isOpen: Boolean get() = dataKey != null

    @Synchronized
    fun open(key: ByteArray) {
        this.key = key
        turns++
    }

    /**
     * The only way to use the data key. It cannot be wiped in the middle of [use], from any thread, so nothing is
     * ever sealed with a key that is half or fully zeroed. Null when the app is locked.
     */
    @Synchronized
    fun <T> withKey(use: (ByteArray) -> T): T? = turns.let { key?.let(use) }

    @Synchronized
    fun lock() {
        key?.fill(0)
        key = null
        turns++
        askOnArrival = true
        // P392: a chat or mail sign-in under way is over, and the cookies of the last sign-in go.
        SignInJar.endAll()
        // Nothing the outbox opened stays in memory after the lock (core `Outbox`; Opus review of b35).
        OutboxStore.dropMemory()
        // C6: chat's client, with the store it holds open, and a chat sign-in under way close with the lock (the store and the session stay).
        ChatStore.locked()
        // b58 (core `Lanes` L5): the background answers just read go too; the server's busy hold stays.
        APP_LANES.tap()
        // b94: the private-network node stops (its state stays sealed in the safe for the next unlock).
        PrivateLink.locked()
    }

    /**
     * The app went out of sight. The timer drops the key while the app stays away and the phone is awake; a
     * sleeping phone pauses it, and [back] then decides by the clock that keeps running. The time away is measured
     * with the clock that also counts sleep (the MD, 24 December 2026).
     */
    fun left() {
        val asleep = asleep()
        leftAt = SystemClock.elapsedRealtime() - asleep
        handler.removeCallbacks(lockLater)
        handler.postDelayed(lockLater, (LockRules.awayMs(SettingsInUse.now.lockAwayMinutes) - asleep).coerceAtLeast(0))
    }

    /** The app is in front ([MainActivity.onResume]); after a start [back] has looked already. */
    fun front() {
        if (leftAt == null) back()
    }

    fun back() {
        handler.removeCallbacks(lockLater)
        leftAt = leftAt ?: (SystemClock.elapsedRealtime() - asleep())
        sleptInFront = slept()
        if (LockRules.mustLock(leftAt, SystemClock.elapsedRealtime(), LockRules.awayMs(SettingsInUse.now.lockAwayMinutes))) lock()
        leftAt = null
    }
}
