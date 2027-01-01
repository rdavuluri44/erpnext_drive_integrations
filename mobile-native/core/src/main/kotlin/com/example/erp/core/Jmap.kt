package com.example.erp.core

import java.net.URI
import java.net.URLEncoder
import java.time.Instant
import java.time.format.DateTimeParseException

/*
 * Mail through the app's own small JMAP client (RFC 8620 core, RFC 8621 mail), phase 1: reading only. Free of Android
 * and of any network: the app sends the maps built here as JSON to the mail address and hands the answers back as
 * plain values (`settingsMap`). Only the calls built here are ever sent, and in phase 1 none of them changes a mail.
 *
 * The plan (b61, 8 Dec 2026): one request per refresh, chained by result references; the list fields only, always
 * named (`properties`); later refreshes ask only what changed since the kept state, and when the mail side cannot
 * tell, only the recent window is read again; a mail's text only when it is opened, cut at about 64 KB with a
 * "Show the rest" (J36); attachments listed, fetched only on a tap.
 *
 * Path table: every way in and out, each with its test (JmapTest).
 *
 * | #   | Way in or out                                                  | What happens                                               | Test |
 * |-----|----------------------------------------------------------------|------------------------------------------------------------|------|
 * | J1  | a good session                                                 | its `apiUrl` and `downloadUrl`; every account with mail,   | j01  |
 * |     |                                                                | the primary first; the server's call and object limits      |      |
 * | J2  | `apiUrl` or `downloadUrl` not https on the session's own host   | NOT_SET_UP: nothing is sent there (the sign-in would go     | j02  |
 * |     | (another host or port, a name before "@", http)                | with it)                                                    |      |
 * | J3  | a session without any account with mail                        | NO_MAILBOX                                                  | j03  |
 * | J4  | a session with a field missing or of the wrong kind            | UNREADABLE, never a guess                                   | j04  |
 * | J5  | the session's `username` is not one of `bootstrap` `mailboxes` | OTHER_PERSON: the mail sign-in is not kept                  | j05  |
 * |     | (case ignored)                                                 |                                                             |      |
 * | J6  | the first refresh of an account                                | one request: Mailbox/get, Email/query (newest first, no     | j06  |
 * |     |                                                                | total, at most WINDOW and the server's limit), Email/get of |      |
 * |     |                                                                | its IDs by reference; every call names its `properties`     |      |
 * | J7  | its answer                                                     | the mailboxes and the recent mail, newest first; the state  | j07  |
 * |     |                                                                | kept for the next refresh                                   |      |
 * | J8  | one damaged mailbox or mail in an answer                       | the whole answer is UNREADABLE (never half a list)          | j08  |
 * | J9  | a method error in place of an answer                           | account gone or refused: BOX_GONE; the server failing:      | j09  |
 * |     |                                                                | FAILED; any other kind: UNREADABLE                          |      |
 * | J10 | a later refresh (a state kept)                                 | one request: Mailbox/get, Email/changes since the state,    | j10  |
 * |     |                                                                | Email/get of what was made and of what changed (only its    |      |
 * |     |                                                                | read mark and mailboxes) by reference                       |      |
 * | J11 | its answer                                                     | new mail added, changed marks and moves applied, removed    | j11  |
 * |     |                                                                | mail gone; still only the newest WINDOW; the new state      |      |
 * | J12 | `cannotCalculateChanges`, or more changes than one answer holds| READ_AGAIN: the recent window only is read again (J6)       | j12  |
 * | J13 | the answer as a whole: no connection, too late, 401, 403, 429, | NO_CONNECTION, LATE, SIGNED_OUT (the app renews once       | j13  |
 * |     | 5xx, a page, a request-level problem, refused as not safe      | first), BOX_GONE, FAILED, FAILED, UNREADABLE, UNREADABLE,   |      |
 * |     |                                                                | NOT_SAFE or CLOCK                                           |      |
 * | J14 | an answer's `sessionState` differs from the session's          | the app reads the session again before the next request     | j14  |
 * | J15 | a mail opened                                                  | Email/get of that one mail: its text parts' values, cut at  | j15  |
 * |     |                                                                | BODY_BYTES ("Show the rest": J36), its attachments'         |      |
 * |     |                                                                | names, kinds and sizes; never the HTML parts, never a       |      |
 * |     |                                                                | picture                                                     |      |
 * | J16 | its answer                                                     | the text in order (an HTML-only mail: marked, for the app's | j16  |
 * |     |                                                                | text view), whether it was cut, the attachments; a mail no  |      |
 * |     |                                                                | longer there: GONE                                          |      |
 * | J17 | an attachment's address                                        | the session's `downloadUrl` filled in, every value encoded; | j17  |
 * |     |                                                                | only on the session's own host                              |      |
 * | J18 | the kept copy of an account, read back                         | every part or nothing: a damaged copy is no copy            | j18  |
 * | J19 | a server that allows fewer calls in one request than a refresh | the later refresh is not sent: the window is read again;    | j19  |
 * |     | needs                                                          | fewer than the first refresh needs: UNREADABLE              |      |
 * | J26 | a text part that is not text (an inline picture, sound, film)  | left out, never a damaged mail                              | j26  |
 * | J27 | one call ID answered twice; a count, order or unread number    | UNREADABLE                                                  | j27  |
 * |     | that is a fraction or below zero                               |                                                             |      |
 * | J28 | an answer larger than the app's mail limit                     | TOO_BIG: try again, then tell the admin                     | j28  |
 * | J29 | an HTML-only mail                                              | turned into plain text here (no web view, nothing loaded),  | j29  |
 * |     |                                                                | scripts and styles dropped                                  |      |
 * | J30 | an attachment's name                                           | cleaned: no folders, no control or direction marks, at most | j30  |
 * |     |                                                                | 120 characters, "Attachment" when nothing is left          |      |
 * | J31 | the folder a list opens on (b74, phase 3)                      | the received mail (`role` inbox); without one the first     | j31  |
 * |     |                                                                | folder; none: no folder                                     |      |
 * | J32 | the mails of one folder                                        | only those the folder holds, newest first                   | j32  |
 * | J33 | an attachment tapped                                           | a picture (png, jpeg, gif, webp), a PDF or plain text / CSV | j33  |
 * |     |                                                                | is shown inside the app; any other kind is listed with its  |      |
 * |     |                                                                | name and size, "cannot show this kind yet"; never to        |      |
 * |     |                                                                | another app                                                 |      |
 * | J34 | an attachment larger than FILE_BYTES                           | not fetched: FILE_TOO_BIG (last guard)                      | j34  |
 * | J36 | a mail still cut after it was opened (R24)                     | "Show the rest" (asked first on mobile data): each text     | j36  |
 * |     |                                                                | part's own file kept in a private folder while shown, read  |      |
 * |     |                                                                | PAGE_CHARS at a time in its charset; HTML from its first    |      |
 * |     |                                                                | HTML_CAP bytes, then HTML_CUT                               |      |
 * | J35 | a fetched attachment whose first bytes are not its kind's      | deleted, never shown: CANNOT_SHOW (b74 review 5)            | j35  |
 * |     | (%PDF-, PNG, FF D8 FF, GIF8, RIFF....WEBP)                     |                                                             |      |
 * | J37 | the folders of an answer, or of a kept copy (also one kept     | by their kind: received, drafts, sent, archive, all others  | j37  |
 * |     | in the older order)                                            | (the person's own, a kind not known here), junk, deleted;   |      |
 * |     |                                                                | then the server's number, then the name                     |      |
 */

