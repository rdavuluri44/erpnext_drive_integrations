package com.example.erp.app

import android.content.Context
import com.example.erp.core.DrawnFence
import com.example.erp.core.Reply
import com.example.erp.core.Seal
import com.example.erp.core.Transport
import java.io.File
import java.security.MessageDigest
import java.time.LocalDate
import java.util.UUID
import org.json.JSONException
import org.json.JSONObject

/** One site's map as the page gets it (b144, F17). */
sealed interface SiteMapGot {
    /**
     * [file]: a plain copy for the map engine while the page is open; [fromCopy]: the kept one (no signal); [shapes]: what
     * the file carries to draw beside its picture (null: the picture only).
     */
    data class Ready(val file: File, val map: DrawnFence.SiteMap, val fromCopy: Boolean, val shapes: SiteShapes? = null) : SiteMapGot

    /** The server has no map for this site yet (or no longer). */
    data object NotReady : SiteMapGot

    /** No answer and no map kept on this phone. */
    data object NoAnswer : SiteMapGot

    data class Failed(val sentence: String) : SiteMapGot
}

/** Where the draw page gets a site's map; a stand-in in tests. Every function blocks: call it off the main thread. */
interface SiteMapSource {
    fun open(site: String): SiteMapGot

    /** The plain copies handed to the map go (the page closed). */
    fun close()

    /** M6: the site's saved map leaves this phone. */
    fun remove(site: String)
}

/**
 * The site maps on the phone (b144, F17): the server's read (P298, `DrawnFence.SITE_MAP`) says where the site's map file
 * is, its version and SHA-256; the file is fetched once per version, checked, and kept sealed with the app's data key in
 * the no-backup folder (public imagery, but it says where the company's sites are), so the page works without signal.
 * The map engine reads a plain file, so a plain copy under a random name lives only while the page is open; every wipe
 * and every close deletes the copies.
 */
