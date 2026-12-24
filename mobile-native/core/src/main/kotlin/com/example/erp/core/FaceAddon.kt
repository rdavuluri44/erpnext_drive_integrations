package com.example.erp.core

/*
 * The face files from the server instead of inside the app (P135; API.md "face_addon_manifest (GET) and
 * face_addon_file (GET)"; production plan 2.1-2.4). The server lists the files (`files[]`: name, kind, version, size,
 * SHA-256, required) and whether this person's role needs the face part (`face_part`). Only a person whose role needs
 * it downloads anything (supervisors, engineers, HR Execs, the HR Head, the admin; never a project manager: the
 * server decides). Each file comes in pieces that continue after a lost connection (HTTP Range) and is used only when
 * its SHA-256 is the manifest's; a file that fails its check is deleted, never loaded. The trust in the manifest's
 * sums is the signed-in TLS connection to the one server (the owner, entry 576: the MiniFASNet sums come from the manifest).
 * Where the app also has its own pin for a file (the publisher files: AuraFace, the strangers, the ICT face, the
 * voice), the manifest's sum must equal it as well, so a changed file is never even downloaded.
 *
 * Path table (one test per row in FaceAddonTest):
 *
 * | #   | What comes                                                   | What the app does                                           |
 * |-----|--------------------------------------------------------------|-------------------------------------------------------------|
 * | A1  | a manifest with every field right                            | the files, in the server's order                            |
 * | A2  | a manifest with any field missing, of a wrong type, a size   | unreadable: nothing is downloaded or deleted, "could not be |
 * |     | under 1, a sum that is not 64 small hex letters, a name with | read"                                                       |
 * |     | a path in it, the same name twice, an unknown kind           |                                                             |
 * | A3  | `face_part` false                                            | nothing is downloaded; face files already here are deleted  |
 * | A4  | `face_part` true without one of the files the app runs       | nothing is downloaded: "ask your admin", naming the file    |
 * | A5  | a sum that differs from the app's own pin for that file      | an engine file: nothing is downloaded, "update the app";    |
 * |     |                                                              | another (a voice file): left out; files the app carries     |
 * |     |                                                              | itself: never downloaded                                    |
 * | A6  | a file kept here with the manifest's sum                     | not downloaded again                                        |
 * | A7  | a file kept here with another sum, or no longer listed       | deleted                                                     |
 * | A8  | less free space than what is left plus [HEADROOM]            | nothing starts; the sizes in MB and what to do              |
 * | A9  | a phone on mobile data                                       | nothing starts by itself; the size and the choice           |
 * | A10 | a part file shorter than the file                            | asked from where it stopped (Range)                         |
 * | A11 | a part file as long as the file                              | checked, not asked again                                    |
 * | A12 | a part file longer than the file                             | deleted, asked from the start                               |
 * | A13 | 206 with exactly the asked range of this size                | added to the part file                                      |
 * | A14 | 200 (the server sent the whole file)                         | the part file is started again with it                      |
 * | A15 | 206 with another range, or another total size                | the part file is deleted: damaged                           |
 * | A16 | 416 (the range does not fit)                                 | the part file is deleted, asked from the start              |
 * | A17 | a whole file whose SHA-256 is not the manifest's             | deleted, never loaded; "arrived damaged"                    |
 * | A18 | `file_not_found`                                             | the list is read again at the next try                      |
 * | A19 | progress                                                     | "Downloading the face files: 12 of 30 MB"                   |
 */

/** One file of `face_addon_manifest`'s `files[]`. */
data class AddonFile(val name: String, val kind: String, val version: String, val size: Long, val sha256: String, val required: Boolean)

/** `face_addon_manifest`'s answer: the files this person may have, and whether their role needs the face part. */
data class AddonManifest(val files: List<AddonFile>, val facePart: Boolean)

/** What a stored part of a file means before asking for the rest (A10 to A12). */
enum class PartFile { FROM_START, CONTINUE, CHECK_ONLY, DELETE_FIRST }

/** What an answer to a file request means for the part file (A13 to A16). */
enum class FilePiece { ADD, START_AGAIN, DAMAGED, RANGE_REFUSED }

/** What stops the download before it starts (A3 to A5, A8, A9), each with its sentence. */
sealed interface AddonPlan {
    /** A3: this person's role does not need the face part. */
    data object NotForYou : AddonPlan

    /** A2: the list could not be read. */
    data object Unreadable : AddonPlan

    /** A4, A5: the server's list does not fit this app. */
    data class Unusable(val sentence: String) : AddonPlan

    /** Everything is here and checked; [stale] are kept files to delete (A7). */
    data class Ready(val stale: Set<String>) : AddonPlan

