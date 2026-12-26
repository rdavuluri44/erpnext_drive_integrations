package com.example.erp.app

import android.annotation.SuppressLint
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.os.Build
import android.os.SystemClock
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.edit
import com.example.erp.core.ApkFacts
import com.example.erp.core.SelfUpdate
import com.example.erp.core.UpdateOffer
import com.example.erp.core.UpdateStep
import com.example.erp.face.FilesEnv
import com.example.erp.face.PhoneEnv
import com.example.erp.face.sha256Hex
import java.io.File
import java.io.IOException
import java.security.DigestInputStream
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * Where the self-update stands (core [UpdateStep]). [done] and [total] in bytes (NO_ROOM: [total] is the free space needed;
 * ASK_DATA, LOST: what is here of what there is; [total] 0: not known); [waiting] pieces of work not sent yet; [confirm] is Android's own window (ASKED).
 */
data class UpdateNow(val step: UpdateStep, val done: Long = 0, val total: Long = 0, val waiting: Int = 0, val confirm: Intent? = null)

/** The person's work on this phone that is not sent yet: how much, start sending it, whether it is being sent now, and whether it can be sent at all ([open]: not while the app is locked). */
class UnsentWork(val count: () -> Int, val send: () -> Unit, val sending: () -> Boolean, val open: () -> Boolean = { true })

/** What the self-update needs from Android besides the space and the connection. The tests give their own. */
internal interface UpdatePhone : FilesEnv {
    /** "Install unknown apps" is on for this app (U6). */
    fun mayInstall(app: Context): Boolean

    /** The file read as an app; null when Android cannot read it (U16). */
    fun read(app: Context, file: File): ApkFacts?

    fun installed(app: Context): ApkFacts

    /** Gives [file] to a new session of Android's installer, nothing installed yet: the session, and the SHA-256 of the bytes given. */
    fun stage(app: Context, file: File): Pair<Int, String>

    /** Asks Android to install the session; its answer comes to [UpdateReceiver]. */
    fun commit(app: Context, session: Int)

    /** Every session of this app that is still open goes, with Android's copy of its file. */
    fun abandon(app: Context)
}

/**
 * P384: the app updates itself (core [SelfUpdate], its path table): download, checks, handing to Android's installer.
 * [UpdateDesk] starts it, on the person's tap. The file lives in the app's own no-backup
 * folder, named by the SHA-256 it must have, so a part of one release is never continued into another. It is the public
 * release and says nothing about the person. Nothing outside that folder is ever touched.
 * ponytail: the download runs only while Android lets the app run (no foreground service, which needs one more permission);
 * a phone that stops it goes on from the same place at the next [start] ([wanted]).
 */
internal object AppUpdate {
    val now = MutableStateFlow(UpdateNow(UpdateStep.OFFER))

    private const val DIR = "update"
    private const val TAG = "AppUpdate"
    private const val WANTED = "update-wanted"
    private const val SIZE = "update-size"
    const val DONE = "update-done"
    private const val REFUSED = "update-refused"

    /** No session is waited for: every answer is an earlier one's (U26). */
    private const val NO_SESSION = -1

    private val worker = Executors.newSingleThreadExecutor()
    private val running = AtomicBoolean(false)

    @Volatile internal var stopped = false

    /** The session whose answer counts. Null in a fresh process: the answer started it, so it is the last one's. */
    @Volatile internal var session: Int? = null

    /** U34: when Android got the file, on the phone's steady clock. */
    @Volatile internal var handedAt = 0L

    /** U36: a wipe came during the run: what the run still writes goes when it ends. */
    @Volatile private var wiped = false

    /** The release (its SHA-256) whose download may use mobile data: a yes is for that one, and for the person who gave it. */
    @Volatile var mobileFor: String? = null

    /** How often the update failed at the end since the last one that went in: the second time the page's address is offered too. */
    var failures by mutableIntStateOf(0)
        private set

    val busy: Boolean get() = running.get()

