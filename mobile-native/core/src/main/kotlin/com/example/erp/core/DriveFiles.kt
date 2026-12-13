package com.example.erp.core

import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.util.Locale

/*
 * Project files through the ERP (Drive plan of 6 December 2026, door A; the owner's `file_links/README.md` at ad5f1c32, the
 * real contract): the places a person may open (`places`), a folder (`drive_store.api.files`), one file (`details`)
 * and its bytes (`fetch`), and links for someone outside (`make`, `mine`, `revoke`). Everything with the ERP's own
 * token at the ERP's own host; nothing new to reach. Nothing is kept on the phone: a file opened is written to a
 * random folder in the app's private storage and deleted after use (app `DriveOpen`).
 *
 * Path table (one test per row: core DriveFilesTest, app ServerFilesTest, FrameState in CockpitFrameTest):
 *
 * | #    | Situation                                                     | The app does / says                                            |
 * |------|---------------------------------------------------------------|----------------------------------------------------------------|
 * | DF1  | `modules` lacks `drive`                                       | no Files row under More                                        |
 * | DF2  | `places` has no project                                       | "No project files for you."                                    |
 * | DF3  | `not_available` (the switch is off)                           | "Files are not switched on yet. Ask your admin."               |
 * | DF4  | no signal                                                     | "Files need a connection." + Try again; nothing kept           |
 * | DF5  | `too_large` / `file_too_large`                                | "Too big to open on the phone. Open it on a computer."; no fetch|
 * | DF6  | the bytes' SHA-256 or length differ from the server's         | the file deleted; "The file arrived damaged. Try again."       |
 * | DF7  | `no_access`, `path_invalid`, `file_not_found`                 | its sentence; back to the folder                               |
 * | DF8  | `drive_unavailable`, `rate_limited`                           | "Drive is not answering. Try again in a few minutes."          |
 * | DF9  | a picture or a PDF                                            | shown inside the app; the file gone after closing              |
 * | DF10 | another kind, ordinary                                        | the chooser, read-only grant; revoked and deleted on return    |
 * | DF11 | another kind, `sensitive`                                     | "...Open it on a computer."; no chooser                        |
 * | DF12 | Share a link                                                  | `make` once per request ID; the share sheet gets text only     |
 * | DF13 | Share by someone without a maker role (`not_allowed`)         | the server's refusal in words; the button goes for this visit  |
 * | DF14 | lock, sign-out or another person while a file is open         | the folder deleted                                             |
 * | DF15 | the app ended while a file was open                           | swept at the next start                                        |
 * | DF16 | a file waiting for chat longer than one day (`chat_upload`)   | never sent: "Not sent: the file was older than one day."       |
 * | DF17 | `chat_file` answers `{ok: false, code}`                       | its sentence; Try again only where trying again can help      |
 * | DF18 | My links: Withdraw                                            | `revoke` with a request ID; the row then says "Withdrawn"      |
 * | DF19 | a big file (over 20 MB) on mobile data                        | asked first; nothing is fetched until the person says so      |
 * | DF20 | a damaged answer (a field missing or of the wrong kind)       | "unreadable" + Try again, never an empty list                  |
 * | DF22 | an app to install (`.apk` and the like) or a script            | as DF11: "...Open it on a computer."; never to another app     |
 * | DF23 | a `mine` row with `inside` (a link put in chat)               | its own short group; never "Send the link"                     |
 * | DF21 | a certificate refused (`Reply.Unsafe`, `Fetched.Unsafe`)      | UNSAFE, or CLOCK_WRONG when only its dates failed; never DF4   |
 *
 * DF16 and DF17 are the rules only: chat's screens (b39) and the outbox (b35) use them when they are built.
 */

/** One project whose Drive space the person may open, with the folders of their own sites in it (`places`). */
data class DriveProject(val project: String, val label: String, val hasFiles: Boolean, val folders: List<String>)

/** One row of a folder (`drive_store.api.files`). [modified] is Drive's own time, null when it gave none. */
data class DriveEntry(val name: String, val path: String, val folder: Boolean, val size: Long, val modified: LocalDateTime?, val type: String)