/** What one request to the mail address ended with (the app's `HttpTransport.mail`). */
sealed interface MailReply {
    /** [body]: the answer as plain values; null when it was not a JSON object (a page from something in between). */
    data class Answer(val status: Int, val body: Map<String, Any?>?) : MailReply {
        override fun toString() = "Answer($status)" // never the mail itself in a log
    }

    data object NoConnection : MailReply

    /** No whole answer within the read's own time limit (the app ends the connection then). */
    data object Late : MailReply

    /** Refused as not safe ([Reply.Unsafe]); [clock]: only for the certificate's dates. */
    data class Unsafe(val clock: Boolean) : MailReply

    /** J28: more than the app's mail limit; nothing of it is read. */
    data object TooBig : MailReply
}

/** Why mail could not be read. [sentence] is what the person reads; never a code. */
enum class MailTrouble(val sentence: String) {
    NOT_SET_UP("Mail is not set up for this app. Tell the admin."),
    NO_CONNECTION("No connection, so mail could not be read. Try again when you have signal."),
    LATE("No answer in time. Try again."),
    SIGNED_OUT("Your mail sign-in has ended. Sign in to mail again."),
    OTHER_PERSON("This mail sign-in is not yours, so it was not kept. Sign in to mail again with your own mail account."),
    NO_MAILBOX("No mailbox is open to you. Ask the admin."),
    BOX_GONE("This mailbox is no longer open to you. Ask the admin if you still need it."),
    FAILED("Mail is not answering right now. Try again in a few minutes."),
    UNREADABLE("The mail could not be read. Try again later. If it stays, tell the admin."),
    GONE("This mail is no longer there. It may have been moved or deleted."),
    TOO_BIG("Mail sent more than the phone can read in one answer. Try again; if it stays, tell the admin."),
    FILE_TOO_BIG("This file is larger than the phone app may download (over 100 MB)."),
    FILE_NOT_SHOWN(DriveFiles.NOT_SHOWN),
    FILE_DAMAGED("The file arrived damaged. Try again."),
    TEXT_TOO_BIG("The rest of this mail is larger than the phone app may download (over 100 MB)."),
    NO_ROOM("This phone does not have room for the rest of this mail. Free some space, then try again."),
    CANNOT_SHOW(DriveFiles.CANNOT_SHOW),
    NOT_SAFE(UNSAFE),
    CLOCK(CLOCK_WRONG),
}

/** One mailbox the person reaches (a JMAP account; shared mailboxes too). [readOnly]: nothing can be changed there. */
data class MailAccount(val id: String, val name: String, val readOnly: Boolean) {
    override fun toString() = "MailAccount" // never the mailbox's address in a log
}

data class MailSession(
    val username: String,
    val apiUrl: String,
    val downloadUrl: String,
    /** Every account the session lists with mail, the primary one first, then by name. */
    val accounts: List<MailAccount>,
    val state: String,
    val maxCalls: Int,
    val maxObjectsInGet: Int,
) {
    /** Never in a log or a crash report (who, where). */
    override fun toString() = "MailSession(${accounts.size} accounts)"
}

/** A folder of one account. [role] is the mail standard's (`inbox`, `sent`, ...), null for the person's own. */
data class MailFolder(val id: String, val name: String, val role: String?, val sortOrder: Int, val unread: Int) {
    override fun toString() = "MailFolder($unread)" // never the folder's name in a log
}

/** One mail in a list: the list fields only. */
data class MailItem(
    val id: String,
    val mailboxIds: Set<String>,
    val from: List<Person>,
    val subject: String,
    val receivedAt: Instant,
    val seen: Boolean,
    val preview: String,
    val hasAttachment: Boolean,
) {
    /** Never in a log or a crash report (who wrote, what about). */
    override fun toString() = "MailItem"
}

/** What the phone holds of one account: its folders and its newest mail, newest first, and the state they are of. */
data class MailWindow(val account: String, val state: String, val folders: List<MailFolder>, val mails: List<MailItem>) {
    override fun toString() = "MailWindow(${mails.size} mails)" // never the mail itself in a log
}

/** One attachment of an opened mail. Fetched only when tapped. [charset]: a text file's own, when the mail names it. */
data class MailAttachment(val blobId: String, val name: String, val type: String, val size: Long, val charset: String? = null) {
    override fun toString() = "MailAttachment($size bytes)" // never the name in a log
}

