package com.example.erp.app

import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.SystemClock
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import androidx.core.content.edit
import com.example.erp.core.JobAnswer
import com.example.erp.core.Outcome
import com.example.erp.core.Pending
import com.example.erp.core.Seal
import com.example.erp.core.SendToken
import java.security.KeyStore
import java.security.SecureRandom
import java.security.UnrecoverableKeyException
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import javax.crypto.AEADBadTagException
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * BG-1 (plan sections 3 and 4; core `BackgroundSend`): the second safe. A key in the phone's secure chip that needs no
 * fingerprint ([ALIAS]; StrongBox where the phone has it) locks a random data key, and that data key seals ([Seal],
 * unchanged) only these: the list of the waiting items ([ITEMS]) and each waiting item's send copy in its own sealed
 * file ([putItem]: exactly what it sends, its photo included; never the words a screen shows for it), the server's clock
 * offset ([CLOCK]), the send-only token ([TOKEN]), the answers the job got ([ANSWERS], until the next unlock) and, P288, the
 * site circles with the shift windows and the site entries and exits waiting ([FENCE_PLAN], [FENCE_EVENTS]). A copy
 * is there only while its item waits in the outbox (MD, 11 Dec 2026: every kept record goes in the background) and goes
 * the moment it is settled. Never the sign-in's tokens, the start answer or anything read from the server.
 *
 * Only after the phone's first unlock since a restart: the app is not direct-boot aware, so none of its parts runs
 * before it, and this file lives in the app's normal storage, which the phone opens only then. Made by the open,
 * unlocked app ([ready]); never by the job. Emptied, the key with it, at every wipe ([wipe]: sign-out, another person,
 * the misses that erase the key, a new fingerprint, a new key, `no_access`); the job is cancelled with it. Nothing here
 * is in a backup (the app has none).
 */
object SendSafe {
    const val FILE = "send"
    const val ALIAS = "send-key"
    const val ITEMS = "send-items"
    const val CLOCK = "send-clock"
    const val TOKEN = "send-token"
    const val ANSWERS = "send-answers"
    /** P288 (app `fence`): the person's site circles and shift windows, and the site entries and exits waiting to be sent. */
    const val FENCE_PLAN = "fence-plan"
    const val FENCE_EVENTS = "fence-events"
    private const val WRAPPED = "wrapped"
    /** Set without the key: the server has replaced the token kept here, but the new one could not be written ([SendBox.keepNew]). */
    private const val REPLACED = "send-token-replaced"
    private val NAMES = setOf(ITEMS, CLOCK, TOKEN, ANSWERS, FENCE_PLAN, FENCE_EVENTS)

    /** The chip's part: Android's key store; a test plays it (the test phone has no key store). */
    internal interface Chip {
        /** Makes the key; false when the phone cannot make it as asked (nothing is left behind). */
        /** Makes the key and says what the chip made ([Made]); null when it could not (nothing is left behind). */
        fun make(strongBox: Boolean): Made?
        fun wrap(plain: ByteArray): ByteArray?
        /** Null: the key store does not answer now. Throws [KeyGone] only when it clearly says that the key is lost. */
        fun unwrap(locked: ByteArray): ByteArray?
        /** P323: false while the key is still in the chip, or the chip does not answer. */
        fun forget(): Boolean
    }

    /** The key is really gone, or what it locked is damaged: no later opening will work either. */
    internal class KeyGone : Exception()

    @Volatile
    internal var chip: Chip = KeyStoreChip

    private val unanswered = AtomicInteger()