class ServerSiteMaps(
    private val reader: Transport,
    private val fetch: (String, Map<String, String?>, File, Long) -> Fetched,
    private val dir: File,
    private val withKey: ((ByteArray) -> ByteArray?) -> ByteArray?,
    // How a file's bytes reach the storage; a stand-in in tests (a slow phone).
    private val write: (File, ByteArray) -> Unit = { file, bytes -> file.writeBytes(bytes) },
) : SiteMapSource {
    private val open = File(dir, OPEN)

    private fun id(site: String) = hex(MessageDigest.getInstance("SHA-256").digest(site.toByteArray())).take(32)
    private fun mapFile(site: String) = File(dir, id(site) + ".map")
    private fun infoFile(site: String) = File(dir, id(site) + ".info")

    /**
     * Any trouble with the phone's storage is said in words (the Opus review of P298), never a crash. No lock is held
     * over the server's read, the download or a write (a wipe never waits for them): files are written under temporary
     * names, then renamed under [LOCK] only while no wipe came since this opening began ([generation]). A wipe during the
     * opening gives [SiteMapGot.NoAnswer], never a storage sentence.
     */
    override fun open(site: String): SiteMapGot {
        val began = generation
        return try {
            synchronized(LOCK) {
                // Leftovers of a page that ended without its close, a fetch or a write cut off: gone before anything else.
                open.listFiles().orEmpty().forEach { it.delete() }
                dir.listFiles { f -> f.name.endsWith(".part") || f.name.endsWith(TEMP) }.orEmpty().forEach { it.delete() }
            }
            opened(site, began)
        } catch (e: java.io.IOException) {
            if (generation != began) SiteMapGot.NoAnswer else SiteMapGot.Failed(NO_ROOM)
        }
    }

    /** [step] under the lock, unless a wipe came since [began]: then nothing happens and [leftovers] go. */
    private fun <T> unlessWiped(began: Long, vararg leftovers: File, step: () -> T): T? = synchronized(LOCK) {
        if (generation != began) null.also { leftovers.forEach { it.delete() } } else step()
    }

    /** [bytes] written to [into] outside the lock (under a temporary name), then moved in place unless a wipe came. */
    private fun place(began: Long, vararg files: Pair<File, ByteArray>): Boolean {
        val temps = files.map { (into, bytes) -> File(into.parentFile, into.name + TEMP).also { write(it, bytes) } }
        return unlessWiped(began, *temps.toTypedArray()) {
            files.zip(temps).forEach { (f, temp) -> if (!temp.renameTo(f.first)) throw java.io.IOException("not moved: ${f.first.name}") }
        } != null
    }

    private fun opened(site: String, began: Long): SiteMapGot {
        val reply = reader.call(DrawnFence.SITE_MAP, mapOf("site" to site), UUID.randomUUID().toString())
        val kept = keptInfo(site)
        val answer = reply as? Reply.Answer
        if (answer == null || passing(answer)) return if (reply is Reply.Unsafe) SiteMapGot.Failed(reply.sentence) else kept?.let { plain(site, it, true, began) } ?: SiteMapGot.NoAnswer
        if (answer.status == 401 || answer.status in 300..399) return SiteMapGot.Failed(com.example.erp.core.Why.SIGNED_OUT.sentence)
        val map = answer.takeIf { it.status in 200..299 }?.let { DrawnFence.siteMap(ServerAttendance.nested(it.fields["map"])) }
            ?: return SiteMapGot.NotReady.also { remove(site) }
        if (kept != null && kept.version == map.version && kept.sha256 == map.sha256) return plain(site, map, false, began)
        val part = File(dir, id(site) + ".part")
        unlessWiped(began) { dir.mkdirs() } ?: return SiteMapGot.NoAnswer
        return when (fetch(map.method, map.args, part, map.sizeBytes)) {
            Fetched.Whole -> {
                unlessWiped(began, part) { } ?: return SiteMapGot.NoAnswer
                val bytes = part.readBytes().also { part.delete() }
                if (bytes.size.toLong() != map.sizeBytes || hex(MessageDigest.getInstance("SHA-256").digest(bytes)) != map.sha256) return SiteMapGot.Failed(DAMAGED)
                val name = id(site)
                val sealedMap = withKey { Seal.seal(it, "$DIR/$name.map", bytes) } ?: return SiteMapGot.Failed(LOCKED)
                val sealedInfo = withKey { Seal.seal(it, "$DIR/$name.info", info(map).toByteArray()) } ?: return SiteMapGot.Failed(LOCKED)
                if (!place(began, mapFile(site) to sealedMap, infoFile(site) to sealedInfo)) return SiteMapGot.NoAnswer
                plain(site, map, false, began)
            }
            is Fetched.Lost -> {
                unlessWiped(began, part) { } ?: return SiteMapGot.NoAnswer
                kept?.let { plain(site, it, true, began) } ?: SiteMapGot.NoAnswer
            }
            else -> {
                unlessWiped(began, part) { part.delete() }
                SiteMapGot.Failed(DAMAGED)
            }
        }
    }

    /**
     * Not the server's word about this map (as `DrawnFence.afterPropose`): it is busy or down, or something in front of it
     * answered (a gateway's 404 during a deploy, a page). "No map" is only its own answer: `ok` with no `map`, or a `code`.
     */
    private fun passing(answer: Reply.Answer): Boolean = when (answer.status) {
        401, in 300..399 -> false // signed out, said below
        408, 429, in 500..599 -> true
        in 200..299 -> answer.fields["ok"] == null
        else -> answer.fields["code"] in setOf(null, "busy", "in_progress")
    }

    /** The kept map opened into a plain copy for the engine. */
    private fun plain(site: String, map: DrawnFence.SiteMap, fromCopy: Boolean, began: Long): SiteMapGot {
        val sealed = mapFile(site).takeIf { it.exists() }?.readBytes() ?: return SiteMapGot.NoAnswer
        val bytes = withKey { Seal.open(it, "$DIR/${id(site)}.map", sealed) ?: ByteArray(0) } ?: return SiteMapGot.Failed(LOCKED)
        if (bytes.isEmpty()) return SiteMapGot.NoAnswer.also { remove(site) }
        val shapes = SiteShapes.read(bytes)
        val file = File(open, UUID.randomUUID().toString() + ".pmtiles")
        unlessWiped(began) { open.mkdirs() } ?: return SiteMapGot.NoAnswer
        if (!place(began, file to bytes)) return SiteMapGot.NoAnswer
        return SiteMapGot.Ready(file, map, fromCopy, shapes)
    }

    private fun keptInfo(site: String): DrawnFence.SiteMap? {
        val sealed = infoFile(site).takeIf { it.exists() }?.readBytes() ?: return null
        val text = withKey { Seal.open(it, "$DIR/${id(site)}.info", sealed) ?: ByteArray(0) }?.toString(Charsets.UTF_8) ?: return null
        return try {
            val j = JSONObject(text)
            val args = j.getJSONObject("args")
            DrawnFence.SiteMap(
                j.getString("method"), args.keys().asSequence().associateWith { args.getString(it) }, j.getString("version"),
                j.getDouble("south"), j.getDouble("west"), j.getDouble("north"), j.getDouble("east"), j.getLong("size"), j.getString("sha256"),
                j.getString("credit"), j.optString("photo_day").takeIf { it.isNotEmpty() }?.let(LocalDate::parse),
            )
        } catch (e: JSONException) {
            null
        } catch (e: java.time.format.DateTimeParseException) {
            null
        }
    }

    private fun info(map: DrawnFence.SiteMap): String = JSONObject().put("method", map.method).put("args", JSONObject(map.args)).put("version", map.version)
        .put("south", map.south).put("west", map.west).put("north", map.north).put("east", map.east).put("size", map.sizeBytes)
        .put("sha256", map.sha256).put("credit", map.credit).put("photo_day", map.photoDay?.toString() ?: "").toString()

    override fun close() = synchronized(LOCK) {
        open.listFiles().orEmpty().forEach { it.delete() }
    }

    override fun remove(site: String) = synchronized(LOCK) {
        mapFile(site).delete()
        infoFile(site).delete()
        Unit
    }

    companion object {
        const val DIR = "site-maps"
        private const val OPEN = "open"
        private const val TEMP = ".tmp"
        const val DAMAGED = "The site map came back damaged, so it is not shown. Walk the edge instead, or try again later."
        const val LOCKED = "Unlock the app to open the site map."
        const val NO_ROOM = "The site map could not be kept on this phone. Free some space, then open the page again."

        private fun hex(bytes: ByteArray) = bytes.joinToString("") { ((it.toInt() and 0xff) + 0x100).toString(16).substring(1) }

        fun dir(context: Context) = File(context.applicationContext.noBackupFilesDir, DIR)

        // One short lock for every instance and the wipe, never held over a network call; [generation] moves with each
        // wipe, so an opening that began before it writes nothing afterwards (the Opus review of 6e5997a0).
        private val LOCK = Any()

        @Volatile
        private var generation = 0L

        /** Every wipe: the kept maps and their open copies go (deleting needs no key); never waits for a download. P323: false when a file stays. */
        fun wipe(context: Context): Boolean = synchronized(LOCK) {
            generation++
            dir(context).deleteRecursively()
        }
    }
}