/**
 * One text part of an opened mail, in order. [html]: the mail has no plain text, so the app turns this into text.
 * [blobId], [size], [charset]: the part's own file, for "Show the rest" (J36).
 */
data class TextPart(val text: String, val html: Boolean, val blobId: String = "", val size: Long = 0, val charset: String? = null) {
    override fun toString() = "TextPart" // never the text in a log
}

/** An opened mail. [cut]: longer than was asked ("Show the rest", J36). */
data class OpenedMail(
    val id: String,
    val from: List<Person>,
    val to: List<Person>,
    val cc: List<Person>,
    val subject: String,
    val receivedAt: Instant,
    val parts: List<TextPart>,
    val cut: Boolean,
    val attachments: List<MailAttachment>,
) {
    override fun toString() = "OpenedMail" // never the mail itself in a log
}

sealed interface MailResult<out T> {
    /** [sessionChanged]: J14, the session is read again before the next request. */
    data class Got<T>(val value: T, val sessionChanged: Boolean = false) : MailResult<T>

    data class Failed(val why: MailTrouble) : MailResult<Nothing>

    /** J12: the recent window is read again. */
    data object ReadAgain : MailResult<Nothing>
}

object Jmap {
    const val CORE = "urn:ietf:params:jmap:core"
    const val MAIL = "urn:ietf:params:jmap:mail"

    /** The newest mails kept of one account ("recent mail only"). */
    const val WINDOW = 100

    /** A mail's text as first opened; the rest from each text part's own file (J36, "Show the rest"). */
    const val BODY_BYTES = 65_536

    /** J34: the largest attachment (or text part, J36) fetched to be shown on the phone (100 MB; a mail rarely carries more). */
    const val FILE_BYTES = 100_000_000L

    private val TEMPLATE = Regex("[{][A-Za-z]+[}]")

    val FOLDER_FIELDS = listOf("id", "name", "role", "sortOrder", "unreadEmails")
    val LIST_FIELDS = listOf("id", "mailboxIds", "from", "subject", "receivedAt", "keywords", "preview", "hasAttachment")

    /** What a change to a kept mail can be, without reading it again (J10). */
    val CHANGE_FIELDS = listOf("id", "mailboxIds", "keywords")
    val OPEN_FIELDS = listOf("id", "from", "to", "cc", "subject", "receivedAt", "textBody", "bodyValues", "attachments")
    val PART_FIELDS = listOf("partId", "blobId", "type", "name", "size", "charset")

    // ---- The session (J1 to J5) ----

    private fun uri(text: String): URI? = try {
        URI(text)
    } catch (e: java.net.URISyntaxException) {
        null
    }

    /** True for https on exactly [home]'s host and port, without a name before "@". */
    private fun sameHost(address: String, home: URI): Boolean {
        val it = uri(address) ?: return false
        return it.scheme == "https" && it.rawUserInfo == null && !it.host.isNullOrEmpty() && it.rawAuthority == home.rawAuthority // a host the URI can read (never a registry name like a@b@c)
    }

    /** A whole number from [least] up, never a fraction (J27); null: not one. */
    private fun whole(value: Any?, least: Long): Int? {
        val n = value as? Number ?: return null
        val long = n.toLong()
        if (n.toDouble() != long.toDouble() || long !in least..Int.MAX_VALUE) return null
        return long.toInt()
    }

    private fun count(value: Any?): Int? = whole(value, 1)

    /**
     * The session answer of [sessionUrl] (the address from the private build settings), checked. [mailboxes] are the
     * addresses `bootstrap` lists for the person: the mail sign-in must be one of them (J5).
     */
    fun session(answer: Map<String, Any?>?, sessionUrl: String, mailboxes: List<String>): MailResult<MailSession> {
        val bad = MailResult.Failed(MailTrouble.UNREADABLE)
        val home = uri(sessionUrl)?.takeIf { it.scheme == "https" && it.rawUserInfo == null && !it.host.isNullOrEmpty() } ?: return MailResult.Failed(MailTrouble.NOT_SET_UP)
        if (answer == null) return bad
        val capabilities = answer["capabilities"] as? Map<*, *> ?: return bad
        val core = capabilities[CORE] as? Map<*, *> ?: return bad
        val username = answer["username"] as? String ?: return bad
        val api = answer["apiUrl"] as? String ?: return bad
        val download = answer["downloadUrl"] as? String ?: return bad
        val state = answer["state"] as? String ?: return bad
        val accounts = answer["accounts"] as? Map<*, *> ?: return bad
        val primary = (answer["primaryAccounts"] as? Map<*, *> ?: return bad)[MAIL] as? String
        val maxCalls = count(core["maxCallsInRequest"])?.takeIf { it >= 3 } ?: return bad // J19: the first refresh needs 3
        val maxObjects = count(core["maxObjectsInGet"]) ?: return bad
        // The download address is a template ({accountId}, {blobId}, ...): its host is checked with the names filled in.
        if (!sameHost(api, home) || !sameHost(download.replace(TEMPLATE, "x"), home)) return MailResult.Failed(MailTrouble.NOT_SET_UP)
        val found = mutableListOf<MailAccount>()
        for ((id, value) in accounts) {
            val account = value as? Map<*, *> ?: return bad
            val name = account["name"] as? String ?: return bad
            val readOnly = account["isReadOnly"] as? Boolean ?: return bad
            val caps = account["accountCapabilities"] as? Map<*, *> ?: return bad
            if (id !is String || id.isEmpty()) return bad
            if (caps[MAIL] is Map<*, *>) found += MailAccount(id, name, readOnly)
        }
        if (mailboxes.none { it.trim().equals(username.trim(), ignoreCase = true) }) return MailResult.Failed(MailTrouble.OTHER_PERSON)
        if (found.isEmpty()) return MailResult.Failed(MailTrouble.NO_MAILBOX)
        val sorted = found.sortedWith(compareBy<MailAccount> { it.id != primary }.thenBy { it.name.lowercase() })
        return MailResult.Got(MailSession(username, api, download, sorted, state, maxCalls, maxObjects))
    }