    /**
     * Counts the openings of this run that the key store did not answer. The same number before and after an opening that
     * gave nothing: nothing stored, or damaged or lost for good. Another: not known now, so nothing final follows. A count
     * made by another thread meanwhile only makes the caller wait once more.
     */
    internal val silences: Int get() = unanswered.get()

    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    /**
     * K1-K3: the open app makes the key and its data key once. False when this phone cannot keep a send key (made in
     * software only, or no answer): nothing is sent in the background then; the open app sends as before.
     */
    @SuppressLint("UseKtx") // the suggested form hides whether the write succeeded
    @Synchronized
    fun ready(context: Context): Boolean {
        val prefs = prefs(context)
        if (prefs.contains(WRAPPED)) return withKey(context) { true } == true
        val strongBox = context.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)
        val made = chip.make(strongBox) ?: return false
        // K3: in the chip, as asked; anything weaker is deleted and no background sending happens.
        if (!asAsked(made.inChip, made.keySize, made.userAuth)) {
            chip.forget()
            return false
        }
        val dataKey = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val locked = chip.wrap(dataKey)
        dataKey.fill(0)
        if (locked == null) {
            chip.forget()
            return false
        }
        return prefs.edit().putString(WRAPPED, Base64.encodeToString(locked, Base64.NO_WRAP)).commit()
    }

    /** The data key for [use] only, overwritten after; null when there is none or the chip does not open it. */
    private fun <T> withKey(context: Context, use: (ByteArray) -> T): T? {
        val locked = prefs(context).getString(WRAPPED, null)?.let { decode(it) } ?: return null
        val key = try {
            chip.unwrap(locked)
        } catch (e: KeyGone) {
            return null
        }
        if (key == null) {
            unanswered.incrementAndGet()
            return null
        }
        return try {
            use(key)
        } finally {
            key.fill(0)
        }
    }

    private fun decode(text: String): ByteArray? = try {
        Base64.decode(text, Base64.NO_WRAP)
    } catch (e: IllegalArgumentException) {
        null
    }

    /** False when there is no key or the phone could not write it: the caller must not believe it is kept. */
    @SuppressLint("UseKtx") // the suggested form hides whether the write succeeded
    @Synchronized
    fun put(context: Context, name: String, value: String): Boolean {
        require(name in NAMES) { "only the send values" }
        val sealed = withKey(context) { Seal.seal(it, name, value.toByteArray()) } ?: return false
        return prefs(context).edit().putString(name, Base64.encodeToString(sealed, Base64.NO_WRAP)).commit()
    }

    /** Null when nothing is stored, there is no key, or what is stored was not sealed with it under this name. */
    @Synchronized
    fun get(context: Context, name: String): String? {
        require(name in NAMES) { "only the send values" }
        val sealed = prefs(context).getString(name, null)?.let { decode(it) } ?: return null
        return withKey(context) { Seal.open(it, name, sealed) }?.toString(Charsets.UTF_8)
    }

    /**
     * As [get], but what is stored and does not open with the key (damaged) reads as "", which no kept value is (as
     * [Safe.read], P370): null is only "nothing stored", "the key does not answer now" ([silences]) or "the key is lost".
     */
    @Synchronized
    fun read(context: Context, name: String): String? = peek(context, name)

    /** As [read], without this store's lock, for a count only: a chip that does not answer then never holds up [wipe]. */
    internal fun peek(context: Context, name: String): String? {
        require(name in NAMES) { "only the send values" }
        val sealed = prefs(context).getString(name, null) ?: return null
        return withKey(context) { key -> decode(sealed)?.let { Seal.open(key, name, it) } ?: ByteArray(0) }?.toString(Charsets.UTF_8)
    }

    /** The token kept is one the server has replaced (read and written without the key; every wipe clears it). */
    internal fun replaced(context: Context): Boolean = prefs(context).contains(REPLACED)

    @Synchronized
    internal fun markReplaced(context: Context, replaced: Boolean) = prefs(context).edit(commit = true) { if (replaced) putBoolean(REPLACED, true) else remove(REPLACED) }

    /** True when something is stored under [name] (read without the key). */
    fun has(context: Context, name: String): Boolean = prefs(context).contains(name)

    /** One value goes; needs no key. */
    @Synchronized
    fun remove(context: Context, name: String) = prefs(context).edit(commit = true) { remove(name) }

    /**
     * Every wipe (K4-K8, K10): the job stops, the key goes, the file and the copies are emptied. Needs no key, so it works
     * while locked. [outboxStays] (P319): only this safe goes and the outbox keeps its decisions, so their reminder stays.
     */
    @Synchronized
    @SuppressLint("UseKtx") // the suggested form hides whether the file was emptied
    fun wipe(context: Context, outboxStays: Boolean = false): Boolean {
        wipes++
        SendJob.cancel(context)
        // P288: the site circles go too (only a phone that watched asks the phone's geofencing).
        if (has(context, FENCE_PLAN)) com.example.erp.app.fence.FenceWatch.fences.stop(context)
        if (!outboxStays) DecisionReminder.cancel(context) // b137: the waiting-to-send entry, its jobs and its count
        WaitCheck.cancel(context)
        val gone = chip.forget() // P323: false when the key, the file or the copies could not go
        val emptied = prefs(context).edit().clear().commit()
        return dir(context).deleteRecursively() && emptied && gone
    }

    /** Counts the wipes of this run, under this store's lock: what a call is matched by ([SendBox.ifStill]). */
    @Volatile
    internal var wipes = 0
        private set

    private const val DIR = "send-items"

    private fun dir(context: Context) = java.io.File(context.applicationContext.noBackupFilesDir, DIR)

    /** A copy's file is named by the SHA-256 of its request ID: the ID itself is not in the folder's listing. */
    private fun fileName(id: String): String = java.security.MessageDigest.getInstance("SHA-256").digest(id.toByteArray()).joinToString("") { "%02x".format(it) }

    private fun itemFile(context: Context, id: String) = java.io.File(dir(context), fileName(id))

    /**
     * One waiting item's send copy, sealed under "send-items/<name>" (a file moved to another name does not open), written
     * whole to a new file and swapped in, so a stop half-way leaves no half copy. False: not written.
     */
    @Synchronized
    fun putItem(context: Context, id: String, text: String): Boolean {
        val name = fileName(id)
        val sealed = withKey(context) { Seal.seal(it, "$DIR/$name", text.toByteArray()) } ?: return false
        val folder = dir(context).apply { mkdirs() }
        val next = java.io.File(folder, "$name.new")
        return try {
            java.io.FileOutputStream(next).use { out ->
                out.write(sealed)
                out.fd.sync()
            }
            java.nio.file.Files.move(next.toPath(), java.io.File(folder, name).toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING, java.nio.file.StandardCopyOption.ATOMIC_MOVE)
            true
        } catch (e: java.io.IOException) {
            Log.e(TAG, "a send copy could not be written", e)
            next.delete()
            false
        }
    }

    /** The copy of [id]; null when there is none, no key, or it does not open (then it is never sent). */
    @Synchronized
    fun getItem(context: Context, id: String): String? {
        val file = itemFile(context, id)
        if (!file.exists()) return null
        val bytes = try { file.readBytes() } catch (e: java.io.IOException) { Log.e(TAG, "a send copy could not be read now", e); return null }
        return withKey(context) { Seal.open(it, "$DIR/${file.name}", bytes) }?.toString(Charsets.UTF_8)
    }

    /** The copy of [id] goes; needs no key. True when no file of it is left. */
    @Synchronized
    fun removeItem(context: Context, id: String): Boolean = itemFile(context, id).let { it.delete() || !it.exists() }

    /** Files no listed item names (a stop between a file and the list) go, and the halves of a write cut short. */
    @Synchronized
    fun keepOnlyItems(context: Context, ids: Collection<String>) {
        val names = ids.map(::fileName).toSet()
        dir(context).listFiles()?.filter { it.name !in names }?.forEach { it.delete() }
    }

    /** K3: the key as the chip says it made it: [inChip] (the trusted environment or StrongBox), AES-256, no fingerprint. */
    internal fun asAsked(inChip: Boolean, keySize: Int, userAuth: Boolean): Boolean = inChip && keySize == 256 && !userAuth

    /**
     * One opening by [look] (null: no key found). Lost only as the lock's key is (P399): the store clearly says so ([lost])
     * at two looks with [pause] between them, then [KeyGone]. Every other error is a passing fault: null.
     */
    internal fun opened(pause: () -> Unit = { SystemClock.sleep(LOOK_AGAIN_MS) }, look: () -> ByteArray?): ByteArray? {
        fun once(): Result<ByteArray> = try {
            look()?.let { Result.success(it) } ?: Result.failure(KeyGone())
        } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
            Result.failure(e)
        }
        var got = once()
        if (lost(got.exceptionOrNull())) {
            pause()
            got = once()
        }
        val error = got.exceptionOrNull() ?: return got.getOrNull()
        Log.e(TAG, "the send key did not open", error)
        if (lost(error)) throw KeyGone()
        return null
    }

    /**
     * Not found, destroyed (fetched: an error without a cause; used: its own error), damaged for good (Android 13's one exact
     * code), or the locked data key is not what this key locked. An error with any other cause is the store's own fault.
     */
    private fun lost(e: Throwable?): Boolean = when (e) {
        is KeyGone, is KeyPermanentlyInvalidatedException, is AEADBadTagException -> true
        is UnrecoverableKeyException -> e.cause.let { cause ->
            cause == null || (Build.VERSION.SDK_INT >= 33 && (cause as? android.security.KeyStoreException)?.numericErrorCode == android.security.KeyStoreException.ERROR_KEY_CORRUPTED)
        }
        else -> false
    }

    private const val LOOK_AGAIN_MS = 300L

    /** What the chip says it made (its `KeyInfo`): inside the trusted environment or StrongBox, the size, a fingerprint asked. */
    internal data class Made(val inChip: Boolean, val keySize: Int, val userAuth: Boolean)

    /** The key in Android's key store: AES-256-GCM, no fingerprint, StrongBox where the phone has it, read back after making. */
    private object KeyStoreChip : Chip {
        private const val STORE = "AndroidKeyStore"
        private const val AES_GCM = "AES/GCM/NoPadding"
        private const val IV_BYTES = 12

        private fun store() = KeyStore.getInstance(STORE).apply { load(null) }

        private fun key(): SecretKey? = store().getKey(ALIAS, null) as? SecretKey

        override fun make(strongBox: Boolean): Made? = try {
            ChipKey.preferStrongBox(strongBox) { inStrongBox ->
                val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    // No fingerprint: the job uses it while the phone is locked (BG-1c). Usable while the screen is
                    // locked too (true would refuse exactly that); the first unlock since a restart still comes first.
                    .setUserAuthenticationRequired(false)
                    .setUnlockedDeviceRequired(false)
                if (inStrongBox) spec.setIsStrongBoxBacked(true)
                KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE).apply { init(spec.build()) }.generateKey()
            }
            val key = key() ?: throw java.security.GeneralSecurityException("no key after making it")
            val info = SecretKeyFactory.getInstance(key.algorithm, STORE).getKeySpec(key, KeyInfo::class.java) as KeyInfo
            @Suppress("DEPRECATION")
            val inChip = if (Build.VERSION.SDK_INT >= 31) info.securityLevel.let {
                it == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT || it == KeyProperties.SECURITY_LEVEL_STRONGBOX
            } else info.isInsideSecureHardware
            Made(inChip, info.keySize, info.isUserAuthenticationRequired)
        } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
            Log.e(TAG, "the send key could not be made", e)
            forget()
            null
        }


        override fun wrap(plain: ByteArray): ByteArray? = try {
            val cipher = Cipher.getInstance(AES_GCM).apply { init(Cipher.ENCRYPT_MODE, key() ?: return null) }
            cipher.iv + cipher.doFinal(plain)
        } catch (e: Exception) {
            Log.e(TAG, "the send key did not lock", e)
            null
        }

        override fun unwrap(locked: ByteArray): ByteArray? {
            if (locked.size <= IV_BYTES) throw KeyGone()
            return opened {
                key()?.let { key ->
                    Cipher.getInstance(AES_GCM).apply { init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, locked, 0, IV_BYTES)) }
                        .doFinal(locked, IV_BYTES, locked.size - IV_BYTES)
                }
            }
        }

        // If the chip does not answer, its key stays behind unusable (the locked data key is erased with the file) and the wipe runs again.
        override fun forget(): Boolean = ChipKey.gone(ALIAS)
    }

    private const val TAG = "SendSafe"
}