/** One file (`details`): what decides how it opens. */
data class DriveDetails(
    val project: String,
    val path: String,
    val name: String,
    val size: Long,
    val modified: LocalDateTime?,
    val type: String,
    val version: String?,
    val image: Boolean,
    /** A word of the admin's list is in its name or folder (salary, bank, ...): it opens inside the app only. */
    val sensitive: Boolean,
    /** Larger than the server's `max_file_mb`: `fetch` would refuse it. */
    val tooLarge: Boolean,
)

/** A link for someone outside (`make`, `mine`): [address] only while it is open, and only for its maker. */
data class DriveLink(
    val link: String,
    val state: LinkState,
    val fileName: String,
    val size: Long,
    val forWhom: String,
    val validText: String,
    val address: String?,
    val downloadsAllowed: Int,
    val downloadsUsed: Int,
    /** A link put in chat (`chat_link`), not one for someone outside: never sent on from here (DF23). */
    val inside: Boolean = false,
)

enum class LinkState(val wire: String, val word: String) {
    OPEN("open", "Open"), ENDED("ended", "Ended"), REVOKED("revoked", "Withdrawn"), LOCKED("locked", "Locked");

    companion object {
        fun of(wire: Any?): LinkState? = entries.firstOrNull { it.wire == wire }
    }
}

/** How one file opens (DF9 to DF11). */
enum class DriveView { PICTURE, PDF, OTHER_APP, COMPUTER_ONLY }

/** A reading or a write's answer: the value, or the sentence and whether Try again can help. */
sealed interface DriveGot<out T> {
    data class Yes<T>(val value: T) : DriveGot<T>
    data class No(val sentence: String, val again: Boolean = true, val code: String? = null) : DriveGot<Nothing>
}

object DriveFiles {
    private const val LINKS = "erpnext_drive_integrations.file_links.api."
    const val PLACES = LINKS + "places"
    const val FOLDER = "erpnext_drive_integrations.drive_store.api.files"
    const val DETAILS = LINKS + "details"
    const val FETCH = LINKS + "fetch"
    const val MAKE = LINKS + "make"
    const val MINE = LINKS + "mine"
    const val REVOKE = LINKS + "revoke"

    /** What a link made on the phone says it was sent through (`make`'s `through`). */
    const val THROUGH = "Phone app"

    /**
     * DF19: above this a file is not fetched on mobile data before the person says so (1 MB = 1,000,000 bytes, as
     * the face files count). ponytail: fixed in the app, as the plan's question 6 recommends; an admin setting when
     * the owner adds one.
     */
    const val ASK_ON_DATA_BYTES = 20_000_000L

    /** A server name used as a file name on the phone: at most this many characters. */
    const val NAME_MAX = 120

    const val OFFLINE = "Files need a connection."
    const val NOTHING_KEPT = "Files need a connection. Nothing is kept on this phone: a file you open is deleted when you close it."
    const val NO_PROJECTS = "No project files for you."
    const val NO_SPACE = "This project has no Drive space yet."
    const val EMPTY_FOLDER = "This folder is empty."
    const val UNREADABLE = "The answer could not be read. Try again."
    const val SIGNED_OUT = "You are signed out. Sign in again."
    const val TOO_BIG = "Too big to open on the phone. Open it on a computer."
    const val DAMAGED = "The file arrived damaged. Try again."
    const val LOST = "The connection was lost while the file came. Try again."
    const val DRIVE_BUSY = "Drive is not answering. Try again in a few minutes."
    const val COMPUTER_ONLY = "This file opens only inside the app, and the app cannot show this kind of file. Open it on a computer."
    const val NO_APP = "No app on this phone opens this kind of file."
    const val CANNOT_SHOW = "The app cannot show this file. Open it on a computer."
    const val PRIVATE_NOTE = "Private file: it opens only inside the app."
    const val NOT_SHARED = "The link could not be made safely. Ask your admin."
    const val NO_LINKS = "You have made no links."
    const val NO_OUTSIDE_LINKS = "You have made no links for people outside."
    const val OLDER_THAN_A_DAY = "Not sent: the file was older than one day."