    /** [fetch] still has to come ([left] bytes, part files counted); [stale] are kept files to delete first (A7). */
    data class Fetch(val fetch: List<AddonFile>, val left: Long, val total: Long, val stale: Set<String>) : AddonPlan
}

object FaceAddon {
    const val MANIFEST = "erpnext_drive_integrations.custom_hr.face_api.face_addon_manifest"
    const val FILE = "erpnext_drive_integrations.custom_hr.face_api.face_addon_file"

    /** The files the face engine cannot start without (Trial.kt's `Engine`): AuraFace, the strangers, the ICT face and
     *  the two MiniFASNet files. The voice is not among them: without Kokoro the phone's own voice speaks. */
    val ENGINE = listOf("auraface_glintr100.onnx", "strangers.bin", "ict468.bin", "MiniFASNetV2_float32.tflite", "MiniFASNetV1SE_float32.tflite")

    /** The phone keeps this much free beside the face files (ponytail: a fixed margin; a setting if phones run short). */
    const val HEADROOM = 100_000_000L

    private val KINDS = setOf("face", "voice", "notice")

    /**
     * A file name the server may list (its own rule: `[A-Za-z0-9._-]{1,120}`, never the manifest itself), no path, and
     * never a name of the phone's own files beside them (the record `kept.json`, a part file `*.part`).
     */
    fun validName(name: String): Boolean = name.length in 1..120 && name != "manifest.json" && name != "." && name != ".." &&
        name != "kept.json" && !name.endsWith(".part") &&
        name.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '.' || it == '_' || it == '-' }

    private fun validSum(sum: String) = sum.length == 64 && sum.all { it in '0'..'9' || it in 'a'..'f' }

    /** A whole number of the answer, never a fraction or text. */
    internal fun whole(value: Any?): Long? = when (value) {
        is Int -> value.toLong()
        is Long -> value
        is Short -> value.toLong()
        is Double -> value.takeIf { it.isFinite() && it == Math.floor(it) && kotlin.math.abs(it) < 9.0e15 }?.toLong()
        is Float -> value.toDouble().takeIf { it.isFinite() && it == Math.floor(it) && kotlin.math.abs(it) < 1.6e7 }?.toLong()
        else -> null
    }

    /** A top-level yes or no as the connection hands it on (text): exactly "true" or "false". */
    fun flag(text: String?): Boolean? = when (text) {
        "true" -> true
        "false" -> false
        else -> null
    }

    /** A top-level whole number as the connection hands it on (text): digits only, no sign, no fraction. */
    fun count(text: String?): Long? = text?.takeIf { it.length in 1..15 && it.all { c -> c in '0'..'9' } }?.toLong()

    /**
     * A1, A2: the answer as the connection hands it on (every top-level field as text); [json] turns the text of a JSON
     * list or object into plain values (Lists, Maps, Strings, Numbers, Booleans; null when it is not JSON). Null when
     * any part is damaged.
     */
    fun manifest(fields: Map<String, String?>, json: (String) -> Any?): AddonManifest? {
        val facePart = flag(fields["face_part"]) ?: return null
        val rows = fields["files"]?.let(json) as? List<*> ?: return null
        val files = rows.map { row ->
            val r = row as? Map<*, *> ?: return null
            val name = r["name"] as? String ?: return null
            val kind = r["kind"] as? String ?: return null
            val version = r["version"] as? String ?: return null
            val size = whole(r["size"]) ?: return null
            val sum = r["sha256"] as? String ?: return null
            val required = r["required"] as? Boolean ?: return null
            if (!validName(name) || kind !in KINDS || size < 1 || !validSum(sum)) return null
            AddonFile(name, kind, version, size, sum, required)
        }
        if (files.map { it.name }.toSet().size != files.size) return null
        return AddonManifest(files, facePart)
    }

    /**
     * A3 to A7: what to do with [manifest] when [kept] are the files here (name to the SHA-256 they were checked
     * against) and [partial] the bytes of each part file. [pins]: the app's own sums for some files (A5): an engine
     * file that differs stops everything; any other (a voice file) is left out, and the phone's own voice speaks.
     * [skip]: files the app always carries itself (the face finder's model), never downloaded.
     */
    fun plan(manifest: AddonManifest?, kept: Map<String, String>, partial: (String) -> Long, pins: Map<String, String>, skip: Set<String> = emptySet()): AddonPlan {
        manifest ?: return AddonPlan.Unreadable
        if (!manifest.facePart) return AddonPlan.NotForYou
        val listed = manifest.files.associateBy { it.name }
        ENGINE.firstOrNull { it !in listed }?.let {
            return AddonPlan.Unusable("The company system's face files are not complete ($it is missing). Ask your admin.")
        }
        fun pinned(f: AddonFile) = pins[f.name]?.let { it == f.sha256 } ?: true
        manifest.files.firstOrNull { it.name in ENGINE && !pinned(it) }?.let { f ->
            return AddonPlan.Unusable("The company system's face files do not fit this app (${f.name}). Update the app.")
        }
        val wanted = manifest.files.filter { it.name !in skip && pinned(it) }.associateBy { it.name }
        val stale = kept.filter { (name, sum) -> wanted[name]?.sha256 != sum }.keys
        val fetch = wanted.values.filter { kept[it.name] != it.sha256 }
        if (fetch.isEmpty()) return AddonPlan.Ready(stale)
        val total = wanted.values.sumOf { it.size }
        val left = fetch.sumOf { f -> f.size - partial(f.name).coerceIn(0, f.size) }
        return AddonPlan.Fetch(fetch, left, total, stale)
    }

    /** A8: enough free space for what is left, with [HEADROOM] for the phone itself. */
    fun enoughSpace(free: Long, left: Long): Boolean = free - left >= HEADROOM

    /** A10 to A12: what a part file of [have] bytes means for a file of [size] bytes. */
    fun part(have: Long, size: Long): PartFile = when {
        have <= 0 -> PartFile.FROM_START
        have < size -> PartFile.CONTINUE
        have == size -> PartFile.CHECK_ONLY
        else -> PartFile.DELETE_FIRST
    }

    /** The Range header for a part file of [have] bytes, or null to ask for the whole file. */
    fun range(have: Long): String? = if (have > 0) "bytes=$have-" else null

    /**
     * A13 to A16: an answer of [status] with its `Content-Range` header [contentRange] to a request from [from] of a
     * file of [size] bytes. Only the exact range asked, to the end of the file of that size, is added.
     */
    fun piece(status: Int, contentRange: String?, from: Long, size: Long): FilePiece = when (status) {
        200 -> FilePiece.START_AGAIN
        206 -> if (contentRange == "bytes $from-${size - 1}/$size") (if (from == 0L) FilePiece.START_AGAIN else FilePiece.ADD) else FilePiece.DAMAGED
        416 -> FilePiece.RANGE_REFUSED
        else -> FilePiece.DAMAGED
    }

    /** Megabytes as people read them (1 MB = 1,000,000 bytes): what is done rounded down, a size rounded up. */
    private fun mbDown(bytes: Long) = bytes.coerceAtLeast(0) / 1_000_000
    fun mb(bytes: Long): Long = (bytes.coerceAtLeast(0) + 999_999) / 1_000_000

    /** A19. */
    fun progress(done: Long, total: Long): String = "Downloading the face files: ${mbDown(done)} of ${mb(total)} MB"

    /** A8. */
    fun noSpace(left: Long, free: Long): String =
        "The face files need ${mb(left + HEADROOM)} MB of free space. This phone has ${mbDown(free)} MB free. " +
            "Free some space (old videos, photos or apps), then tap Try again."

    /** A9. */
    fun mobileData(left: Long): String =
        "This phone is on mobile data. The face files use about ${mb(left)} MB of data. They download by themselves on Wi-Fi, or tap Download on mobile data."

    const val WIFI_NOTE = "On Wi-Fi the face files download by themselves. If the connection is lost, the download continues from where it stopped."
    const val UNREADABLE = "The list of face files could not be read. Nothing was changed. Try again later."
    const val DAMAGED = "A face file arrived damaged. It was deleted and is never used. Tap Try again."
    const val LOST = "The connection was lost. The download continues from where it stopped: tap Try again, or it continues at the next start with signal."
    const val GONE = "The company system no longer offers one of the face files. Try again later; if it stays, ask your admin."
    const val NOT_FOR_YOU = "Your role does not use face work, so this phone keeps no face files."
    const val READY = "The face files are on this phone and checked."
    const val IN_APP = "The face files are inside this test build."
    const val NOT_SIGNED_IN = "Sign in to download the face files."
    const val LOCKED = "The app locked, so the download paused. Open the app with your fingerprint and tap Try again: it continues from where it stopped."

    /** The sentence for a refusal of a file or the list (A18 and the general ones). */
    fun refusal(status: Int, code: String?): String = when {
        code == "file_not_found" || status == 404 -> GONE
        status == 401 -> NOT_SIGNED_IN
        status == 403 -> NOT_FOR_YOU
        else -> "The company system could not send the face files now. Try again later."
    }
}