/**
 * What the second safe holds: the list of the waiting items' copies (their IDs, which were tried, which the job leaves
 * to the open app), each copy in its own file, the clock offset, the token and the job's answers. Changed under one lock.
 * One run of sending at a time ([sending]), shared by the job and the open app.
 */
object SendBox {
    /** One run of sending at a time, in this process (the job runs in it). */
    val sending = AtomicBoolean(false)

    data class Items(val items: List<Pending>)

    /**
     * [off]: IDs the job dropped for good (R1): never copied again until their item is settled. [tried]: IDs sent at least
     * once (I4); kept with no copy too (a drop, the token's end) until the item is settled, so the open app asks
     * `request_status` first. Both content-free.
     */
    private data class Index(val ids: List<String> = emptyList(), val tried: Set<String> = emptySet(), val off: Set<String> = emptySet())

    @Synchronized
    private fun index(context: Context): Index? {
        if (!SendSafe.has(context, SendSafe.ITEMS)) return Index()
        return SendSafe.get(context, SendSafe.ITEMS)?.let(::parseIndex)
    }

    private fun write(context: Context, index: Index): Boolean = SendSafe.put(context, SendSafe.ITEMS, indexText(index))

    /**
     * The copies, whole (their files opened); empty when nothing is kept; null when the list cannot be opened now. A copy
     * whose file is gone or does not open is left out: it is never sent (the open app sends its item).
     */
    @Synchronized
    fun items(context: Context): Items? {
        val index = index(context) ?: return null
        val items = index.ids.mapNotNull { id -> SendSafe.getItem(context, id)?.let(::parseItem)?.takeIf { it.id == id }?.let { if (id in index.tried) it.copy(tried = true) else it } }
        return Items(items)
    }