    /** Every refusal code of the calls used here, and of `chat_file`'s ordinary answers (DF17), in plain words. */
    private val SENTENCES = mapOf(
        "not_available" to "Files are not switched on yet. Ask your admin.",
        "not_signed_in" to SIGNED_OUT,
        "not_allowed" to "Your role does not make links. Ask your admin.",
        "rate_limited" to DRIVE_BUSY,
        "drive_unavailable" to DRIVE_BUSY,
        "no_access" to "You do not have access to this file.",
        "path_invalid" to "This file path is not valid.",
        "file_not_found" to "This file was not found in Drive.",
        "file_too_large" to TOO_BIG,
        "for_whom_needed" to "Write for whom the link is.",
        "email_invalid" to "This mail address cannot be used. Check it.",
        "email_needed" to "This file is private: write the person's mail address, so the one-time code goes to them.",
        "contact_not_found" to "This contact was not found.",
        "days_out_of_range" to "The link cannot last that long.",
        "downloads_out_of_range" to "The link cannot allow that many downloads.",
        "not_found" to "This link was not found.",
        "not_open" to "This link is no longer open.",
        "link_ended" to "This link has ended.",
        "link_revoked" to "This link was withdrawn.",
        "file_changed" to "The file was changed after it was sent, so it is not handed over. Ask the sender to send it again.",
        "file_gone" to "This file is no longer in Drive.",
    )

    /** DF17: the ordinary answers of `chat_file` after which trying again cannot help. */
    private val FINAL = setOf("link_ended", "link_revoked", "file_changed", "file_gone", "file_too_large")

    /** The sentence for a refusal [code]; the request ID's own words for those (Q2 to Q6); null for a code not known. */
    fun sentence(code: String?): String? = SENTENCES[code] ?: Requests.sentence(code)

    /** DF3, DF7, DF8: a refusal of a reading or a write, by its code, else the server's own words when readable. */
    fun refused(status: Int, code: String?, message: String?): DriveGot.No {
        if (status == 401 || status in 300..399 || code == "not_signed_in") return DriveGot.No(SIGNED_OUT, again = false, code = code)
        val words = sentence(code) ?: readable(message) ?: if (status >= 500) DRIVE_BUSY else "This was not accepted, and no reason was given."
        // Trying again helps only where nothing about the file or the person decided it.
        val again = code in setOf("drive_unavailable", "rate_limited") || status == 429 || status >= 500
        return DriveGot.No(words, again, code)
    }

    /** DF4, DF20: any reading, parsed by [parse] (null: damaged). */
    fun <T> read(reply: Reply, parse: (Map<String, String?>) -> T?): DriveGot<T> = when (reply) {
        is Reply.NoConnection -> DriveGot.No(OFFLINE)
        // DF21: a certificate refused, or the phone's date wrong: never "no signal".
        is Reply.Unsafe -> DriveGot.No(reply.sentence)
        is Reply.Answer -> if (reply.status in 200..299) parse(reply.fields)?.let { DriveGot.Yes(it) } ?: DriveGot.No(UNREADABLE)
        else refused(reply.status, reply.fields["code"], reply.message)
    }

    /** DF17: `chat_file`'s ordinary answer `{ok: false, code, message}`; null when it is not one (the file came). */
    fun chatRefusal(fields: Map<String, String?>): DriveGot.No? {
        if (fields["ok"] != "false") return null
        val code = fields["code"]
        return DriveGot.No(sentence(code) ?: readable(fields["message"]) ?: DRIVE_BUSY, again = code !in FINAL, code = code)
    }

    /** DF16: a file waiting for chat since [queuedMs] is never sent after one day (the owner's guide: "at most one day"). */
    fun tooOldForChat(queuedMs: Long, nowMs: Long): Boolean = nowMs - queuedMs >= 86_400_000L

    // ---------- the answers, strictly: a field missing or of the wrong kind makes the whole answer unreadable ----------

    /** `places`: `projects` as plain values (a list of objects). */
    fun places(projects: Any?): List<DriveProject>? {
        return (projects as? List<*>)?.map { row ->
            val map = row as? Map<*, *> ?: return null
            val folders = (map["folders"] as? List<*>)?.map { it as? String ?: return null } ?: return null
            DriveProject(
                map["project"] as? String ?: return null,
                map["label"] as? String ?: return null,
                map["has_files"] as? Boolean ?: return null,
                folders,
            )
        }
    }

