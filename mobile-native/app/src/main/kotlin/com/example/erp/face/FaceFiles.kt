package com.example.erp.face

import android.annotation.SuppressLint
import android.content.Context
import android.net.ConnectivityManager
import android.os.StatFs
import android.util.AtomicFile
import android.util.Log
import com.example.erp.app.Account
import com.example.erp.core.Transport
import com.example.erp.app.Fetched
import com.example.erp.app.settingsMap
import com.example.erp.core.AddonPlan
import com.example.erp.core.FaceAddon
import com.example.erp.core.PartFile
import com.example.erp.core.Reply
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.util.UUID
import java.util.concurrent.Executors
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import org.json.JSONTokener

/** What the face files card says now: [words] for the person, and the step they may take. */
data class FilesNow(val kind: Kind, val words: String, val done: Long = 0, val total: Long = 0) {
    enum class Kind {
        /** Checking or downloading: nothing to tap. */
        WORKING,
        /** Here and checked (or inside the field build). */
        READY,
        /** Stopped, with Try again. */
        STOPPED,
        /** On mobile data: Download on mobile data, or wait for Wi-Fi. */
        ASK_DATA,
        /** Not for this person, or not checked yet. */
        NONE,
    }
}

/**
 * The face files on this phone (P135; `core` FaceAddon has the rules and their path table): downloaded from the
 * server into the app's own no-backup folder (`noBackupFilesDir/face-files`, never in a backup or a phone transfer),
 * each kept only after its SHA-256 was the manifest's, and checked again every time a model is loaded: a copy that
 * no longer matches is deleted, never loaded. The field build (a test build with `erpFaceModels`) carries them in the
 * APK instead, checked against the pins below; it never downloads.
 */
// Holds only the application's context, which lives as long as the process.
@SuppressLint("StaticFieldLeak")
object FaceFiles {
    private const val DIR = "face-files"
    private const val KEPT = "kept.json"
    private const val AURA_FILE = "auraface_glintr100.onnx"
    private const val TAG = "FaceFiles"

    /**
     * The app's own sums for the publisher files (deployment/face-models.json): a downloaded copy must have these too
     * (FaceAddon A5). The MiniFASNet files have none: their sums are the manifest's (the owner, entry 576; cleanup 2.60).
     */
    val PINS: Map<String, String> = mapOf(
        AURA_FILE to AURA_SHA256, "strangers.bin" to STRANGERS_SHA256, "ict468.bin" to ICT_SHA256, LANDMARKER to LANDMARKER_SHA256,
    ) + Kokoro.PINS

    /**
     * The field build only (cleanup 2.43): the sums of the MiniFASNet files inside its APK, our own float32 conversions
     * (0 changed decisions on 3,100 inputs, MD 1 Dec "2 a"). A downloaded copy is checked against the manifest instead.
     * These go with the field build.
     */
    private val FIELD_BUILD = mapOf(
        "MiniFASNetV2_float32.tflite" to "895b6c1eed51a91590be893911ef96c832f122f224583f62af1fa15f8ab9a6f6",
        "MiniFASNetV1SE_float32.tflite" to "4978ad69a0e55ef037fab6f7dac70e4e58dc94bc6647202dd50ce751357450a2",
    )

    /** The pins in use: [PINS]; the tests put their own here (their files are not the publisher's). */
    internal var pins: Map<String, String> = PINS

    /** Never downloaded: the face finder's model is in every APK (the camera's good-photo check uses it). */
    val IN_EVERY_APK = setOf(LANDMARKER)

    val now = MutableStateFlow(FilesNow(FilesNow.Kind.NONE, ""))
    private val worker = Executors.newSingleThreadExecutor()
    @Volatile private var running = false
    @Volatile private var kept: Map<String, Kept>? = null

    /** A downloaded file's checked sum and size. */
    data class Kept(val sha256: String, val size: Long)

    fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)

    /** The downloaded files, apart from the record (N1). */
    private fun files(context: Context) = File(dir(context), "files")

    /** The part files, each named by the sum it must reach (N3): a part of an older file is never continued into a newer one. */
    private fun parts(context: Context) = File(dir(context), "parts")

    /** The field build: the models are inside the APK. */
    fun inApp(context: Context): Boolean = context.applicationContext.assets.list("")?.contains(AURA_FILE) == true

    /** Every file the engine needs is here: in the APK, or downloaded and kept at its size (its sum is checked at load). */
    fun ready(context: Context): Boolean = inApp(context) || kept(context).let { k ->
        FaceAddon.ENGINE.all { name -> k[name]?.let { File(files(context), name).length() == it.size } == true }
    }

    @Synchronized
    fun kept(context: Context): Map<String, Kept> = kept ?: read(context).also { kept = it }

    private fun read(context: Context): Map<String, Kept> {
        val f = AtomicFile(File(dir(context), KEPT))
        if (!f.baseFile.exists()) return emptyMap()
        return try {
            val o = JSONObject(String(f.readFully(), Charsets.UTF_8))
            o.keys().asSequence().associateWith { n -> o.getJSONObject(n).let { Kept(it.getString("sha256"), it.getLong("size")) } }
        } catch (e: JSONException) {
            // A damaged record: nothing counts as checked; the files are fetched (or checked) again.
            f.delete()
            emptyMap()
        } catch (e: IOException) {
            f.delete()
            emptyMap()
        }
    }

    @Synchronized
    private fun keep(context: Context, next: Map<String, Kept>) {
        val d = dir(context).apply { mkdirs() }
        val f = AtomicFile(File(d, KEPT))
        val o = JSONObject()
        for ((n, k) in next) o.put(n, JSONObject().put("sha256", k.sha256).put("size", k.size))
        val out = f.startWrite()
        try {
            out.write(o.toString().toByteArray())
            f.finishWrite(out)
        } catch (e: IOException) {
            f.failWrite(out)
            throw e
        }
        kept = next
    }

    @Synchronized
    private fun forget(context: Context, name: String) {
        File(files(context), name).delete()
        val now = kept(context)
        if (name in now) keep(context, now - name)
    }

    /**
     * A file's bytes, only when they are the checked ones: a downloaded copy against the sum it was kept with (and the
     * app's pin, if it has one), deleted when it no longer matches; in the field build the APK's copy against its pin.
     * Throws when the file is missing or does not match: the engine then says it could not start.
     */
    fun raw(context: Context, name: String): ByteArray {
        if (inApp(context)) {
            val bytes = context.assets.open(name).use { it.readBytes() }
            pinned(bytes, name, assetSum(name))
            return bytes
        }
        val k = kept(context)[name] ?: throw IOException("$name is not on this phone")
        val f = File(files(context), name)
        val bytes = f.readBytes()
        val got = sha256Hex(bytes.inputStream())
        if (got != k.sha256 || pins[name]?.let { it != got } == true) {
            forget(context, name)
            error("$name: checksum $got is not the checked one; deleted")
        }
        return bytes
    }

    /** [raw] in a direct buffer, as LiteRT and MediaPipe take a model. */
    fun bytes(context: Context, name: String): ByteBuffer = raw(context, name).let { b ->
        ByteBuffer.allocateDirect(b.size).order(java.nio.ByteOrder.nativeOrder()).put(b).also { it.rewind() }
    }

    /**
     * A file on disk for an engine that opens a path (ONNX Runtime): the downloaded copy, checked in place first (and
     * deleted when it does not match); in the field build the APK's copy, as `copyAsset` makes it.
     */
    fun file(context: Context, name: String): File {
        if (inApp(context)) return copyAsset(context, name, assetSum(name))
        val k = kept(context)[name] ?: throw IOException("$name is not on this phone")
        val f = File(files(context), name)
        val got = f.inputStream().use { sha256Hex(it) }
        if (got != k.sha256 || pins[name]?.let { it != got } == true) {
            forget(context, name)
            error("$name: checksum $got is not the checked one; deleted")
        }
        return f
    }

    private fun assetSum(name: String) = pins[name] ?: FIELD_BUILD[name] ?: error("$name has no checksum in this build")

    /** Every downloaded face file goes (the person's role does not need them: FaceAddon A3). */
    @Synchronized
    fun deleteAll(context: Context) {
        deletes++
        dir(context).deleteRecursively()
        kept = null
    }

    /** Counts [deleteAll]: a download on its way keeps no file after one (a sign-out while it ran). */
    @Volatile private var deletes = 0

    /**
     * Checks the list and downloads what is missing, once at a time, off the main thread. [mobileData]: the person
     * tapped "Download on mobile data"; otherwise nothing is downloaded on a metered connection.
     */
    fun start(context: Context, line: FaceLine, mobileData: Boolean = false) {
        val app = context.applicationContext
        synchronized(this) {
            if (running) return
            running = true
        }
        worker.execute {
            try {
                runNow(app, line, mobileData).let { if (line.sameSignIn()) now.value = it }
            } finally {
                running = false
            }
        }
    }

    /** The download's steps on the calling thread, never throwing (the tests call it directly with their [env]). */
    internal fun runNow(app: Context, line: FaceLine, mobileData: Boolean, env: FilesEnv = PhoneEnv): FilesNow {
        val mine = deletes
        return try {
            run(app, line, mobileData, env)
        } catch (e: IOException) {
            // N6: the files were deleted under it (a sign-out): quietly over.
            if (mine != deletes) return FilesNow(FilesNow.Kind.NONE, "")
            Log.e(TAG, "face files not written", e)
            FilesNow(FilesNow.Kind.STOPPED, "The face files could not be written on this phone. Free some space, then tap Try again.")
        } catch (e: RuntimeException) {
            // Never a crash of the whole app for the download: said, logged, and Try again.
            Log.e(TAG, "face files not checked", e)
            FilesNow(FilesNow.Kind.STOPPED, "The face files could not be checked. Tap Try again; if it stays, ask your admin.")
        }
    }

    private fun stopped(words: String) = FilesNow(FilesNow.Kind.STOPPED, words)

    /** A refusal's sentence; a 401 while the app is locked is the lock, not a sign-out (the person is still signed in). */
    private fun said(status: Int, code: String?) =
        if (status == 401 && !com.example.erp.app.Session.isOpen) FaceAddon.LOCKED else FaceAddon.refusal(status, code)

    private fun run(app: Context, line: FaceLine, mobileData: Boolean, env: FilesEnv): FilesNow {
        if (inApp(app)) return FilesNow(FilesNow.Kind.READY, FaceAddon.IN_APP)
        val mine = deletes
        // S-c: nothing of a download of an earlier sign-in is shown.
        if (line.sameSignIn()) now.value = FilesNow(FilesNow.Kind.WORKING, "Checking the face files")
        val reply = line.reader.call(FaceAddon.MANIFEST, emptyMap(), UUID.randomUUID().toString())
        if (reply is Reply.NoConnection) return stopped("No connection. The face files are checked again at the next start with signal, or tap Try again.")
        if (reply is Reply.Unsafe) return stopped(reply.sentence)
        reply as Reply.Answer
        if (reply.status !in 200..299) return stopped(said(reply.status, reply.fields["code"]))
        val d = files(app).apply { mkdirs() }
        val partDir = parts(app).apply { mkdirs() }
        val manifest = FaceAddon.manifest(reply.fields, ::jsonOf)
        val sums = manifest?.files.orEmpty().associate { it.name to it.sha256 }
        fun part(name: String) = File(partDir, "${sums[name]}.part")
        val k = kept(app)
        val plan = FaceAddon.plan(manifest, k.mapValues { it.value.sha256 }, { part(it).length() }, pins, IN_EVERY_APK)
        val fetch = when (plan) {
            AddonPlan.Unreadable -> return stopped(FaceAddon.UNREADABLE)
            AddonPlan.NotForYou -> {
                deleteAll(app)
                return FilesNow(FilesNow.Kind.NONE, FaceAddon.NOT_FOR_YOU)
            }
            is AddonPlan.Unusable -> return stopped(plan.sentence)
            is AddonPlan.Ready -> {
                for (name in plan.stale) forget(app, name)
                return FilesNow(FilesNow.Kind.READY, FaceAddon.READY)
            }
            is AddonPlan.Fetch -> plan
        }
        for (name in fetch.stale) forget(app, name)
        // Part files of sums no longer asked for go (an older version of a file, a file no longer listed).
        val wanted = fetch.fetch.map { "${it.sha256}.part" }.toSet()
        partDir.listFiles()?.filter { it.name !in wanted }?.forEach { it.delete() }
        val free = env.free(d)
        if (!FaceAddon.enoughSpace(free, fetch.left)) return stopped(FaceAddon.noSpace(fetch.left, free))
        var done = fetch.total - fetch.left
        for (f in fetch.fetch) {
            if (!line.sameSignIn()) return FilesNow(FilesNow.Kind.NONE, "") // P331: a sign-out is asked for (or done): no further file
            // S4: before every file, so a phone that moved from Wi-Fi to mobile data stops and asks.
            if (!env.online(app)) return stopped("No connection. The face files download at the next start with signal, or tap Try again.").copy(done = done, total = fetch.total)
            if (env.metered(app) && !mobileData) return FilesNow(FilesNow.Kind.ASK_DATA, FaceAddon.mobileData(fetch.total - done), done, fetch.total)
            val p = part(f.name)
            when (FaceAddon.part(p.length(), f.size)) {
                PartFile.DELETE_FIRST -> p.delete()
                else -> Unit
            }
            val start = p.length()
            var tries = 0
            while (p.length() < f.size) {
                val base = done - p.length()
                val got = line.fetch(FaceAddon.FILE, mapOf("name" to f.name), p, f.size) { have ->
                    if (line.sameSignIn()) now.value = FilesNow(FilesNow.Kind.WORKING, FaceAddon.progress(base + have, fetch.total), base + have, fetch.total)
                }
                // N6: deleted meanwhile (a sign-out): the download ends quietly, never as "damaged" or "lost".
                if (got !is Fetched.Whole && mine != deletes) {
                    p.delete()
                    return FilesNow(FilesNow.Kind.NONE, "")
                }
                when (got) {
                    // Whole is the manifest's size, never less (a short file would be asked for again and again).
                    Fetched.Whole -> if (p.length() != f.size) { p.delete(); return stopped(FaceAddon.DAMAGED) }
                    is Fetched.Lost -> return stopped(FaceAddon.LOST).copy(done = base + p.length(), total = fetch.total)
                    Fetched.Damaged -> return stopped(FaceAddon.DAMAGED)
                    // The server's file is not what the part file began: once from the start, then stop.
                    Fetched.RangeRefused -> if (tries++ > 0) return stopped(FaceAddon.DAMAGED)
                    is Fetched.Refused -> return stopped(said(got.status, got.code))
                    is Fetched.Unsafe -> return stopped(got.sentence)
                }
            }
            // A17: the whole file is used only with the manifest's sum; otherwise deleted and never loaded.
            val sum = p.inputStream().use { sha256Hex(it) }
            if (sum != f.sha256) {
                p.delete()
                return stopped(FaceAddon.DAMAGED)
            }
            synchronized(this) {
                // Deleted meanwhile (sign-out, another person): nothing of this download is kept.
                if (mine != deletes) {
                    p.delete()
                    return FilesNow(FilesNow.Kind.NONE, "")
                }
                val target = File(d, f.name)
                target.delete()
                if (!p.renameTo(target)) throw IOException("could not keep ${f.name}")
                keep(app, kept(app) + (f.name to Kept(f.sha256, f.size)))
            }
            done += f.size - start
        }
        return FilesNow(FilesNow.Kind.READY, FaceAddon.READY)
    }
}