    /** The IDs sent at least once, with or without a copy now (I4). Null when the list cannot be opened now. */
    @Synchronized
    fun tried(context: Context): Set<String>? = index(context)?.tried

    /** Only the IDs, with whether each was tried; no copy is opened. Null when the list cannot be opened now. */
    @Synchronized
    fun ids(context: Context): List<Pair<String, Boolean>>? = index(context)?.let { i -> i.ids.map { it to (it in i.tried) } }

    /**
     * Keeps the send copy of [item] (exactly what it sends, never its words), once, only while a token is held for its
     * person (checked under this lock, so [forgetToken] never leaves one behind) and not one the job dropped for good (R1).
     * False: not kept.
     */
    @Synchronized
    fun keep(context: Context, item: Pending): Boolean {
        if (token(context)?.user != item.user) return false
        val index = index(context) ?: return false
        if (item.id in index.off) return false
        if (item.id in index.ids) return true
        if (!SendSafe.putItem(context, item.id, itemText(item.copy(what = "")))) return false
        if (write(context, index.copy(ids = index.ids + item.id, tried = if (item.tried) index.tried + item.id else index.tried))) return true
        SendSafe.removeItem(context, item.id)
        return false
    }

    /** Noted before it leaves (Outbox I4). False: not noted, or no longer kept. */
    @Synchronized
    fun markTried(context: Context, id: String): Boolean {
        val index = index(context) ?: return false
        if (id !in index.ids) return false
        return id in index.tried || write(context, index.copy(tried = index.tried + id))
    }