    /** `drive_store.api.files`: the list as plain values. */
    fun entries(rows: Any?): List<DriveEntry>? {
        return (rows as? List<*>)?.map { row ->
            val map = row as? Map<*, *> ?: return null
            DriveEntry(
                map["name"] as? String ?: return null,
                map["path"] as? String ?: return null,
                map["folder"] as? Boolean ?: return null,
                whole(map["size"]) ?: return null,
                modified(map["modified"] as? String),
                map["type"] as? String ?: "",
            )
        }
    }

    /** `details` as the connection hands it on (every field as text). */
    fun details(fields: Map<String, String?>): DriveDetails? {
        return DriveDetails(
            fields["project"] ?: return null,
            fields["path"]?.takeIf { it.isNotEmpty() } ?: return null,
            fields["name"]?.takeIf { it.isNotEmpty() } ?: return null,
            fields["size"]?.toLongOrNull()?.takeIf { it >= 0 } ?: return null,
            modified(fields["modified"]),
            fields["type"].orEmpty(),
            fields["version"],
            yes(fields["image"]) ?: return null,
            yes(fields["sensitive"]) ?: return null,
            yes(fields["too_large"]) ?: return null,
        )
    }

    /** One link, from `make`'s answer (text) or a row of `mine` (plain values). */
    fun link(map: Map<String, Any?>): DriveLink? {
        fun text(name: String) = map[name] as? String
        fun number(name: String) = (map[name] as? String)?.toLongOrNull() ?: whole(map[name])
        val address = text("address")?.takeIf { it.isNotEmpty() }
        // Only an encrypted address is ever passed on (handbook 7: never a plain-http address).
        if (address != null && !address.startsWith("https://")) return null
        return DriveLink(
            text("link") ?: return null,
            LinkState.of(map["state"]) ?: return null,
            text("file_name") ?: return null,
            number("size") ?: return null,
            text("for_whom").orEmpty(),
            text("valid_text").orEmpty(),
            address,
            number("downloads_allowed")?.toInt() ?: return null,
            number("downloads_used")?.toInt() ?: return null,
            when (map["inside"]) {
                null, false, "false" -> false
                true, "true" -> true
                else -> return null // of another kind: the whole answer is unreadable (DF20)
            },
        )
    }

    /** `mine`: the links and whether there are more. */
    fun mine(links: Any?, more: String?): Pair<List<DriveLink>, Boolean>? {
        val list = (links as? List<*>)?.map { row -> (row as? Map<*, *>)?.let { m -> link(m.entries.associate { it.key.toString() to it.value }) } ?: return null } ?: return null
        return list to (yes(more) ?: return null)
    }

    private fun yes(text: String?): Boolean? = when (text) {
        "true" -> true
        "false" -> false
        else -> null
    }

    private fun whole(value: Any?): Long? = when (value) {
        is Int -> value.toLong()
        is Long -> value
        else -> null
    }?.takeIf { it >= 0 }

    private val HTTP_DATE = DateTimeFormatter.RFC_1123_DATE_TIME.withLocale(Locale.ENGLISH)

    /** Drive's time (`Sat, 05 Dec 2026 10:00:00 GMT`) on the phone's clock; null when it gave none or another form. */
    fun modified(text: String?, zone: ZoneId = ZoneId.systemDefault()): LocalDateTime? = try {
        text?.takeIf { it.isNotBlank() }?.let { ZonedDateTime.parse(it.trim(), HTTP_DATE).withZoneSameInstant(zone).toLocalDateTime() }
    } catch (e: DateTimeParseException) {
        null // Drive's time is only shown: a form it does not use is left out, never guessed
    }

    // ---------- opening a file ----------

    /** DF9 to DF11: inside the app (a picture, a PDF), in another app, or on a computer only (sensitive). */
    fun view(file: DriveDetails): DriveView = when {
        installable(file) -> DriveView.COMPUTER_ONLY
        file.image -> DriveView.PICTURE
        file.type.equals("application/pdf", ignoreCase = true) || file.name.endsWith(".pdf", ignoreCase = true) -> DriveView.PDF
        file.sensitive -> DriveView.COMPUTER_ONLY
        else -> DriveView.OTHER_APP
    }