/**
 * The text of a JSON object or list (as the connection hands nested values on) as plain values: Maps, Lists,
 * Strings, Numbers, Booleans, null for JSON null. Null when the text is not a JSON object or list, or is nested too
 * deep to read (JsonDepth).
 */
internal fun jsonOf(text: String): Any? = if (com.example.erp.core.JsonDepth.tooDeep(text)) null else try { // b64, L3
    when (val v = JSONTokener(text).nextValue()) {
        is JSONObject -> settingsMap(v)
        is JSONArray -> settingsMap(JSONObject().put("x", v))["x"]
        else -> null
    }
} catch (e: JSONException) {
    null
} catch (e: StackOverflowError) {
    null // nested deeper than JsonDepth sees (single quotes, comments): unreadable, never a crash
}

/** What the face part talks to the server with (a seam: the signed-in [Account] in the app, a pretend server in tests). */
class FaceLine(
    val reader: Transport,
    val transport: Transport,
    val fetch: (method: String, args: Map<String, String?>, part: File, size: Long, progress: (Long) -> Unit) -> Fetched,
    /** False once the sign-in this line was made for has changed (signed out, another person; S2). */
    val sameSignIn: () -> Boolean = { true },
) {
    companion object {
        /** Bound to the sign-in now: its calls answer 401 once that sign-in ended, and [sameSignIn] turns false (S-b). */
        fun of(account: Account): FaceLine {
            val made = account.signInNumber
            return FaceLine(account.readerFor(made), account.transportFor(made), { m, a, p, s, progress -> account.fetch(m, a, p, s, progress, expect = made) }) {
                account.signInNumber == made && account.signedIn && !account.signOutDue // P331: no upload or download once a sign-out is asked for
            }
        }
    }
}

/** The phone's free space and connection (a seam for the tests). */
interface FilesEnv {
    fun free(dir: File): Long
    fun online(context: Context): Boolean
    fun metered(context: Context): Boolean
}

internal object PhoneEnv : FilesEnv {
    override fun free(dir: File) = StatFs(dir.path).availableBytes
    override fun online(context: Context) = context.getSystemService(ConnectivityManager::class.java).activeNetwork != null
    override fun metered(context: Context) = context.getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered
}