    /**
     * The item goes (settled by the open app or the job, discarded, too old). Its file goes first: a list that could not
     * be written still names it, but without its file it is never sent, and the next opening takes it off the list.
     */
    @Synchronized
    fun remove(context: Context, id: String): Boolean {
        val gone = SendSafe.removeItem(context, id)
        val index = index(context) ?: return gone
        if (id !in index.ids && id !in index.off) return gone
        return write(context, Index(index.ids - id, index.tried - id, index.off - id)) && gone
    }

    /**
     * A phone the server revoked (`phone_revoked`, `face_part_not_granted`): no team mark of it goes in the background,
     * and none is copied again (R1).
     */
    @Synchronized
    fun removeMethod(context: Context, method: String) {
        for (item in items(context)?.items.orEmpty()) if (item.method == method) drop(context, item.id, forGood = true)
    }

    /**
     * Files no listed copy names go (a stop between a file and the list); a dropped ID whose item is no longer [kept]
     * goes from [Index.off]. Only while the list can be opened.
     */
    @Synchronized
    fun tidy(context: Context, kept: Set<String>) {
        val index = index(context) ?: return
        SendSafe.keepOnlyItems(context, index.ids)
        if (!kept.containsAll(index.off) || !kept.containsAll(index.tried)) write(context, index.copy(off = index.off intersect kept, tried = index.tried intersect kept))
    }

    /** U1: the job's answer: kept for the next unlock, then the item goes (only while it is still kept). */
    @Synchronized
    fun answer(context: Context, answer: JobAnswer): Boolean {
        val index = index(context) ?: return false
        if (answer.id !in index.ids) return true
        val answers = answers(context) ?: return false
        if (!SendSafe.put(context, SendSafe.ANSWERS, answersText(answers.filterNot { it.id == answer.id } + answer))) return false
        // Only its copy goes: its tried mark stays until the open app settles it (an answer lost to an unreadable file
        // still asks `request_status` first).
        return drop(context, answer.id, forGood = false)
    }