    private fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)

    fun file(context: Context, offer: UpdateOffer) = File(dir(context), "${offer.sha256}.apk")

    /** The person asked for this release and did not stop it: the app may go on by itself (U11). Kept with the phone's display settings: nothing about a person. */
    fun wanted(context: Context, offer: UpdateOffer) = displaySettings(context).getString(WANTED, null) == offer.sha256

    private fun want(context: Context, offer: UpdateOffer?) {
        if (offer != null && wanted(context, offer)) return
        displaySettings(context).edit { remove(SIZE); if (offer == null) remove(WANTED) else putString(WANTED, offer.sha256) }
    }

    /** U11: after the app was closed in the middle, without signal: what is here of what there is. */
    fun unfinished(context: Context, offer: UpdateOffer) {
        if (!busy && now.value.step == UpdateStep.OFFER && wanted(context, offer)) now.value = UpdateNow(UpdateStep.LOST, file(context, offer).length(), size(context))
    }

    /**
     * U41: why this phone refused exactly this release for good, or null. Kept as its SHA-256, the reason and the phone's
     * Android version: a newer Android may take what this one could not. Nothing about a person; gone with a wipe.
     */
    fun refused(context: Context, offer: UpdateOffer): UpdateStep? {
        val (sha256, step, android) = displaySettings(context).getString(REFUSED, null)?.split(' ')?.takeIf { it.size == 3 } ?: return null
        return SelfUpdate.forGood(offer.required).firstOrNull { it.name == step && sha256 == offer.sha256 && android == "${Build.VERSION.SDK_INT}" }
    }

    private fun refuse(context: Context, sha256: String, step: UpdateStep) {
        if (step in SelfUpdate.FOR_GOOD) displaySettings(context).edit { putString(REFUSED, "$sha256 ${step.name} ${Build.VERSION.SDK_INT}") }
    }

    private fun size(context: Context) = displaySettings(context).getLong(SIZE, 0)

    /**
     * Off the main thread, one at a time. [mobileData]: the person agreed to use it (U7). [anyway]: the person chose to
     * update although work is not sent yet (U20).
     */
    @Synchronized // with [wipe]: a wipe is never taken back by a run that is just starting
    fun start(context: Context, http: HttpTransport, offer: UpdateOffer, work: UnsentWork, mobileData: Boolean = false, anyway: Boolean = false) {
        if (!running.compareAndSet(false, true)) return
        stopped = false
        wiped = false
        val app = context.applicationContext
        want(app, offer)
        worker.execute {
            try {
                run(app, http, offer, work, mobileData, anyway)?.let { ended(app, it) }
            } finally {
                synchronized(this) {
                    if (wiped) {
                        forget(app)
                        displaySettings(app).edit { remove(REFUSED) }
                        session = NO_SESSION
                    }
                    running.set(false)
                }
            }
        }
    }

    /** U28: the person stops it, or puts it off; what arrived stays, and nothing goes on by itself. */
    fun stop(context: Context) {
        stopped = true
        want(context, null)
        if (!busy) now.value = UpdateNow(UpdateStep.OFFER)
    }

    /** The phone would not open Android's own question. */
    fun notOpened(context: Context) {
        failures++
        ended(context, UpdateNow(UpdateStep.FAILED))
    }

    /** What waits for the person's own tap does not go on by itself. */
    private fun ended(app: Context, end: UpdateNow) {
        if (end.step !in SelfUpdate.BY_ITSELF && end.step != UpdateStep.UNSENT && end.step != UpdateStep.ASKED) want(app, null)
        now.value = end
    }

    /** U27: installed. Said once, when the update was this one's; then the folder goes, and nothing else. */
    fun installed(context: Context) {
        displaySettings(context).edit { remove(REFUSED); if (dir(context).exists()) putBoolean(DONE, true) }
        forget(context)
    }

    /**
     * U36: with every wipe of the account (sign-out, another person): the app keeps nothing of a begun update. False:
     * something stayed. A run still on its way does not count: what it writes meanwhile goes when it ends ([wiped]). A copy
     * Android's installer already has stays with Android, until it installs or drops it or the next run abandons it
     * ([UpdatePhone.abandon]): the public release, nothing about a person.
     */
    @SuppressLint("UseKtx") // the suggested form hides whether it was written
    @Synchronized
    fun wipe(context: Context): Boolean {
        wiped = true
        stopped = true
        session = NO_SESSION
        forget(context)
        return displaySettings(context).edit().remove(WANTED).remove(SIZE).remove(DONE).remove(REFUSED).remove(UpdateDesk.LATER).commit() && (busy || !dir(context).exists())
    }

    /** U37: a start answer offers nothing: a part left over goes, unless a run or Android's question is still on. */
    fun tidy(context: Context) {
        if (!busy && now.value.step != UpdateStep.HANDED && now.value.step != UpdateStep.ASKED && dir(context).exists()) forget(context)
    }

    fun forget(context: Context) {
        dir(context).deleteRecursively()
        want(context, null)
        mobileFor = null
        failures = 0
        now.value = UpdateNow(UpdateStep.OFFER)
    }

    /** The steps on the calling thread, never throwing. Null: Android has the file and answers to [UpdateReceiver]. */
    internal fun run(
        app: Context, http: HttpTransport, offer: UpdateOffer, work: UnsentWork, mobileData: Boolean = false, anyway: Boolean = false,
        phone: UpdatePhone = RealPhone, pause: (Long) -> Unit = Thread::sleep,
    ): UpdateNow? {
        session = NO_SESSION
        val end = try {
            steps(app, http, offer, work, mobileData, anyway, phone, pause)
        } catch (e: IOException) {
            failed(app, phone, e)
        } catch (e: RuntimeException) {
            failed(app, phone, e) // Android's installer refusing the session, on some phones with an unchecked error
        }
        end?.let { refuse(app, offer.sha256, it.step) }
        if (end?.step?.keeps == false) dir(app).deleteRecursively()
        return end
    }

    private fun failed(app: Context, phone: UpdatePhone, e: Exception): UpdateNow {
        Log.e(TAG, "the update stopped", e)
        runCatching { phone.abandon(app) }
        failures++
        return UpdateNow(UpdateStep.FAILED)
    }

    private fun steps(app: Context, http: HttpTransport, offer: UpdateOffer, work: UnsentWork, mobileData: Boolean, anyway: Boolean, phone: UpdatePhone, pause: (Long) -> Unit): UpdateNow? {
        refused(app, offer)?.let { return UpdateNow(it) } // U41
        // U6: asked before the download, so nobody waits for a file their phone will not install.
        if (!phone.mayInstall(app)) return UpdateNow(UpdateStep.ALLOW)
        now.value = UpdateNow(UpdateStep.CHECKING)
        phone.abandon(app) // U11: what an earlier try left with Android, which also takes the space of a whole file
        val file = file(app, offer)
        if (stopped) return UpdateNow(UpdateStep.OFFER)
        if (!dir(app).isDirectory && !dir(app).mkdirs()) throw IOException("no update folder")
        dir(app).listFiles()?.filter { it != file }?.forEach { it.delete() } // an older release's part
        fun sum() = file.inputStream().use(::sha256Hex)
        if (file.length() == 0L || sum() != offer.sha256) {
            fetch(app, http, file, work, mobileData, phone, pause)?.let { return it }
            now.value = UpdateNow(UpdateStep.CHECKING)
        }
        SelfUpdate.problem(sum(), offer, phone.installed(app)) { phone.read(app, file) }?.let { return UpdateNow(it) }
        // U41: it passed every check after all: an earlier refusal of this release holds no longer.
        if (displaySettings(app).getString(REFUSED, null)?.startsWith(offer.sha256) == true) displaySettings(app).edit { remove(REFUSED) }
        if (!anyway) unsent(work, pause)?.let { return it }
        if (stopped) return UpdateNow(UpdateStep.OFFER)
        if (!phone.mayInstall(app)) return UpdateNow(UpdateStep.ALLOW)
        SelfUpdate.spaceNeeded(0, file.length()).let { if (phone.free(dir(app)) < it) return UpdateNow(UpdateStep.NO_ROOM, total = it) }
        now.value = UpdateNow(UpdateStep.HANDED)
        val (id, given) = phone.stage(app, file)
        // U21: what counts is what Android holds, not what the file held when it was read above.
        if (given != offer.sha256) {
            phone.abandon(app)
            return UpdateNow(UpdateStep.NOT_THE_RELEASE)
        }
        // U36: a wipe while the file was given: Android is not asked.
        if (stopped) {
            phone.abandon(app)
            return UpdateNow(UpdateStep.OFFER)
        }
        session = id
        handedAt = SystemClock.elapsedRealtime()
        phone.commit(app, id)
        return null
    }

    /** U7 to U14, U28: null when the file is whole. */
    private fun fetch(app: Context, http: HttpTransport, file: File, work: UnsentWork, mobileData: Boolean, phone: UpdatePhone, pause: (Long) -> Unit): UpdateNow? {
        var tries = 0
        var again = false
        var size = size(app)
        while (!stopped) {
            val from = file.length()
            var end: UpdateNow? = null
            // U35: what this request is ended for although nothing is wrong: another file waits, or only the size was asked.
            var gave = false
            // The size is not known and another file has the place: asked before the file itself, so the wait can say it.
            val sizeOnly = size == 0L && APP_LANES.bigTaken
            val more = { done: Long, total: Long ->
                val need = SelfUpdate.spaceNeeded(total - done, total)
                if (size != total) displaySettings(app).edit { putLong(SIZE, total) }
                size = total
                end = when {
                    stopped -> UpdateNow(UpdateStep.OFFER)
                    total > SelfUpdate.MAX_BYTES -> UpdateNow(UpdateStep.TOO_BIG)
                    done < total && phone.metered(app) && !mobileData -> UpdateNow(UpdateStep.ASK_DATA, done, total)
                    done < total && phone.free(dir(app)) < need -> UpdateNow(UpdateStep.NO_ROOM, total = need)
                    else -> null
                }
                if (end == null) now.value = UpdateNow(UpdateStep.DOWNLOADING, done, total)
                gave = end == null && (sizeOnly || (done > from && done < total && APP_LANES.bigWanted))
                end == null && !gave
            }
            if (size > 0) now.value = UpdateNow(UpdateStep.DOWNLOADING, from, size)
            val got = (if (sizeOnly) http.release(file, more) else APP_LANES.bigWhile({ !stopped }, work.sending) { http.release(file, more) }) ?: break
            end?.let { return it }
            if (gave) continue
            when (got) {
                Fetched.Whole -> return null
                Fetched.Damaged -> return UpdateNow(UpdateStep.DAMAGED)
                // The part is as long as the server's file or longer, and not it: once from the start.
                Fetched.RangeRefused -> {
                    if (again) return UpdateNow(UpdateStep.DAMAGED)
                    again = true
                    file.delete()
                }
                is Fetched.Refused -> return UpdateNow(SelfUpdate.refused(got.status))
                is Fetched.Unsafe -> return UpdateNow(if (got.clock) UpdateStep.CLOCK else UpdateStep.UNSAFE)
                is Fetched.Lost -> {
                    if (file.length() - from >= SelfUpdate.PROGRESS) tries = 0
                    if (tries == SelfUpdate.RETRY_MS.size) return UpdateNow(UpdateStep.LOST, file.length(), size)
                    now.value = UpdateNow(UpdateStep.WAITING, file.length(), size)
                    wait(SelfUpdate.RETRY_MS[tries++], pause) { !stopped }
                }
            }
        }
        return UpdateNow(UpdateStep.OFFER)
    }

    /** U20: null when nothing waits any more. */
    private fun unsent(work: UnsentWork, pause: (Long) -> Unit): UpdateNow? {
        val count = work.count() // once: the last of it may be sent while the app looks, and none is never said to wait
        if (count == 0) return null
        if (!work.open()) return UpdateNow(UpdateStep.UNSENT, waiting = count)
        now.value = UpdateNow(UpdateStep.SENDING, waiting = count)
        work.send()
        wait(SelfUpdate.SEND_WAIT_MS, pause) { !stopped && work.open() && work.count() > 0 }
        return work.count().takeIf { it > 0 && !stopped }?.let { UpdateNow(UpdateStep.UNSENT, waiting = it) }
    }

    private inline fun wait(ms: Long, pause: (Long) -> Unit, on: () -> Boolean) {
        var left = ms
        while (left > 0 && on()) {
            pause(SelfUpdate.SEND_LOOK_MS)
            left -= SelfUpdate.SEND_LOOK_MS
        }
    }

    /** U22 to U27: Android's answer about session [id]. */
    internal fun answered(context: Context, id: Int, status: Int, confirm: Intent?) {
        if (session != null && session != id) return
        val step = when (status) {
            PackageInstaller.STATUS_SUCCESS -> return installed(context)
            PackageInstaller.STATUS_PENDING_USER_ACTION -> if (confirm != null) UpdateStep.ASKED else UpdateStep.FAILED
            PackageInstaller.STATUS_FAILURE_ABORTED -> UpdateStep.CANCELLED
            PackageInstaller.STATUS_FAILURE_BLOCKED -> UpdateStep.BLOCKED
            PackageInstaller.STATUS_FAILURE_STORAGE -> UpdateStep.NO_ROOM
            PackageInstaller.STATUS_FAILURE_CONFLICT, PackageInstaller.STATUS_FAILURE_INCOMPATIBLE, PackageInstaller.STATUS_FAILURE_INVALID -> UpdateStep.NOT_FOR_PHONE
            else -> UpdateStep.FAILED
        }
        if (step == UpdateStep.FAILED) failures++
        val need = if (step == UpdateStep.NO_ROOM) SelfUpdate.spaceNeeded(0, dir(context).listFiles()?.maxOfOrNull { it.length() } ?: 0) else 0
        dir(context).list()?.singleOrNull()?.let { refuse(context, it.removeSuffix(".apk"), step) } // U41: the file is named by its SHA-256
        if (!step.keeps) dir(context).deleteRecursively()
        ended(context, UpdateNow(step, total = need, confirm = confirm.takeIf { step == UpdateStep.ASKED }))
    }
}