    // ---- Requests (J6, J10, J15) ----

    private fun request(vararg calls: List<Any?>): Map<String, Any?> = mapOf("using" to listOf(CORE, MAIL), "methodCalls" to calls.toList())

    private fun ref(call: String, name: String, path: String) = mapOf("resultOf" to call, "name" to name, "path" to path)

    private fun limit(session: MailSession) = minOf(WINDOW, session.maxObjectsInGet)

    /** J6: the first refresh of [account], or J12's reading again. */
    fun refresh(session: MailSession, account: String): Map<String, Any?> = request(
        listOf("Mailbox/get", mapOf("accountId" to account, "ids" to null, "properties" to FOLDER_FIELDS), "f"),
        listOf(
            "Email/query",
            mapOf(
                "accountId" to account, "sort" to listOf(mapOf("property" to "receivedAt", "isAscending" to false)),
                "limit" to limit(session), "calculateTotal" to false,
            ),
            "q",
        ),
        listOf("Email/get", mapOf("accountId" to account, "#ids" to ref("q", "Email/query", "/ids"), "properties" to LIST_FIELDS), "m"),
    )

    /** J10: a later refresh from [kept]; null when the server allows too few calls in one request (J19): read again. */
    fun changes(session: MailSession, kept: MailWindow): Map<String, Any?>? {
        if (session.maxCalls < 4) return null
        val account = kept.account
        return request(
            listOf("Mailbox/get", mapOf("accountId" to account, "ids" to null, "properties" to FOLDER_FIELDS), "f"),
            listOf("Email/changes", mapOf("accountId" to account, "sinceState" to kept.state, "maxChanges" to limit(session)), "c"),
            listOf("Email/get", mapOf("accountId" to account, "#ids" to ref("c", "Email/changes", "/created"), "properties" to LIST_FIELDS), "n"),
            listOf("Email/get", mapOf("accountId" to account, "#ids" to ref("c", "Email/changes", "/updated"), "properties" to CHANGE_FIELDS), "u"),
        )
    }

    /** J15: one mail's text, cut at [BODY_BYTES]. */
    fun open(account: String, mail: String): Map<String, Any?> = request(
        listOf(
            "Email/get",
            mapOf(
                "accountId" to account, "ids" to listOf(mail), "properties" to OPEN_FIELDS, "bodyProperties" to PART_FIELDS,
                "fetchTextBodyValues" to true, "maxBodyValueBytes" to BODY_BYTES,
            ),
            "o",
        ),
    )

    /** J17: where an attachment is fetched; null when the filled-in address is not on the session's own host. */
    fun download(session: MailSession, account: String, attachment: MailAttachment): String? {
        // A value of only dots would walk up the address: "." and ".." are written out as %2E.
        fun enc(value: String) = if (value == "." || value == "..") value.replace(".", "%2E") else URLEncoder.encode(value, "UTF-8").replace("+", "%20")
        val address = session.downloadUrl.replace("{accountId}", enc(account)).replace("{blobId}", enc(attachment.blobId))
            .replace("{name}", enc(attachment.name)).replace("{type}", enc(attachment.type))
        val home = uri(session.apiUrl) ?: return null
        return address.takeIf { sameHost(it, home) && '{' !in it && '}' !in it }
    }

    // ---- Answers (J7 to J9, J11 to J14, J16) ----

    /** The calls' answers by call ID. */
    private class Answers(val byId: Map<String, Pair<String, Map<*, *>>>, val sessionState: String)

    /** A damaged answer: UNREADABLE. */
    private class Damaged : Exception()

    /** [why] null: J12, the window is read again. */
    private class Trouble(val why: MailTrouble?) : Exception()

    /** J13: the answer as a whole. */
    private fun answers(reply: MailReply): Answers {
        if (reply is MailReply.Unsafe) throw Trouble(if (reply.clock) MailTrouble.CLOCK else MailTrouble.NOT_SAFE)
        if (reply is MailReply.Late) throw Trouble(MailTrouble.LATE)
        if (reply is MailReply.TooBig) throw Trouble(MailTrouble.TOO_BIG)
        if (reply !is MailReply.Answer) throw Trouble(MailTrouble.NO_CONNECTION)
        when {
            reply.status == 401 -> throw Trouble(MailTrouble.SIGNED_OUT)
            reply.status == 403 -> throw Trouble(MailTrouble.BOX_GONE)
            reply.status == 429 || reply.status in 500..599 -> throw Trouble(MailTrouble.FAILED)
            reply.status !in 200..299 -> throw Damaged()
        }
        val responses = list(reply.body?.get("methodResponses"))
        val state = text(reply.body?.get("sessionState"))
        val byId = mutableMapOf<String, Pair<String, Map<*, *>>>()
        for (each in responses) {
            val triple = list(each)
            if (triple.size != 3) throw Damaged()
            val args = triple[1] as? Map<*, *> ?: throw Damaged()
            if (byId.put(text(triple[2]), text(triple[0]) to args) != null) throw Damaged() // one call ID answered twice (J27)
        }
        return Answers(byId, state)
    }

    /** The arguments of call [id] answered as [name]; a method error as its trouble (J9). */
    private fun Answers.of(id: String, name: String): Map<*, *> {
        val (got, args) = byId[id] ?: throw Damaged()
        if (got == name) return args
        if (got != "error") throw Damaged()
        throw Trouble(
            when (args["type"]) {
                "accountNotFound", "accountNotSupportedByMethod", "forbidden" -> MailTrouble.BOX_GONE
                "serverFail", "serverUnavailable", "serverPartialFail" -> MailTrouble.FAILED
                "cannotCalculateChanges" -> null
                else -> MailTrouble.UNREADABLE
            },
        )
    }