    /** The job dropped a copy itself; [forGood] (R1): never copied again until its item is settled. */
    @Synchronized
    fun drop(context: Context, id: String, forGood: Boolean): Boolean {
        val gone = SendSafe.removeItem(context, id)
        val index = index(context) ?: return false
        // Its tried mark stays (I4): the open app asks `request_status` before sending it again.
        return write(context, index.copy(ids = index.ids - id, off = if (forGood) index.off + id else index.off)) && gone
    }

    /** The job's answers not yet told; null when they cannot be opened. */
    @Synchronized
    fun answers(context: Context): List<JobAnswer>? {
        if (!SendSafe.has(context, SendSafe.ANSWERS)) return emptyList()
        return SendSafe.get(context, SendSafe.ANSWERS)?.let(::parseAnswers)
    }

    /** U1: the open app has made them into told lines. */
    fun forgetAnswers(context: Context) = SendSafe.remove(context, SendSafe.ANSWERS)

    /** The server's clock minus the phone's at the last start answer (Outbox I8 needs it before sending). */
    fun keepOffset(context: Context, seconds: Long): Boolean = SendSafe.put(context, SendSafe.CLOCK, JSONObject().put("offset_s", seconds).toString())

    fun offset(context: Context): Long? = SendSafe.get(context, SendSafe.CLOCK)?.let { text ->
        try {
            JSONObject(text).getLong("offset_s")
        } catch (e: JSONException) {
            null
        }
    }

    fun token(context: Context): SendToken? = look(context).token

    /** The [token] kept; [silent]: one is kept, but the key store does not answer now, so it is not known which. */
    /** [sends]: the token when it may still be used; one the server has replaced only says whose copies and entries wait. */
    internal class Look(val token: SendToken?, val silent: Boolean, replaced: Boolean) {
        val sends: SendToken? = token.takeIf { !replaced }
    }

    /** One look at the token, by one opening of the safe: "does not answer now" is never "none" (as a passing fault of the lock's key). */
    internal fun look(context: Context): Look = synchronized(SendSafe) {
        val silences = SendSafe.silences
        val text = SendSafe.read(context, SendSafe.TOKEN)
        val token = try {
            text?.let(::JSONObject)?.let { SendToken(it.getString("token"), it.getString("user"), it.getLong("issued_at")) }
        } catch (e: JSONException) {
            null
        }
        Look(token, silent = text == null && SendSafe.silences != silences, replaced = SendSafe.replaced(context))
    }

    /** Whether [token] is the one kept and still to be used; null while the key store does not answer: nothing may be sent, kept or deleted then. */
    internal fun holds(context: Context, token: SendToken): Boolean? = look(context).let { if (it.silent) null else it.sends?.token == token.token }

    fun keepToken(context: Context, token: SendToken): Boolean =
        SendSafe.put(context, SendSafe.TOKEN, JSONObject().put("token", token.token).put("user", token.user).put("issued_at", token.issuedAtMs).toString())
            .also { if (it && SendSafe.replaced(context)) SendSafe.markReplaced(context, false) }

    /**
     * The server's new [token], which ends the one kept. Not written (the key store does not answer): the one kept is
     * never sent again, so its refusal takes nothing away; what waits stays, and the next start asks again. On a full
     * phone the mark may not be written either: it then holds only until this process ends, and after that the old token
     * is used, refused, and the copies and site entries that wait go ([forgetToken]).
     */
    internal fun keepNew(context: Context, token: SendToken) {
        if (!keepToken(context, token)) SendSafe.markReplaced(context, true)
    }

    /**
     * [act] on an answer, only while [still] holds: whose phone it is, or which token is kept, as when the call began. Both
     * under this store's lock and the safe's, which every wipe and every new token take: the look and the act are one step.
     * [still] and [act] take no lock but these two. False: not done; null: not done, it cannot be read now ([holds]).
     */
    @Synchronized
    internal fun ifStill(still: () -> Boolean?, act: () -> Unit): Boolean? = synchronized(SendSafe) { still().also { if (it == true) act() } }

