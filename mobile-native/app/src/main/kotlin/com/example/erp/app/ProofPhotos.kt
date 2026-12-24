package com.example.erp.app

import android.content.Context
import android.util.Log
import com.example.erp.core.Seal
import com.example.erp.core.Tasks
import java.io.File
import java.io.IOException
import java.util.UUID

/**
 * The proof photos of task steps kept without signal (cleanup 2.91, second review of a2b1354a): each in its own file,
 * sealed with the app's data key and bound to its name, in the no-backup folder, so the outbox's one sealed value keeps
 * only the file's name and the photo's SHA-256 (the TeamMarks pattern). The name is random, never from the content.
 * A file goes when its item leaves the outbox (answered, removed, too old), with the outbox ([OutboxStore.forget]),
 * with the safe ([Safe.wipe]: sign-out, another person, a key erase, a new key), and when no item names it any more.
 *
 * Path table (one test per row in OutboxStoreTest, `pp*`):
 * | Row | Case                                              | Expected                                              |
 * |-----|---------------------------------------------------|-------------------------------------------------------|
 * | PP1 | a step with a photo is kept                       | the photo in its own sealed file; the outbox small    |
 * | PP2 | it is sent (and sent again after no answer)       | the same bytes (SHA-256 checked), the same request ID |
 * | PP3 | the file is missing or damaged                    | nothing sent; told the photo was lost, take a new one |
 * | PP4 | [MAX_PHOTOS] or [MAX_BYTES] wait already          | not kept: said in plain words                         |
 * | PP5 | a wipe (the outbox's, the safe's)                 | every photo file deleted                              |
 * | PP6 | an own check-in with its selfie                   | as before: inside the outbox value, never refused here|
 */
object ProofPhotos {
    /** A safety limit for the phone's storage only; the MD's rule keeps everything below it (9 Dec). */
    const val MAX_PHOTOS = 40
    const val MAX_BYTES = 80L * 1024 * 1024

    /** The outbox item's own fields for its photo: never sent; the photo itself goes in their place. */
    const val FILE = "photo_file"
    const val SHA = "photo_sha256"

    private const val DIR = "proof-photos"
    private const val SEALED = ".sealed"
    private const val TAG = "ProofPhotos"

    private fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)
    private fun file(context: Context, name: String) = File(dir(context), name + SEALED)
    private fun files(context: Context) = dir(context).listFiles().orEmpty().filter { it.name.endsWith(SEALED) }

    /** PP4: no room for one more (the count, or the sealed size with this one). */
    @Synchronized
    fun full(context: Context, photo: String): Boolean {
        val kept = files(context)
        return kept.size >= MAX_PHOTOS || kept.sumOf { it.length() } + photo.length > MAX_BYTES
    }

    /** PP1: the photo sealed in a new file; its name, or null when locked, full or not written (nothing is left half-way). */
    @Synchronized
    fun put(context: Context, photo: String): String? {
        if (full(context, photo)) return null
        val name = UUID.randomUUID().toString()
        // Sealed inside the session's own key use: the key is never copied out.
        val sealed = Session.withKey { Seal.seal(it, "$DIR/$name", photo.toByteArray()) } ?: return null
        val f = file(context, name)
        val next = File(dir(context).apply { mkdirs() }, "$name.new")
        return try {
            java.io.FileOutputStream(next).use { out ->
                out.write(sealed)
                out.fd.sync()
            }
            java.nio.file.Files.move(next.toPath(), f.toPath(), java.nio.file.StandardCopyOption.ATOMIC_MOVE)
            name
        } catch (e: IOException) {
            Log.e(TAG, "a proof photo could not be kept", e)
            next.delete()
            null
        }
    }

    /** What reading a kept photo gave. */
    sealed interface Read {
        data class Photo(val photo: String) : Read

        /** The app is locked, or the storage is busy: read again on the next run. */
        data object Later : Read

        /** PP3: missing, not sealed with this key, or not the photo that was kept (its SHA-256 differs). */
        data object Lost : Read
    }

    /** PP2, PP3: the photo named [name], checked against the [sha] the outbox kept. */
    fun read(context: Context, name: String, sha: String?): Read {
        val f = file(context, name)
        if (!f.exists()) return Read.Lost
        val bytes = try { f.readBytes() } catch (e: IOException) { Log.e(TAG, "a proof photo could not be read now", e); return Read.Later }
        val open = Session.withKey { Seal.open(it, "$DIR/$name", bytes) ?: ByteArray(0) } ?: return Read.Later
        val photo = String(open, Charsets.UTF_8)
        return if (open.isEmpty() || sha == null || Tasks.fingerprint(photo) != sha) Read.Lost else Read.Photo(photo)
    }

    @Synchronized
    fun delete(context: Context, name: String?) {
        if (name != null) file(context, name).delete()
    }

    /** Only the files [named] stay (an item that left while a file was being written leaves none behind). */
    @Synchronized
    fun keepOnly(context: Context, named: Set<String>) {
        for (f in files(context)) if (f.name.removeSuffix(SEALED) !in named) f.delete()
        dir(context).listFiles().orEmpty().filter { it.name.endsWith(".new") }.forEach { it.delete() }
    }

    /** PP5: every photo file goes (works while locked: deleting needs no key). */
    @Synchronized
    fun wipe(context: Context): Boolean = dir(context).deleteRecursively() // P323: false when something could not be deleted
}