/** Android's own installer, through a session (the file is never handed to another app). */
internal object RealPhone : UpdatePhone, FilesEnv by PhoneEnv {
    // Both flags: Android 9 to 12 read a file's certificates only when the older flag is set as well; only signingInfo is
    // read, never the older `signatures`.
    @Suppress("DEPRECATION")
    @SuppressLint("PackageManagerGetSignatures")
    private const val SIGNERS = PackageManager.GET_SIGNING_CERTIFICATES or PackageManager.GET_SIGNATURES

    override fun mayInstall(app: Context) = app.packageManager.canRequestPackageInstalls()

    override fun read(app: Context, file: File): ApkFacts? = app.packageManager.getPackageArchiveInfo(file.path, SIGNERS)?.let(::facts)

    override fun installed(app: Context): ApkFacts = facts(app.packageManager.getPackageInfo(app.packageName, SIGNERS))

    override fun stage(app: Context, file: File): Pair<Int, String> {
        val installer = app.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(app.packageName) // Android itself refuses a file of any other app in this session
            setSize(file.length())
        }
        val id = installer.createSession(params)
        val digest = MessageDigest.getInstance("SHA-256")
        installer.openSession(id).use { session ->
            session.openWrite("app.apk", 0, file.length()).use { out ->
                DigestInputStream(file.inputStream(), digest).use { it.copyTo(out, 1 shl 16) }
                session.fsync(out)
            }
        }
        return id to digest.digest().joinToString("") { "%02x".format(it) }
    }

    override fun commit(app: Context, session: Int) = app.packageManager.packageInstaller.openSession(session).use { it.commit(UpdateReceiver.sender(app)) }

    override fun abandon(app: Context) {
        val installer = app.packageManager.packageInstaller
        for (open in installer.mySessions) runCatching { installer.abandonSession(open.sessionId) }
    }

    /** ponytail: the current signers only: after a key change by Android's v3 scheme the update is refused; read the history then. */
    private fun facts(info: PackageInfo) = ApkFacts(
        info.packageName, info.longVersionCode,
        info.signingInfo?.apkContentsSigners.orEmpty().map { sha256Hex(it.toByteArray().inputStream()) }.toSet(),
    )
}

/**
 * Android's answer to the install, and the app replaced by its update. Not open to other apps: only the phone reaches it,
 * its installer through the session's own address.
 */
class UpdateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) return AppUpdate.installed(context)
        val confirm = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java) else @Suppress("DEPRECATION") intent.getParcelableExtra(Intent.EXTRA_INTENT)
        AppUpdate.answered(context, intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, 0), intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE), confirm)
    }

    companion object {
        /** This receiver by name, so it reaches nothing else; mutable, as Android's installer adds its answer (Android 12 and newer). */
        fun sender(context: Context) = PendingIntent.getBroadcast(
            context, 0, Intent(context, UpdateReceiver::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0),
        ).intentSender
    }
}