    /** J13 for an answer that carries no calls (the session): why it is not a good one. */
    fun trouble(reply: MailReply): MailTrouble = try {
        answers(reply)
        MailTrouble.UNREADABLE
    } catch (e: Trouble) {
        e.why ?: MailTrouble.UNREADABLE
    } catch (e: Damaged) {
        MailTrouble.UNREADABLE
    }

    private fun <T> read(reply: MailReply, session: MailSession, body: (Answers) -> T): MailResult<T> = try {
        val answers = answers(reply)
        MailResult.Got(body(answers), sessionChanged = answers.sessionState != session.state)
    } catch (e: Trouble) {
        e.why?.let { MailResult.Failed(it) } ?: MailResult.ReadAgain
    } catch (e: Damaged) {
        MailResult.Failed(MailTrouble.UNREADABLE)
    }

    private fun text(value: Any?): String = value as? String ?: throw Damaged()

    private fun list(value: Any?): List<*> = value as? List<*> ?: throw Damaged()

    private fun people(value: Any?): List<Person> = if (value == null) emptyList() else list(value).map {
        val one = it as? Map<*, *> ?: throw Damaged()
        val address = text(one["email"])
        Person((one["name"] as? String)?.trim().orEmpty().ifEmpty { address }, address)
    }

    private fun time(value: Any?): Instant = try {
        Instant.parse(text(value))
    } catch (e: DateTimeParseException) {
        throw Damaged()
    }

    private fun ids(value: Any?): Set<String> {
        val map = value as? Map<*, *> ?: throw Damaged()
        return map.filterValues { it == true }.keys.map { it as? String ?: throw Damaged() }.toSet()
    }

    private fun folder(value: Any?): MailFolder {
        val it = value as? Map<*, *> ?: throw Damaged()
        return MailFolder(
            text(it["id"]), text(it["name"]), it["role"]?.let(::text), whole(it["sortOrder"], 0) ?: throw Damaged(),
            whole(it["unreadEmails"], 0) ?: throw Damaged(),
        )
    }

    private fun item(value: Any?): MailItem {
        val it = value as? Map<*, *> ?: throw Damaged()
        return MailItem(
            text(it["id"]), ids(it["mailboxIds"]), people(it["from"]), (it["subject"] as? String).orEmpty(), time(it["receivedAt"]),
            "\$seen" in ids(it["keywords"]), (it["preview"] as? String).orEmpty(), it["hasAttachment"] as? Boolean ?: throw Damaged(),
        )
    }

    private fun newestFirst(mails: Collection<MailItem>, session: MailSession?) =
        mails.sortedWith(compareByDescending<MailItem> { it.receivedAt }.thenBy { it.id }).take(session?.let(::limit) ?: WINDOW)

    /** J37: the folders' order by the server's `role`, never by the name shown; null: the person's own and any role not named here. */
    private val ROLE_ORDER = listOf("inbox", "drafts", "sent", "archive", null, "junk", "trash")

    /** J37: the folders in [value], in their fixed order. */
    private fun inOrder(value: Any?): List<MailFolder> = list(value).map(::folder).sortedWith(
        compareBy({ ROLE_ORDER.indexOf(it.role?.takeIf { role -> role in ROLE_ORDER }) }, { it.sortOrder }, { it.name.lowercase() }),
    )

    private fun folders(answers: Answers) = inOrder(answers.of("f", "Mailbox/get")["list"])

    /** J7, J8: the answer of [refresh]. */
    fun window(reply: MailReply, session: MailSession, account: String): MailResult<MailWindow> = read(reply, session) { answers ->
        answers.of("q", "Email/query") // its own error first: the next call's would only say the reference failed
        val got = answers.of("m", "Email/get")
        MailWindow(account, text(got["state"]), folders(answers), newestFirst(list(got["list"]).map(::item), session))
    }

    /** J11, J12: the answer of [changes], applied to [kept]. */
    fun applyChanges(reply: MailReply, session: MailSession, kept: MailWindow): MailResult<MailWindow> = read(reply, session) { answers ->
        val folders = folders(answers)
        val changes = answers.of("c", "Email/changes")
        if (changes["hasMoreChanges"] != false) throw Trouble(null)
        val newState = text(changes["newState"])
        val gone = list(changes["destroyed"]).map(::text).toSet()
        val made = list(answers.of("n", "Email/get")["list"]).map(::item)
        val changed = list(answers.of("u", "Email/get")["list"]).associate {
            val one = it as? Map<*, *> ?: throw Damaged()
            text(one["id"]) to (ids(one["mailboxIds"]) to ("\$seen" in ids(one["keywords"])))
        }
        val mails = (kept.mails.filter { it.id !in gone }.map { mail ->
            changed[mail.id]?.let { (boxes, seen) -> mail.copy(mailboxIds = boxes, seen = seen) } ?: mail
        }.associateBy { it.id } + made.filter { it.id !in gone }.associateBy { it.id }).values
        MailWindow(kept.account, newState, folders, newestFirst(mails, session))
    }

    /** J16: the answer of [open]. */
    fun opened(reply: MailReply, session: MailSession): MailResult<OpenedMail> = read(reply, session) { answers ->
        val got = answers.of("o", "Email/get")
        val mail = list(got["list"]).firstOrNull() as? Map<*, *> ?: throw Trouble(MailTrouble.GONE)
        val values = mail["bodyValues"] as? Map<*, *> ?: throw Damaged()
        var cut = false
        val parts = list(mail["textBody"]).mapNotNull { part ->
            val p = part as? Map<*, *> ?: throw Damaged()
            val type = text(p["type"]).lowercase()
            if (!type.startsWith("text/")) return@mapNotNull null // J26: an inline picture, sound or film has no text
            val value = values[text(p["partId"])] as? Map<*, *> ?: throw Damaged()
            if (value["isTruncated"] == true) cut = true
            val html = type == "text/html"
            TextPart(
                if (html) plainText(text(value["value"])) else text(value["value"]), html, text(p["blobId"]), whole(p["size"], 0)?.toLong() ?: throw Damaged(),
                p["charset"] as? String,
            )
        }
        val attachments = list(mail["attachments"]).map { part ->
            val p = part as? Map<*, *> ?: throw Damaged()
            MailAttachment(text(p["blobId"]), fileName(p["name"] as? String), text(p["type"]), whole(p["size"], 0)?.toLong() ?: throw Damaged(), p["charset"] as? String)
        }
        OpenedMail(text(mail["id"]), people(mail["from"]), people(mail["to"]), people(mail["cc"]), (mail["subject"] as? String).orEmpty(), time(mail["receivedAt"]), parts, cut, attachments)
    }