    /** DF22: a file another app would install or run: never handed to one from here. */
    fun installable(file: DriveDetails): Boolean =
        file.type.trim().lowercase(Locale.ENGLISH) in INSTALL_TYPES || file.name.substringAfterLast('.', "").lowercase(Locale.ENGLISH) in INSTALL_ENDINGS
    private val INSTALL_TYPES = setOf("application/vnd.android.package-archive", "application/x-msdownload", "application/x-msdos-program", "application/java-archive", "application/x-sh")
    private val INSTALL_ENDINGS = setOf("apk", "apks", "apkm", "xapk", "aab", "exe", "msi", "bat", "cmd", "jar", "sh", "ps1", "vbs")

    /** DF19. */
    fun askOnData(size: Long, metered: Boolean): Boolean = metered && size > ASK_ON_DATA_BYTES

    fun dataQuestion(size: Long): String = "This file is about ${size(size)} and this phone is on mobile data. Open it now?"

    /** The kind another app is told: Drive's own when it is a plain `type/subtype`, else "any file". */
    fun viewType(type: String): String = type.trim().lowercase(Locale.ENGLISH).takeIf { KIND.matches(it) } ?: "application/octet-stream"
    private val KIND = Regex("[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*")

    /** Characters that turn text around on screen ("invoice‮fdp.exe" shows as "invoiceexe.pdf"). */
    private val TURNERS = Regex("[\\u061C\\u200E\\u200F\\u202A-\\u202E\\u2066-\\u2069]")

    /**
     * A server's file name as a name on the phone: never a path (separators, "." and ".." go), no control characters
     * or characters that turn text around, at most [NAME_MAX] characters with its ending kept. Letters of every
     * script stay (Indic names with their joiners too). The folder around it is random, so the name decides nothing.
     */
    fun cleanName(name: String): String {
        val last = name.substringAfterLast('/').substringAfterLast('\\')
        val plain = last.filterNot { it.isISOControl() }.replace(TURNERS, "").trim().trim('.').trim()
        if (plain.isEmpty()) return "file"
        if (plain.length <= NAME_MAX) return plain
        val ending = plain.substringAfterLast('.', "").takeIf { it.length in 1..10 }?.let { ".$it" }.orEmpty()
        return plain.take(NAME_MAX - ending.length) + ending
    }

    /** DF6: the bytes are the server's: the same length as it said, and the SHA-256 it sent (64 hex characters). */
    fun sameFile(expectedSha: String?, expectedLength: Long, sha: String, length: Long): Boolean =
        expectedSha != null && SHA.matches(expectedSha) && expectedSha.equals(sha, ignoreCase = true) && length == expectedLength
    private val SHA = Regex("[0-9a-fA-F]{64}")

    /** "840 KB", "2.4 MB" (1 MB = 1,000,000 bytes). */
    fun size(bytes: Long): String = if (bytes < 1_000_000) "${(bytes + 999) / 1000} KB" else String.format(Locale.ENGLISH, "%.1f MB", bytes / 1_000_000.0)

    // ---------- links ----------

    /** `make`'s arguments (DF12): the file, for whom, the recipient's mail when given, made through the phone app. */
    fun makeArgs(project: String, path: String, forWhom: String, email: String, requestId: String): Map<String, String?> = mapOf(
        "project" to project, "path" to path, "for_whom" to forWhom.trim(), "recipient_email" to email.trim().ifEmpty { null },
        "through" to THROUGH, "request_id" to requestId,
    )

    /** What the share sheet gets (DF12): text only, as the chat message carries it; never the file. Null: nothing safe to send. */
    fun shareText(link: DriveLink): String? {
        val address = link.address ?: return null
        if (link.state != LinkState.OPEN || link.inside) return null
        return listOf("${link.fileName} (${size(link.size)})", address, link.validText).filter { it.isNotEmpty() }.joinToString("\n")
    }

    /** "Downloaded 2 of 5 times." */
    fun downloads(link: DriveLink): String = "Downloaded ${link.downloadsUsed} of ${link.downloadsAllowed} times."
}