    /**
     * J9, B1 (Opus review of 3a36a0bd): the token goes (refused, ended), and every copy with it: copies exist only while a
     * token is held. The sealed outbox keeps every item for the open app; the job's answers stay to be told.
     */
    @Synchronized
    fun forgetToken(context: Context) {
        SendJob.cancel(context)
        WaitCheck.cancel(context)
        // The copies first, then the token (a stop between leaves no copy without its token); the dropped (R1) and tried
        // (I4) IDs stay until their items are settled.
        // An unreadable list stays as it is ("cannot know" is never "not tried": the open app's run ends on it).
        val index = index(context)
        if (index != null) {
            val left = Index(tried = index.tried, off = index.off)
            if (left == Index()) SendSafe.remove(context, SendSafe.ITEMS) else write(context, left)
        }
        SendSafe.keepOnlyItems(context, emptyList())
        // P288: site entries and exits are kept only while a token is held; without the plan the circles go at the next crossing.
        SendSafe.remove(context, SendSafe.FENCE_EVENTS)
        SendSafe.remove(context, SendSafe.FENCE_PLAN)
        SendSafe.remove(context, SendSafe.TOKEN)
        SendSafe.markReplaced(context, false)
    }

    private fun indexText(index: Index): String = JSONObject()
        .put("ids", JSONArray(index.ids))
        .put("tried", JSONArray(index.tried.sorted()))
        .put("off", JSONArray(index.off.sorted()))
        .toString()

    private fun parseIndex(text: String): Index? = try {
        val json = JSONObject(text)
        fun list(name: String) = json.getJSONArray(name).let { a -> (0 until a.length()).map { a.getString(it) } }
        Index(list("ids"), list("tried").toSet(), if (json.has("off")) list("off").toSet() else emptySet())
    } catch (e: JSONException) {
        null
    }

    private fun itemText(item: Pending): String = JSONObject().put("id", item.id).put("method", item.method).put("doc", item.doc).put("key", item.key)
        .put("user", item.user).put("made_at", item.madeAt).put("limit_ms", item.limitMs ?: JSONObject.NULL).put("tried", item.tried)
        .put("header", item.header ?: JSONObject.NULL).put("own", item.own).put("offset_s", item.offsetS ?: JSONObject.NULL).put("online", item.online)
        .put("mark", item.mark?.let { JSONObject().put("wall_ms", it.wallMs).put("since_boot_ms", it.sinceBootMs).put("boot", it.boot) } ?: JSONObject.NULL)
        .put("args", JSONObject().apply { for ((name, value) in item.args) put(name, value ?: JSONObject.NULL) })
        .toString()

    /** Null when what is stored cannot be read as a send copy: it is not sent. */
    private fun parseItem(text: String): Pending? = try {
        val o = JSONObject(text)
        val args = o.getJSONObject("args").let { a -> a.keys().asSequence().associateWith { k -> if (a.isNull(k)) null else a.getString(k) } }
        Pending(
            o.getString("id"), o.getString("method"), args, "", o.getString("doc"), o.getString("key"), o.getString("user"), o.getLong("made_at"),
            if (o.isNull("limit_ms")) null else o.getLong("limit_ms"), o.getBoolean("tried"), if (o.isNull("header")) null else o.getString("header"),
            o.getBoolean("own"), if (o.isNull("offset_s")) null else o.getLong("offset_s"), o.getBoolean("online"),
            if (o.isNull("mark")) null else o.getJSONObject("mark").let { m -> com.example.erp.core.ClockMark(m.getLong("wall_ms"), m.getLong("since_boot_ms"), m.getInt("boot")) },
        )
    } catch (e: JSONException) {
        null
    }

    private fun answersText(answers: List<JobAnswer>): String = JSONArray().apply {
        for (a in answers) put(
            JSONObject().put("id", a.id).put("kind", a.kind.name).put("outcome", a.outcome?.name ?: JSONObject.NULL)
                .put("code", a.code ?: JSONObject.NULL),
        )
    }.toString()

    private fun parseAnswers(text: String): List<JobAnswer>? = try {
        val list = JSONArray(text)
        (0 until list.length()).map { i ->
            val o = list.getJSONObject(i)
            JobAnswer(
                o.getString("id"),
                JobAnswer.Kind.valueOf(o.getString("kind")),
                if (o.isNull("outcome")) null else Outcome.valueOf(o.getString("outcome")),
                if (o.isNull("code")) null else o.getString("code"),
            )
        }
    } catch (e: JSONException) {
        null
    } catch (e: IllegalArgumentException) { // a kind or outcome this app does not know
        null
    }
}