    private val SKIPPED = setOf("script", "style", "head")
    private val BREAKS = setOf("br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "table")
    private val ENTITY = Regex("&(#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[a-zA-Z]{2,8});")
    private val NAMED = mapOf("amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to " ")
    private val SPACES = Regex("[ \t ]+")
    private val BLANKS = Regex("\n{3,}")

    /** The tags gone in one forward pass (indexOf only, never a backtracking pattern): anything unclosed ends the text. */
    private fun withoutTags(html: String): String {
        val out = StringBuilder(minOf(html.length, 1 shl 16))
        var i = 0
        while (i < html.length) {
            val lt = html.indexOf('<', i)
            if (lt < 0) {
                out.append(html, i, html.length)
                break
            }
            out.append(html, i, lt)
            if (html.startsWith("<!--", lt)) {
                val end = html.indexOf("-->", lt + 4)
                if (end < 0) break
                i = end + 3
                continue
            }
            val gt = html.indexOf('>', lt + 1)
            if (gt < 0) break
            val closing = html.getOrNull(lt + 1) == '/'
            var n = lt + if (closing) 2 else 1
            while (n < gt && html[n].isLetterOrDigit()) n++
            val name = html.substring(lt + if (closing) 2 else 1, n).lowercase()
            i = gt + 1
            if (name in BREAKS) out.append('\n')
            if (!closing && name in SKIPPED) {
                val end = html.indexOf("</$name", i, ignoreCase = true)
                if (end < 0) break
                val after = html.indexOf('>', end)
                if (after < 0) break
                i = after + 1
            }
        }
        return out.toString()
    }

    /**
     * J29: an HTML-only mail as plain text, here and not in a web view: nothing it names is ever loaded. Scripts,
     * styles and notes go; line breaks stay; the common character names are written out.
     */
    fun plainText(html: String): String {
        val text = withoutTags(html).replace(ENTITY) { m ->
            val name = m.groupValues[1]
            val code = when {
                name.startsWith("#x", ignoreCase = true) -> name.substring(2).toIntOrNull(16)
                name.startsWith("#") -> name.substring(1).toIntOrNull()
                else -> null
            }
            when {
                code != null -> if (Character.isValidCodePoint(code) && code >= 32) String(Character.toChars(code)) else ""
                else -> NAMED[name.lowercase()] ?: m.value
            }
        }
        return text.lines().joinToString("\n") { it.replace(SPACES, " ").trim() }.replace(BLANKS, "\n\n").trim()
    }

    /** J30: an attachment's name fit to show and to save: no folders, no control or direction marks, not too long. */
    fun fileName(name: String?): String {
        val clean = name.orEmpty().substringAfterLast('/').substringAfterLast('\\')
            .filterNot { Character.isISOControl(it) || Character.getType(it) == Character.FORMAT.toInt() }.trim().trim('.').trim()
        return clean.take(120).ifEmpty { "Attachment" }
    }

    // ---- The screens (J31 to J34) ----

    /** J31: the folder a list opens on: the received mail, else the first; null when the account has none. */
    fun firstFolder(window: MailWindow): MailFolder? = window.folders.firstOrNull { it.role == "inbox" } ?: window.folders.firstOrNull()

    /** J32: the mails [folder] holds, newest first (the window is). */
    fun inFolder(window: MailWindow, folder: String): List<MailItem> = window.mails.filter { folder in it.mailboxIds }

    private val PICTURES = setOf("image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp")
    private val PICTURE_ENDINGS = setOf("png", "jpg", "jpeg", "gif", "webp")

    /**
     * J33: how a tapped attachment opens: inside the app (a picture, a PDF) or not on the phone at all. A mail's file
     * is never handed to another app (it may come from anyone); the kind it says and its name's ending must agree.
     */
    fun view(attachment: MailAttachment): DriveView {
        val type = attachment.type.trim().lowercase(java.util.Locale.ENGLISH)
        val ending = attachment.name.substringAfterLast('.', "").lowercase(java.util.Locale.ENGLISH)
        return when {
            type in PICTURES && ending in PICTURE_ENDINGS -> DriveView.PICTURE
            type == "application/pdf" && ending == "pdf" -> DriveView.PDF
            DriveFiles.isText(type, attachment.name) -> DriveView.TEXT
            else -> DriveView.NOT_SHOWN
        }
    }

    private fun starts(head: ByteArray, at: Int, vararg bytes: Int) = head.size >= at + bytes.size && bytes.indices.all { head[at + it] == bytes[it].toByte() }

    /** J35: the file's first bytes are those of the kind [view] shows ([head]: at least its first 12 bytes). */
    fun looksLike(view: DriveView, head: ByteArray): Boolean = when (view) {
        DriveView.PDF -> starts(head, 0, 0x25, 0x50, 0x44, 0x46, 0x2D) // %PDF-
        DriveView.PICTURE -> starts(head, 0, 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A) || starts(head, 0, 0xFF, 0xD8, 0xFF) ||
            starts(head, 0, 0x47, 0x49, 0x46, 0x38) || (starts(head, 0, 0x52, 0x49, 0x46, 0x46) && starts(head, 8, 0x57, 0x45, 0x42, 0x50))
        DriveView.TEXT -> DriveFiles.looksLikeText(head)
        else -> false
    }

    /** J33, J34: why an attachment is not fetched; null: it may be. */
    fun notFetched(attachment: MailAttachment): MailTrouble? = when {
        view(attachment) == DriveView.NOT_SHOWN -> MailTrouble.FILE_NOT_SHOWN
        attachment.size > FILE_BYTES -> MailTrouble.FILE_TOO_BIG
        else -> null
    }

    /** J36: a text part's own file, fetched like an attachment (its size the part's, decoded). */
    fun textFile(part: TextPart): MailAttachment = MailAttachment(part.blobId, "text", if (part.html) "text/html" else "text/plain", part.size)

    /** J36: a text's charset by its name; none, unknown or badly written: UTF-8 (the text still shows, perhaps with odd letters). */
    fun charset(name: String?): java.nio.charset.Charset = try {
        name?.trim()?.takeIf { it.isNotEmpty() }?.let { java.nio.charset.Charset.forName(it) } ?: Charsets.UTF_8
    } catch (e: IllegalArgumentException) {
        Charsets.UTF_8
    }

    /**
     * J36: an HTML part is made plain text from at most its first [HTML_CAP] bytes (the whole HTML must be in memory to
     * drop its tags); a longer one says [HTML_CUT] after them. A plain text part is read a page at a time from its file.
     */
    const val HTML_CAP = 2_000_000
    const val HTML_CUT = "This mail's formatted text is longer than the phone shows as plain text. Its first 2 MB are shown above."

    fun htmlText(bytes: ByteArray, charset: String?): String = plainText(String(bytes, charset(charset)))

    /** J36: what "Show the rest" downloads: the parts' own files together (asked first on mobile data, DF19). */
    fun restBytes(parts: List<TextPart>): Long = parts.filter { it.blobId.isNotEmpty() }.sumOf { it.size }

    /** Whether Try again can help after [why]; never for a limit or an answer that cannot be read. */
    fun againHelps(why: MailTrouble): Boolean = why in setOf(MailTrouble.NO_CONNECTION, MailTrouble.LATE, MailTrouble.FAILED, MailTrouble.FILE_DAMAGED, MailTrouble.NO_ROOM)

    // ---- The kept copy (J18) ----

    /** [window] as plain values in the mail standard's own shape, for the app to seal as JSON. */
    fun keep(window: MailWindow): Map<String, Any?> = mapOf(
        "account" to window.account, "state" to window.state,
        "folders" to window.folders.map { mapOf("id" to it.id, "name" to it.name, "role" to it.role, "sortOrder" to it.sortOrder, "unreadEmails" to it.unread) },
        "mails" to window.mails.map { m ->
            mapOf(
                "id" to m.id, "mailboxIds" to m.mailboxIds.associateWith { true }, "from" to m.from.map { mapOf("name" to it.name, "email" to it.address) },
                "subject" to m.subject, "receivedAt" to m.receivedAt.toString(), "keywords" to if (m.seen) mapOf("\$seen" to true) else emptyMap<String, Boolean>(),
                "preview" to m.preview, "hasAttachment" to m.hasAttachment,
            )
        },
    )

    /** What [keep] wrote, every part or nothing. */
    fun kept(plain: Map<String, Any?>?): MailWindow? = try {
        plain?.let { MailWindow(text(it["account"]), text(it["state"]), inOrder(it["folders"]), newestFirst(list(it["mails"]).map(::item), null)) }
    } catch (e: Damaged) {
        null
    }
}

/*
 * The mail sign-in (plan, #226 77004937 and 12.ad; the owner's ML-2): a second sign-in, through the webmail's own public
 * client at the sign-in service, walked inside the app (P392), PKCE S256, back on the https return `/mail-signed-in`
 * of the ERP's host, which is read and never opened; scopes `openid email profile offline_access office_mail`. Its pair is kept sealed, renewed one at a
 * time (access 5 minutes, renewal 30 days and replaced in its last 7: the new renewal is stored before the new access is
 * used). The sign-in host, the client and the JMAP address are private build values.
 *
 * | #   | Way in or out                                                  | What happens                                               | Test |
 * |-----|----------------------------------------------------------------|------------------------------------------------------------|------|
 * | J20 | where Mail stands                                              | no `mail` module or no mailbox: no Mail place; locked:     | j20  |
 * |     |                                                                | nothing; past the offline hours: nothing kept shown; a     |      |
 * |     |                                                                | build without the mail values: NOT_SET_UP; no pair: Sign   |      |
 * |     |                                                                | in to mail (again, after an ending)                        |      |
 * | J21 | the sign-in address                                            | https at the sign-in host, the webmail's client, `code`,   | j21  |
 * |     |                                                                | S256, the scopes, a state, the return; never the verifier  |      |
 * | J22 | a return: wrong or replayed state, another host or path, a     | refused with the mail sentence; nothing is sent            | j22  |
 * |     | name twice, no code, too late, the page's own problem          |                                                            |      |
 * | J23 | the code exchanged, the pair renewed, revoked                  | forms with the client only, never a secret; the exchange   | j23  |
 * |     |                                                                | sends the verifier and the same return                     |      |
 * | J24 | the token answer                                               | a pair; a sign-in's 4xx or no bearer pair: refused; no new | j24  |
 * |     |                                                                | renewal sent: the old one. A renewal ends mail only on     |      |
 * |     |                                                                | `invalid_grant`; anything else keeps the pair (P392)       |      |
 * | J25 | the access about to run out (by the clock), or a 401           | renewed first, once                                        | j25  |
 */

/** The mail sign-in's public values, set privately when the app is built. [signIn]: `https://<sign-in host>`. */
data class MailSignInConfig(val signIn: String, val clientId: String, val linkHost: String, val linkPath: String, val session: String) {
    private fun https(address: String, path: Boolean) = try {
        val uri = URI(address)
        uri.scheme == "https" && uri.rawUserInfo == null && !uri.host.isNullOrEmpty() && uri.rawQuery == null && uri.rawFragment == null &&
            (path || uri.rawPath.isNullOrEmpty())
    } catch (e: java.net.URISyntaxException) {
        false
    }

    val ready: Boolean get() = https(signIn, path = false) && clientId.isNotEmpty() && linkHost.isNotEmpty() && linkPath.startsWith("/") && https(session, path = true)

    /** The same return rules as the ERP's own sign-in ([SignIn.checkReturn]), on the mail return's path. */
    val asSignIn: SignInConfig get() = SignInConfig(signIn, clientId, linkHost, linkPath)
}

/** Where Mail stands on this phone; [sentence] is what the Mail place says (null: nothing, or the place itself). */
enum class MailGate(val sentence: String?) {
    NO_PLACE(null),
    LOCKED(null),
    OFFLINE_TOO_LONG("The app was without a connection for too long, so mail is hidden. Connect, then try again."),
    NOT_SET_UP(MailTrouble.NOT_SET_UP.sentence),
    ENDED(MailTrouble.SIGNED_OUT.sentence),
    SIGN_IN(null),
    RUN(null),
}

/** Why a mail sign-in did not finish. [sentence] is what the person reads; the rest of the app is untouched. */
enum class MailSignInFailure(val sentence: String) {
    NOT_EXPECTED("No mail sign-in was in progress on this phone, so that link was not used."),
    LOCKED("Unlock the app, then sign in to mail again."),
    WRONG_LINK("That link did not belong to the mail sign-in this phone started, so it was not used. Sign in to mail again."),
    TOO_LATE("Signing in to mail took longer than 10 minutes, so it was stopped. Sign in to mail again."),
    NOT_OPENED("Mail could not be opened. Tap Sign in to mail to try again."),
    PAGE_PROBLEM("The mail sign-in page reported a problem. Sign in to mail again."),
    REFUSED("The mail sign-in was not accepted. Sign in to mail again."),
    NO_CONNECTION("No connection, so the mail sign-in could not be finished. Sign in to mail again when you have signal."),
    FAILED("The mail sign-in is not answering right now. Sign in to mail again in a few minutes."),
    NOT_SAFE(UNSAFE),
    CLOCK(CLOCK_WRONG),
}

object MailSignIn {
    const val SCOPE = "openid email profile offline_access office_mail"

    /** The sign-in service's own addresses (its OAuth provider, the same for every client). */
    const val AUTHORISE = "/application/o/authorize/"
    const val TOKEN = "/application/o/token/"
    const val REVOKE = "/application/o/revoke/"

    fun gate(modules: List<String>, hasMailbox: Boolean, open: Boolean, offlineDue: Boolean, ready: Boolean, signedIn: Boolean, ended: Boolean): MailGate = when {
        "mail" !in modules || !hasMailbox -> MailGate.NO_PLACE
        !open -> MailGate.LOCKED
        offlineDue -> MailGate.OFFLINE_TOO_LONG
        !ready -> MailGate.NOT_SET_UP
        signedIn -> MailGate.RUN
        ended -> MailGate.ENDED
        else -> MailGate.SIGN_IN
    }

    /** J21: the address the app walks to; null for a build without the mail values. */
    fun authorise(config: MailSignInConfig, state: String, verifier: String): String? {
        if (!config.ready) return null
        return config.signIn + AUTHORISE + "?" + SignIn.form(
            linkedMapOf(
                "client_id" to config.clientId, "redirect_uri" to config.asSignIn.returnAddress, "response_type" to "code", "scope" to SCOPE,
                "state" to state, "code_challenge" to SignIn.challenge(verifier), "code_challenge_method" to "S256",
            ),
        )
    }

    /** J22: the return of the mail sign-in this phone started: its code, or why not. */
    fun checkReturn(config: MailSignInConfig, expectedState: String?, startedAt: Long, now: Long, link: String): Pair<String?, MailSignInFailure?> =
        when (val got = SignIn.checkReturn(config.asSignIn, expectedState, startedAt, now, link)) {
            is Returned.Code -> got.code to null
            is Returned.Refused -> null to when (got.why) {
                SignInFailure.NOT_EXPECTED -> MailSignInFailure.NOT_EXPECTED
                SignInFailure.TOO_LATE -> MailSignInFailure.TOO_LATE
                SignInFailure.NOT_FINISHED -> MailSignInFailure.NOT_OPENED
                SignInFailure.PAGE_PROBLEM -> MailSignInFailure.PAGE_PROBLEM
                else -> MailSignInFailure.WRONG_LINK
            }
        }

    /** J23. */
    fun exchangeForm(config: MailSignInConfig, code: String, verifier: String) = SignIn.exchangeForm(config.asSignIn, code, verifier)

    fun renewForm(config: MailSignInConfig, refresh: String) = SignIn.renewForm(config.asSignIn, refresh)

    fun revokeForm(config: MailSignInConfig, token: String) = linkedMapOf("token" to token, "client_id" to config.clientId)

    /**
     * P392: the sign-in service's clear "no" to a renewal, the only answer to one that ends mail: `invalid_grant`. A page,
     * a 403, a 429, a failure or any other refusal keeps the pair.
     */
    fun renewalRefused(reply: Reply): Boolean = reply is Reply.Answer && (reply.status == 400 || reply.status == 401) && reply.fields["error"] == "invalid_grant"

    /** J24: the first sentence for a sign-in the token answer did not complete. */
    fun failure(answer: TokenAnswer): MailSignInFailure? = when (answer) {
        is TokenAnswer.Got -> null
        TokenAnswer.Refused, is TokenAnswer.Ended -> MailSignInFailure.REFUSED
        is TokenAnswer.NoAnswer -> when {
            answer.unsafe != null -> if (answer.unsafe.clock) MailSignInFailure.CLOCK else MailSignInFailure.NOT_SAFE
            answer.failed -> MailSignInFailure.FAILED
            else -> MailSignInFailure.NO_CONNECTION
        }
    }
}
