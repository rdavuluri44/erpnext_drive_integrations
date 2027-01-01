package com.example.erp.core

import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Jmap.kt. Made-up hosts and mailboxes only. */
class JmapTest {
    private val host = "mail.example.com"
    private val other = "other.example.com"
    private val home = "https://$host/.well-known/jmap"
    private val me = "office@example.com"

    private fun sessionAnswer(change: MutableMap<String, Any?>.() -> Unit = {}): Map<String, Any?> = mutableMapOf<String, Any?>(
        "capabilities" to mapOf(Jmap.CORE to mapOf("maxCallsInRequest" to 16, "maxObjectsInGet" to 500), Jmap.MAIL to emptyMap<String, Any>()),
        "accounts" to mapOf(
            "b" to mapOf("name" to "accounts@example.com", "isReadOnly" to true, "accountCapabilities" to mapOf(Jmap.MAIL to emptyMap<String, Any>())),
            "a" to mapOf("name" to me, "isReadOnly" to false, "accountCapabilities" to mapOf(Jmap.MAIL to emptyMap<String, Any>())),
            "c" to mapOf("name" to "calendar", "isReadOnly" to false, "accountCapabilities" to mapOf("urn:ietf:params:jmap:calendars" to emptyMap<String, Any>())),
        ),
        "primaryAccounts" to mapOf(Jmap.MAIL to "a"),
        "username" to me,
        "apiUrl" to "https://$host/jmap/",
        "downloadUrl" to "https://$host/jmap/download/{accountId}/{blobId}/{name}?accept={type}",
        "state" to "s1",
    ).apply(change)

    private val session = (Jmap.session(sessionAnswer(), home, listOf(me)) as MailResult.Got).value

    private fun ok(vararg calls: List<Any?>, state: String = "s1") = MailReply.Answer(200, mapOf("methodResponses" to calls.toList(), "sessionState" to state))

    private fun folderOf(id: String, name: String, role: String?, order: Int, unread: Int) =
        mapOf("id" to id, "name" to name, "role" to role, "sortOrder" to order, "unreadEmails" to unread)

    private val folders = listOf("Mailbox/get", mapOf("state" to "fs", "list" to listOf(folderOf("i", "Inbox", "inbox", 1, 2), folderOf("s", "Sent", "sent", 2, 0))), "f")

    private fun mailOf(id: String, at: String, seen: Boolean = false, box: String = "i") = mapOf(
        "id" to id, "mailboxIds" to mapOf(box to true), "from" to listOf(mapOf("name" to "Site office", "email" to "site@example.com")),
        "subject" to "Pour checklist", "receivedAt" to at, "keywords" to if (seen) mapOf("\$seen" to true) else emptyMap(),
        "preview" to "Please check.", "hasAttachment" to false,
    )

    private fun firstAnswer(vararg mails: Map<String, Any?>) = ok(
        folders,
        listOf("Email/query", mapOf("ids" to mails.map { it["id"] }), "q"),
        listOf("Email/get", mapOf("state" to "e1", "list" to mails.toList()), "m"),
    )

    private val kept = (Jmap.window(firstAnswer(mailOf("m1", "2026-12-08T09:00:00Z"), mailOf("m2", "2026-12-08T10:00:00Z")), session, "a") as MailResult.Got).value

    private fun failed(result: MailResult<*>) = (result as MailResult.Failed).why

    @Suppress("UNCHECKED_CAST")
    private fun calls(request: Map<String, Any?>) = request["methodCalls"] as List<List<Any?>>

    @Suppress("UNCHECKED_CAST")
    private fun args(call: List<Any?>) = call[1] as Map<String, Any?>

    @Test
    fun j01AGoodSession() {
        assertEquals("https://$host/jmap/", session.apiUrl)
        assertEquals(listOf("a", "b"), session.accounts.map { it.id }) // the primary first; the calendar-only account left out
        assertTrue(session.accounts[1].readOnly)
        assertEquals(16, session.maxCalls)
        assertEquals(500, session.maxObjectsInGet)
    }

    @Test
    fun j02ANameBeforeTheAtIsRefusedByItsOwnCheck() {
        // The session address itself with a name before "@": refused before anything is compared.
        assertEquals(MailTrouble.NOT_SET_UP, failed(Jmap.session(sessionAnswer(), "https://$me@$host/.well-known/jmap", listOf(me))))
        val withName = session.copy(apiUrl = "https://$me@$host/jmap/")
        assertNull(Jmap.download(withName.copy(downloadUrl = "https://$me@$host/d/{blobId}"), "a", MailAttachment("b", "n", "t/t", 1)))
    }

    @Test
    fun j02AddressesOffTheSessionsHost() {
        for (bad in listOf("https://$other/jmap/", "http://$host/jmap/", "https://$host:8443/jmap/", "https://$me@$host/jmap/", "/jmap/")) {
            assertEquals(bad, MailTrouble.NOT_SET_UP, failed(Jmap.session(sessionAnswer { this["apiUrl"] = bad }, home, listOf(me))))
            assertEquals(bad, MailTrouble.NOT_SET_UP, failed(Jmap.session(sessionAnswer { this["downloadUrl"] = bad }, home, listOf(me))))
        }
        assertEquals(MailTrouble.NOT_SET_UP, failed(Jmap.session(sessionAnswer(), "http://$host/.well-known/jmap", listOf(me))))
        assertEquals(MailTrouble.NOT_SET_UP, failed(Jmap.session(sessionAnswer(), "", listOf(me))))
    }

    @Test
    fun j03NoAccountWithMail() {
        val none = sessionAnswer { this["accounts"] = mapOf("c" to mapOf("name" to "calendar", "isReadOnly" to false, "accountCapabilities" to emptyMap<String, Any>())) }
        assertEquals(MailTrouble.NO_MAILBOX, failed(Jmap.session(none, home, listOf(me))))
    }

    @Test
    fun j04ADamagedSession() {
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.session(null, home, listOf(me))))
        for (field in listOf("capabilities", "accounts", "primaryAccounts", "username", "apiUrl", "downloadUrl", "state")) {
            assertEquals(field, MailTrouble.UNREADABLE, failed(Jmap.session(sessionAnswer { remove(field) }, home, listOf(me))))
            assertEquals(field, MailTrouble.UNREADABLE, failed(Jmap.session(sessionAnswer { this[field] = 7 }, home, listOf(me))))
        }
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.session(sessionAnswer { this["capabilities"] = mapOf(Jmap.CORE to mapOf("maxCallsInRequest" to 0, "maxObjectsInGet" to 5)) }, home, listOf(me))))
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.session(sessionAnswer { this["accounts"] = mapOf("a" to mapOf("name" to me)) }, home, listOf(me))))
    }

    @Test
    fun j05AMailSignInThatIsNotThePersons() {
        assertEquals(MailTrouble.OTHER_PERSON, failed(Jmap.session(sessionAnswer(), home, listOf("someone@example.com"))))
        assertEquals(MailTrouble.OTHER_PERSON, failed(Jmap.session(sessionAnswer(), home, emptyList())))
        assertTrue(Jmap.session(sessionAnswer(), home, listOf(" OFFICE@example.com ")) is MailResult.Got)
    }

    @Test
    fun j06TheFirstRefreshIsOneRequest() {
        val request = Jmap.refresh(session, "a")
        assertEquals(listOf(Jmap.CORE, Jmap.MAIL), request["using"])
        val calls = calls(request)
        assertEquals(listOf("Mailbox/get", "Email/query", "Email/get"), calls.map { it[0] })
        assertEquals(Jmap.FOLDER_FIELDS, args(calls[0])["properties"])
        val query = args(calls[1])
        assertEquals(false, query["calculateTotal"])
        assertEquals(Jmap.WINDOW, query["limit"])
        assertEquals(listOf(mapOf("property" to "receivedAt", "isAscending" to false)), query["sort"])
        val get = args(calls[2])
        assertEquals(mapOf("resultOf" to "q", "name" to "Email/query", "path" to "/ids"), get["#ids"])
        assertEquals(Jmap.LIST_FIELDS, get["properties"])
        assertFalse("never the text in a list", Jmap.LIST_FIELDS.any { it in setOf("bodyValues", "textBody", "htmlBody", "attachments") })
        assertTrue(calls.all { args(it)["accountId"] == "a" && it.size == 3 })
        // The server's own limit wins when it is smaller.
        assertEquals(20, args(calls(Jmap.refresh(session.copy(maxObjectsInGet = 20), "a"))[1])["limit"])
    }

    @Test
    fun j07ItsAnswer() {
        assertEquals("e1", kept.state)
        assertEquals(listOf("m2", "m1"), kept.mails.map { it.id }) // newest first
        assertEquals(listOf("inbox", "sent"), kept.folders.map { it.role })
        assertEquals(2, kept.folders[0].unread)
        val m = kept.mails[0]
        assertEquals(Instant.parse("2026-12-08T10:00:00Z"), m.receivedAt)
        assertEquals(listOf(Person("Site office", "site@example.com")), m.from)
        assertEquals(setOf("i"), m.mailboxIds)
        assertFalse(m.seen)
        assertEquals("Please check.", m.preview)
    }

    @Test
    fun j08OneDamagedThingSpoilsTheWholeAnswer() {
        val good = mailOf("m1", "2026-12-08T09:00:00Z")
        for (bad in listOf(good - "id", good + ("receivedAt" to "yesterday"), good + ("hasAttachment" to "no"), good + ("mailboxIds" to listOf("i")), good + ("from" to listOf(mapOf("name" to "x"))))) {
            assertEquals(MailTrouble.UNREADABLE, failed(Jmap.window(firstAnswer(good, bad), session, "a")))
        }
        val brokenFolder = ok(listOf("Mailbox/get", mapOf("list" to listOf(mapOf("id" to "i"))), "f"), listOf("Email/query", emptyMap<String, Any>(), "q"), listOf("Email/get", mapOf("state" to "e1", "list" to emptyList<Any>()), "m"))
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.window(brokenFolder, session, "a")))
        // A mail without a subject or a sender is a mail, not damage.
        assertTrue(Jmap.window(firstAnswer(good - "subject" - "from"), session, "a") is MailResult.Got)
    }

    @Test
    fun j09AMethodError() {
        fun error(type: String) = ok(folders, listOf("error", mapOf("type" to type), "q"), listOf("error", mapOf("type" to "invalidResultReference"), "m"))
        assertEquals(MailTrouble.BOX_GONE, failed(Jmap.window(error("accountNotFound"), session, "a")))
        assertEquals(MailTrouble.BOX_GONE, failed(Jmap.window(error("forbidden"), session, "a")))
        assertEquals(MailTrouble.FAILED, failed(Jmap.window(error("serverUnavailable"), session, "a")))
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.window(error("unsupportedSort"), session, "a")))
    }

    @Test
    fun j10ALaterRefreshAsksOnlyForChanges() {
        val calls = calls(Jmap.changes(session, kept)!!)
        assertEquals(listOf("Mailbox/get", "Email/changes", "Email/get", "Email/get"), calls.map { it[0] })
        assertEquals("e1", args(calls[1])["sinceState"])
        assertEquals(Jmap.WINDOW, args(calls[1])["maxChanges"])
        assertEquals(mapOf("resultOf" to "c", "name" to "Email/changes", "path" to "/created"), args(calls[2])["#ids"])
        assertEquals(Jmap.LIST_FIELDS, args(calls[2])["properties"])
        assertEquals(mapOf("resultOf" to "c", "name" to "Email/changes", "path" to "/updated"), args(calls[3])["#ids"])
        assertEquals(listOf("id", "mailboxIds", "keywords"), args(calls[3])["properties"])
    }

    private fun changesAnswer(created: List<Map<String, Any?>>, updated: List<Map<String, Any?>>, destroyed: List<String>, more: Boolean = false) = ok(
        folders,
        listOf("Email/changes", mapOf("oldState" to "e1", "newState" to "e2", "hasMoreChanges" to more, "created" to created.map { it["id"] }, "updated" to updated.map { it["id"] }, "destroyed" to destroyed), "c"),
        listOf("Email/get", mapOf("state" to "e2", "list" to created), "n"),
        listOf("Email/get", mapOf("state" to "e2", "list" to updated.map { mapOf("id" to it["id"], "mailboxIds" to it["mailboxIds"], "keywords" to it["keywords"]) }), "u"),
    )

    @Test
    fun j11ChangesApplied() {
        val answer = changesAnswer(
            created = listOf(mailOf("m3", "2026-12-08T11:00:00Z")),
            updated = listOf(mailOf("m1", "2026-12-08T09:00:00Z", seen = true, box = "s"), mailOf("other", "2026-01-01T00:00:00Z")),
            destroyed = listOf("m2"),
        )
        val after = (Jmap.applyChanges(answer, session, kept) as MailResult.Got).value
        assertEquals("e2", after.state)
        assertEquals(listOf("m3", "m1"), after.mails.map { it.id })
        assertTrue(after.mails[1].seen)
        assertEquals(setOf("s"), after.mails[1].mailboxIds)
        // Still only the newest of the window.
        val small = session.copy(maxObjectsInGet = 1)
        assertEquals(listOf("m3"), (Jmap.applyChanges(answer, small, kept) as MailResult.Got).value.mails.map { it.id })
    }

    @Test
    fun j12ChangesThatCannotBeToldReadTheWindowAgain() {
        val cannot = ok(folders, listOf("error", mapOf("type" to "cannotCalculateChanges"), "c"), listOf("error", mapOf("type" to "invalidResultReference"), "n"), listOf("error", mapOf("type" to "invalidResultReference"), "u"))
        assertEquals(MailResult.ReadAgain, Jmap.applyChanges(cannot, session, kept))
        assertEquals(MailResult.ReadAgain, Jmap.applyChanges(changesAnswer(emptyList(), emptyList(), emptyList(), more = true), session, kept))
    }

    @Test
    fun j13TheAnswerAsAWhole() {
        val cases = mapOf(
            MailReply.NoConnection to MailTrouble.NO_CONNECTION,
            MailReply.Late to MailTrouble.LATE,
            MailReply.Answer(401, null) to MailTrouble.SIGNED_OUT,
            MailReply.Answer(403, null) to MailTrouble.BOX_GONE,
            MailReply.Answer(429, null) to MailTrouble.FAILED,
            MailReply.Answer(503, null) to MailTrouble.FAILED,
            MailReply.Answer(200, null) to MailTrouble.UNREADABLE, // a page
            MailReply.Answer(400, mapOf("type" to "urn:ietf:params:jmap:error:limit")) to MailTrouble.UNREADABLE,
            MailReply.Answer(200, mapOf("methodResponses" to listOf(listOf("Email/get")), "sessionState" to "s1")) to MailTrouble.UNREADABLE,
            MailReply.Answer(200, mapOf("methodResponses" to emptyList<Any>())) to MailTrouble.UNREADABLE,
            MailReply.Unsafe(clock = false) to MailTrouble.NOT_SAFE,
            MailReply.Unsafe(clock = true) to MailTrouble.CLOCK,
        )
        for ((reply, why) in cases) assertEquals(reply.toString(), why, failed(Jmap.window(reply, session, "a")))
        // The same for the session's own answer.
        for ((reply, why) in cases) assertEquals(reply.toString(), why, Jmap.trouble(reply))
        assertEquals(UNSAFE, MailTrouble.NOT_SAFE.sentence)
    }

    @Test
    fun j14ANewSessionState() {
        val same = Jmap.window(firstAnswer(mailOf("m1", "2026-12-08T09:00:00Z")), session, "a") as MailResult.Got
        assertFalse(same.sessionChanged)
        val answer = ok(folders, listOf("Email/query", emptyMap<String, Any>(), "q"), listOf("Email/get", mapOf("state" to "e1", "list" to emptyList<Any>()), "m"), state = "s2")
        assertTrue((Jmap.window(answer, session, "a") as MailResult.Got).sessionChanged)
    }

    @Test
    fun j15OpeningAMail() {
        val call = calls(Jmap.open("a", "m1"))[0]
        assertEquals("Email/get", call[0])
        val a = args(call)
        assertEquals(listOf("m1"), a["ids"])
        assertEquals(true, a["fetchTextBodyValues"])
        assertEquals(Jmap.BODY_BYTES, a["maxBodyValueBytes"])
        assertEquals(Jmap.OPEN_FIELDS, a["properties"])
        assertFalse("never the HTML parts or pictures", a.containsKey("fetchHTMLBodyValues") || a.containsKey("fetchAllBodyValues") || "htmlBody" in Jmap.OPEN_FIELDS)
    }

    private fun openAnswer(mail: Map<String, Any?>?) = ok(listOf("Email/get", mapOf("state" to "e1", "list" to listOfNotNull(mail), "notFound" to if (mail == null) listOf("m1") else emptyList()), "o"))

    private val openedMail = mapOf(
        "id" to "m1", "from" to listOf(mapOf("name" to null, "email" to "site@example.com")), "to" to listOf(mapOf("name" to "Office", "email" to me)), "cc" to null,
        "subject" to "Pour checklist", "receivedAt" to "2026-12-08T09:00:00Z",
        "textBody" to listOf(mapOf("partId" to "1", "blobId" to "b1", "type" to "text/plain", "name" to null, "size" to 10)),
        "bodyValues" to mapOf("1" to mapOf("value" to "Please check.", "isTruncated" to false, "isEncodingProblem" to false)),
        "attachments" to listOf(mapOf("partId" to "2", "blobId" to "b2", "type" to "application/pdf", "name" to "drawing.pdf", "size" to 120_000)),
    )

    @Test
    fun j16ItsAnswer() {
        val mail = (Jmap.opened(openAnswer(openedMail), session) as MailResult.Got).value
        assertEquals(listOf(TextPart("Please check.", html = false, blobId = "b1", size = 10)), mail.parts)
        assertFalse(mail.cut)
        assertEquals(listOf(Person("site@example.com", "site@example.com")), mail.from)
        assertEquals(emptyList<Person>(), mail.cc)
        assertEquals(listOf(MailAttachment("b2", "drawing.pdf", "application/pdf", 120_000)), mail.attachments)
        val html = openedMail + ("textBody" to listOf(mapOf("partId" to "1", "blobId" to "b1", "type" to "text/html", "size" to 10))) +
            ("bodyValues" to mapOf("1" to mapOf("value" to "<p>Please</p>", "isTruncated" to true)))
        val got = (Jmap.opened(openAnswer(html), session) as MailResult.Got).value
        assertTrue(got.parts.single().html)
        assertEquals("Please", got.parts.single().text) // J29: already plain text
        assertTrue(got.cut)
        assertEquals(MailTrouble.GONE, failed(Jmap.opened(openAnswer(null), session)))
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.opened(openAnswer(openedMail + ("bodyValues" to emptyMap<String, Any>())), session)))
    }

    @Test
    fun j17AnAttachmentsAddress() {
        val file = MailAttachment("b/2", "site plan #1.pdf", "application/pdf", 10)
        assertEquals("https://$host/jmap/download/a/b%2F2/site%20plan%20%231.pdf?accept=application%2Fpdf", Jmap.download(session, "a", file))
        assertNull(Jmap.download(session.copy(downloadUrl = "https://$other/d/{blobId}"), "a", file))
        assertNull(Jmap.download(session.copy(downloadUrl = "https://$host/d/{blobId}/{unknown}"), "a", file))
        // A value of only dots never walks up the address.
        assertEquals("https://$host/jmap/download/a/%2E%2E/%2E?accept=text%2Fplain", Jmap.download(session, "a", MailAttachment("..", ".", "text/plain", 1)))
        // A name in the host part: the host is checked with it filled in, so the session is refused.
        assertEquals(MailTrouble.NOT_SET_UP, failed(Jmap.session(sessionAnswer { this["downloadUrl"] = "https://{accountId}.$host/d/{blobId}" }, home, listOf(me))))
    }

    @Test
    fun j18TheKeptCopyReadBack() {
        assertEquals(kept, Jmap.kept(Jmap.keep(kept)))
        val plain = Jmap.keep(kept)
        assertNull(Jmap.kept(plain - "state"))
        assertNull(Jmap.kept(plain + ("mails" to listOf(mapOf("id" to "m1")))))
        assertNull(Jmap.kept(null))
    }

    @Test
    fun j19AServerThatAllowsFewCalls() {
        assertNull(Jmap.changes(session.copy(maxCalls = 3), kept))
        assertTrue(Jmap.changes(session.copy(maxCalls = 4), kept) != null)
        assertEquals(3, calls(Jmap.refresh(session, "a")).size)
        val two = sessionAnswer { this["capabilities"] = mapOf(Jmap.CORE to mapOf("maxCallsInRequest" to 2, "maxObjectsInGet" to 500), Jmap.MAIL to emptyMap<String, Any>()) }
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.session(two, home, listOf(me))))
    }

    // ---- The mail sign-in (J20 to J25) ----

    private val appHost = "app.example.com"
    private val ssoHost = "sso.example.com"
    private val mailConfig = MailSignInConfig("https://$ssoHost", "office-mail", appHost, "/mail-signed-in", home)
    private val verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    private val state = SignIn.secret(ByteArray(32) { 7 })
    private fun back(query: String, expected: String? = state, startedAt: Long = 1_000, now: Long = 2_000, base: String = "https://$appHost/mail-signed-in") =
        MailSignIn.checkReturn(mailConfig, expected, startedAt, now, "$base?$query")

    @Test
    fun j20WhereMailStands() {
        fun gate(modules: List<String> = listOf("mail"), box: Boolean = true, open: Boolean = true, offline: Boolean = false, ready: Boolean = true, signedIn: Boolean = true, ended: Boolean = false) =
            MailSignIn.gate(modules, box, open, offline, ready, signedIn, ended)
        assertEquals(MailGate.RUN, gate())
        assertEquals(MailGate.NO_PLACE, gate(modules = listOf("chat")))
        assertEquals(MailGate.NO_PLACE, gate(box = false))
        assertEquals(MailGate.LOCKED, gate(open = false))
        assertEquals(MailGate.OFFLINE_TOO_LONG, gate(offline = true))
        assertEquals(MailGate.NOT_SET_UP, gate(ready = false))
        assertEquals(MailGate.SIGN_IN, gate(signedIn = false))
        assertEquals(MailGate.ENDED, gate(signedIn = false, ended = true))
        assertEquals(MailTrouble.NOT_SET_UP.sentence, MailGate.NOT_SET_UP.sentence)
        assertTrue(mailConfig.ready)
        for (bad in listOf(mailConfig.copy(signIn = ""), mailConfig.copy(signIn = "http://$ssoHost"), mailConfig.copy(signIn = "https://$ssoHost/x"), mailConfig.copy(clientId = ""), mailConfig.copy(session = ""), mailConfig.copy(linkPath = "x"))) {
            assertFalse(bad.toString(), bad.ready)
        }
    }

    @Test
    fun j21TheSignInAddress() {
        val address = MailSignIn.authorise(mailConfig, state, verifier)!!
        assertTrue(address, address.startsWith("https://$ssoHost/application/o/authorize/?client_id=office-mail&"))
        for (part in listOf(
            "redirect_uri=https%3A%2F%2F$appHost%2Fmail-signed-in", "response_type=code", "scope=openid+email+profile+offline_access+office_mail",
            "state=$state", "code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", "code_challenge_method=S256",
        )) assertTrue(part, "&$part" in address)
        assertFalse(verifier in address)
        assertNull(MailSignIn.authorise(mailConfig.copy(clientId = ""), state, verifier))
    }

    @Test
    fun j22AReturnThatIsNotThisPhonesOwn() {
        assertEquals("code-1" to null, back("code=code-1&state=$state"))
        val wrong = null to MailSignInFailure.WRONG_LINK
        assertEquals(wrong, back("code=code-1&state=other"))
        assertEquals(wrong, back("code=code-1&state=$state&state=$state"))
        assertEquals(wrong, back("state=$state"))
        assertEquals(wrong, back("code=code-1&state=$state", base = "https://$appHost/chat-signed-in"))
        assertEquals(wrong, back("code=code-1&state=$state", base = "https://$ssoHost/mail-signed-in"))
        assertEquals(null to MailSignInFailure.NOT_EXPECTED, back("code=code-1&state=$state", expected = null))
        assertEquals(null to MailSignInFailure.TOO_LATE, back("code=code-1&state=$state", now = 1_000 + 10 * 60_000L + 1))
        assertEquals(null to MailSignInFailure.NOT_OPENED, back("error=access_denied&state=$state"))
        assertEquals(null to MailSignInFailure.PAGE_PROBLEM, back("error=server_error&state=$state"))
    }

    @Test
    fun j23TheFormsCarryNoSecret() {
        assertEquals(
            mapOf("grant_type" to "authorization_code", "code" to "code-1", "redirect_uri" to "https://$appHost/mail-signed-in", "client_id" to "office-mail", "code_verifier" to verifier),
            MailSignIn.exchangeForm(mailConfig, "code-1", verifier),
        )
        assertEquals(mapOf("grant_type" to "refresh_token", "refresh_token" to "r1", "client_id" to "office-mail"), MailSignIn.renewForm(mailConfig, "r1"))
        assertEquals(mapOf("token" to "r1", "client_id" to "office-mail"), MailSignIn.revokeForm(mailConfig, "r1"))
        for (form in listOf(MailSignIn.exchangeForm(mailConfig, "c", verifier), MailSignIn.renewForm(mailConfig, "r"))) assertFalse("client_secret" in form)
    }

    @Test
    fun j24TheTokenAnswer() {
        val good = Reply.Answer(200, fields = mapOf("access_token" to "a2", "refresh_token" to "r2", "token_type" to "Bearer", "expires_in" to "300"))
        assertEquals(TokenAnswer.Got(Tokens("a2", "r2", 1_000 + 300_000)), SignIn.tokens(good, now = 1_000))
        assertNull(MailSignIn.failure(SignIn.tokens(good, 1_000)))
        // A renewal without a new renewal token keeps the old one.
        val noNew = Reply.Answer(200, fields = mapOf("access_token" to "a3", "token_type" to "Bearer", "expires_in" to "300"))
        assertEquals("r1", (SignIn.tokens(noNew, 0, before = Tokens("a1", "r1", 0)) as TokenAnswer.Got).tokens.refresh)
        assertEquals(MailSignInFailure.REFUSED, MailSignIn.failure(SignIn.tokens(Reply.Answer(400, fields = mapOf("error" to "invalid_grant")), 0)))
        assertEquals(MailSignInFailure.REFUSED, MailSignIn.failure(SignIn.tokens(Reply.Answer(200, fields = mapOf("access_token" to "a", "token_type" to "mac")), 0)))
        assertEquals(MailSignInFailure.NO_CONNECTION, MailSignIn.failure(SignIn.tokens(Reply.NoConnection("x"), 0)))
        assertEquals(MailSignInFailure.FAILED, MailSignIn.failure(SignIn.tokens(Reply.Answer(502), 0)))
        assertEquals(MailSignInFailure.CLOCK, MailSignIn.failure(SignIn.tokens(Reply.Unsafe("x", clock = true), 0)))
    }

    /** P392: what a renewal's answer means for the mail kept: one clear "no", everything else keeps it. */
    @Test
    fun j24OnlyInvalidGrantIsAClearNoToARenewal() {
        for (status in listOf(400, 401)) assertTrue(MailSignIn.renewalRefused(Reply.Answer(status, fields = mapOf("error" to "invalid_grant"))))
        for (reply in listOf(
            Reply.Answer(200), Reply.Answer(200, fields = mapOf("error" to "invalid_grant")), Reply.Answer(400), Reply.Answer(401), Reply.Answer(400, fields = mapOf("error" to "invalid_client")),
            Reply.Answer(403, fields = mapOf("error" to "invalid_grant")), Reply.Answer(429), Reply.Answer(500), Reply.Answer(502), Reply.NoConnection("x"), Reply.Unsafe("x", clock = false),
        )) assertFalse("$reply", MailSignIn.renewalRefused(reply))
    }

    @Test
    fun noMailTextNamesABrowser() {
        assertEquals("Mail could not be opened. Tap Sign in to mail to try again.", MailSignInFailure.NOT_OPENED.sentence)
        for (s in MailSignInFailure.entries.map { it.sentence } + MailTrouble.entries.map { it.sentence } + MailGate.entries.mapNotNull { it.sentence }) assertFalse(s, s.contains("browser", ignoreCase = true))
    }

    @Test
    fun j25RenewedAMinuteBeforeTheEnd() {
        val pair = Tokens("a1", "r1", 400_000)
        assertFalse(SignIn.renewDue(pair, 339_999))
        assertTrue(SignIn.renewDue(pair, 340_000))
        assertFalse("nothing to renew with", SignIn.renewDue(pair.copy(refresh = null), 500_000))
    }

    // ---- Review of phase 1 (J26 to J30) ----

    @Test
    fun j26AnInlinePictureInTheTextIsLeftOut() {
        val photo = openedMail + ("textBody" to listOf(
            mapOf("partId" to "1", "blobId" to "b1", "type" to "text/plain", "size" to 10),
            mapOf("partId" to "3", "blobId" to "b3", "type" to "image/jpeg", "name" to "site.jpg", "size" to 90_000),
        ))
        val mail = (Jmap.opened(openAnswer(photo), session) as MailResult.Got).value
        assertEquals(listOf("Please check."), mail.parts.map { it.text })
    }

    @Test
    fun j27RepeatedCallIdsAndNumbersThatAreNotWhole() {
        val twice = ok(folders, folders, listOf("Email/query", emptyMap<String, Any>(), "q"), listOf("Email/get", mapOf("state" to "e1", "list" to emptyList<Any>()), "m"))
        assertEquals(MailTrouble.UNREADABLE, failed(Jmap.window(twice, session, "a")))
        for (bad in listOf<Any>(1.5, -1)) {
            val box = listOf("Mailbox/get", mapOf("list" to listOf(folderOf("i", "Inbox", "inbox", 1, 0) + ("unreadEmails" to bad))), "f")
            val order = listOf("Mailbox/get", mapOf("list" to listOf(folderOf("i", "Inbox", "inbox", 1, 0) + ("sortOrder" to bad))), "f")
            for (f in listOf(box, order)) {
                val answer = ok(f, listOf("Email/query", emptyMap<String, Any>(), "q"), listOf("Email/get", mapOf("state" to "e1", "list" to emptyList<Any>()), "m"))
                assertEquals("$bad", MailTrouble.UNREADABLE, failed(Jmap.window(answer, session, "a")))
            }
            val limits = sessionAnswer { this["capabilities"] = mapOf(Jmap.CORE to mapOf("maxCallsInRequest" to 16, "maxObjectsInGet" to bad), Jmap.MAIL to emptyMap<String, Any>()) }
            assertEquals("$bad", MailTrouble.UNREADABLE, failed(Jmap.session(limits, home, listOf(me))))
        }
        assertEquals(2.0.let { folderOf("i", "Inbox", "inbox", 1, 0) + ("unreadEmails" to it) }.let { f ->
            (Jmap.window(ok(listOf("Mailbox/get", mapOf("list" to listOf(f)), "f"), listOf("Email/query", emptyMap<String, Any>(), "q"), listOf("Email/get", mapOf("state" to "e1", "list" to emptyList<Any>()), "m")), session, "a") as MailResult.Got).value.folders.single().unread
        }, 2)
    }

    @Test
    fun j28AnAnswerTooLargeSaysTryAgainNeverTheWeb() {
        assertEquals(MailTrouble.TOO_BIG, failed(Jmap.opened(MailReply.TooBig, session)))
        assertEquals("Mail sent more than the phone can read in one answer. Try again; if it stays, tell the admin.", MailTrouble.TOO_BIG.sentence)
        // R23 (MD, 13 Dec): no mail sentence sends the person to the web or a computer.
        for (s in MailTrouble.entries.map { it.sentence } + MailGate.entries.mapNotNull { it.sentence }) assertFalse(s, Regex("(?i)\\bweb\\b|computer").containsMatchIn(s))
        assertEquals("No answer in time. Try again.", MailTrouble.LATE.sentence)
        assertFalse(MailGate.OFFLINE_TOO_LONG.sentence!!.contains("server"))
    }

    @Test
    fun j29AnHtmlOnlyMailBecomesPlainText() {
        val html = "<html><head><title>x</title><style>p{color:red}</style></head><body><script>alert(1)</script>" +
            "<p>Pour at <b>10&nbsp;am</b> &amp; check &#8377;5,000</p><!-- note --><img src=\"https://$other/t.png\">Thanks<br>Site</body></html>"
        assertEquals("Pour at 10 am & check \u20B95,000\nThanks\nSite", Jmap.plainText(html))
        assertEquals("", Jmap.plainText("<script>x</script>"))
        assertEquals("Hello", Jmap.plainText("Hello<SCRIPT>x</script >"))
        assertEquals("a", Jmap.plainText("a<!-- never closed <p>b"))
        // One forward pass: a megabyte of tags that never close (or never end) is done at once.
        val started = System.nanoTime()
        for (big in listOf("<a ".repeat(350_000), "<script>".repeat(130_000), "<p>x".repeat(260_000) + "<!--", "<!-- -- ".repeat(130_000))) Jmap.plainText(big)
        assertTrue((System.nanoTime() - started) / 1_000_000 < 3_000)
    }

    @Test
    fun j30AttachmentNamesAreCleaned() {
        assertEquals("plan.pdf", Jmap.fileName("../../etc/plan.pdf"))
        assertEquals("plan.pdf", Jmap.fileName("C:\\x\\plan.pdf"))
        assertEquals("invoicefdp.exe", Jmap.fileName("invoice\u202Efdp.exe")) // a direction mark that would show "exe.pdf"
        assertEquals("Attachment", Jmap.fileName(" .. "))
        assertEquals("Attachment", Jmap.fileName(null))
        assertEquals(120, Jmap.fileName("a".repeat(300)).length)
    }

    @Test
    fun j31TheListOpensOnTheReceivedMail() {
        assertEquals("i", Jmap.firstFolder(kept)?.id)
        val noInbox = kept.copy(folders = listOf(MailFolder("s", "Sent", "sent", 2, 0), MailFolder("x", "Site", null, 3, 0)))
        assertEquals("s", Jmap.firstFolder(noInbox)?.id)
        assertNull(Jmap.firstFolder(kept.copy(folders = emptyList())))
    }

    /** One folder of every group, in their fixed order; "Alpha" and "Snoozed" stand where the person's own do. */
    private val fixedOrder = listOf("inbox", "drafts", "sent", "archive", null, "snoozed", "junk", "trash")

    /** The same folders by name, all with the server's number 0: the order the older app showed and kept. */
    private val byName = listOf(
        folderOf("own", "Alpha", null, 0, 0), folderOf("a", "Archive", "archive", 0, 0), folderOf("t", "Deleted Items", "trash", 0, 0),
        folderOf("d", "Drafts", "drafts", 0, 0), folderOf("i", "Inbox", "inbox", 0, 0), folderOf("j", "Junk", "junk", 0, 0),
        folderOf("s", "Sent", "sent", 0, 0), folderOf("z", "Snoozed", "snoozed", 0, 0),
    )

    private fun foldersRead(folders: List<Map<String, Any?>>): MailWindow {
        val answer = ok(
            listOf("Mailbox/get", mapOf("list" to folders), "f"), listOf("Email/query", mapOf("ids" to emptyList<String>()), "q"),
            listOf("Email/get", mapOf("state" to "e1", "list" to emptyList<Any>()), "m"),
        )
        return (Jmap.window(answer, session, "a") as MailResult.Got).value
    }

    @Test
    fun j37FoldersStandInAFixedOrderAlsoWithEqualNumbers() {
        val window = foldersRead(byName)
        assertEquals(fixedOrder, window.folders.map { it.role })
        assertEquals("i", Jmap.firstFolder(window)?.id)
        // The kind goes before the server's number; inside one group the number, then the name.
        val numbered = foldersRead(
            listOf(
                folderOf("t", "Deleted Items", "trash", 1, 0), folderOf("c", "charlie", null, 5, 0), folderOf("b", "Bravo", null, 5, 0),
                folderOf("y", "Yard", null, 2, 0), folderOf("i", "Inbox", "inbox", 9, 0),
            ),
        )
        assertEquals(listOf("i", "y", "b", "c", "t"), numbered.folders.map { it.id })
        // The name shown decides nothing: a folder of the person's own called "Inbox" is no received mail.
        assertEquals(listOf("i", "own"), foldersRead(listOf(folderOf("own", "Inbox", null, 0, 0), folderOf("i", "Post", "inbox", 3, 0))).folders.map { it.id })
    }

    @Test
    fun j37AKeptCopyInTheOldOrderIsShownInTheNewOne() {
        val old = Jmap.kept(Jmap.keep(kept) + ("folders" to byName))
        assertEquals(fixedOrder, old?.folders?.map { it.role })
        assertEquals("the mails stay", kept.mails, old?.mails)
    }

    @Test
    fun j32OnlyTheFoldersOwnMailsNewestFirst() {
        val window = (Jmap.window(firstAnswer(mailOf("m1", "2026-12-08T09:00:00Z"), mailOf("m2", "2026-12-08T10:00:00Z", box = "s"), mailOf("m3", "2026-12-08T11:00:00Z")), session, "a") as MailResult.Got).value
        assertEquals(listOf("m3", "m1"), Jmap.inFolder(window, "i").map { it.id })
        assertEquals(listOf("m2"), Jmap.inFolder(window, "s").map { it.id })
        assertEquals(emptyList<MailItem>(), Jmap.inFolder(window, "none"))
    }

    @Test
    fun j33PicturesAndPdfsInsideTheAppNothingElse() {
        fun file(name: String, type: String) = MailAttachment("b", name, type, 1_000)
        assertEquals(DriveView.PICTURE, Jmap.view(file("site.JPG", "image/jpeg")))
        assertEquals(DriveView.PICTURE, Jmap.view(file("plan.png", " Image/PNG ")))
        assertEquals(DriveView.PDF, Jmap.view(file("bill.pdf", "application/pdf")))
        // A kind and a name that do not agree, a drawing that can carry a script, an app, an office file: not shown.
        for ((name, type) in listOf("bill.pdf.exe" to "application/pdf", "photo.jpg" to "application/octet-stream", "logo.svg" to "image/svg+xml",
            "app.apk" to "application/vnd.android.package-archive", "sheet.xlsx" to "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "Attachment" to "image/png")) {
            assertEquals(name, DriveView.NOT_SHOWN, Jmap.view(file(name, type)))
            assertEquals(name, MailTrouble.FILE_NOT_SHOWN, Jmap.notFetched(file(name, type)))
        }
        assertNull(Jmap.notFetched(file("bill.pdf", "application/pdf")))
        // R28: plain text and CSV inside the app as text; the kind and the ending must agree.
        assertEquals(DriveView.TEXT, Jmap.view(file("notes.txt", "text/plain; charset=utf-8")))
        assertEquals(DriveView.TEXT, Jmap.view(file("bbs.CSV", "text/csv")))
        assertEquals(DriveView.NOT_SHOWN, Jmap.view(file("notes.exe", "text/plain")))
        assertEquals("The app cannot show this kind of file yet.", MailTrouble.FILE_NOT_SHOWN.sentence)
    }

    @Test
    fun j34ATooLargeFileIsNotFetched() {
        assertNull(Jmap.notFetched(MailAttachment("b", "plan.pdf", "application/pdf", Jmap.FILE_BYTES)))
        assertEquals(MailTrouble.FILE_TOO_BIG, Jmap.notFetched(MailAttachment("b", "plan.pdf", "application/pdf", Jmap.FILE_BYTES + 1)))
    }

    @Test
    fun j35OnlyBytesOfTheKindAreShown() {
        fun b(vararg v: Int) = ByteArray(v.size) { v[it].toByte() } + ByteArray(8)
        assertTrue(Jmap.looksLike(DriveView.PDF, "%PDF-1.7\n".toByteArray()))
        assertTrue(Jmap.looksLike(DriveView.PICTURE, b(0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)))
        assertTrue(Jmap.looksLike(DriveView.PICTURE, b(0xFF, 0xD8, 0xFF, 0xE0)))
        assertTrue(Jmap.looksLike(DriveView.PICTURE, "GIF89a".toByteArray()))
        assertTrue(Jmap.looksLike(DriveView.PICTURE, "RIFF\u0000\u0000\u0000\u0000WEBPVP8 ".toByteArray()))
        // A page or a program named as a picture or a PDF, a RIFF that is no WEBP, too few bytes, another kind: never.
        assertFalse(Jmap.looksLike(DriveView.PDF, "<html>".toByteArray()))
        assertFalse(Jmap.looksLike(DriveView.PICTURE, "MZ\u0090\u0000".toByteArray()))
        assertFalse(Jmap.looksLike(DriveView.PICTURE, "RIFF\u0000\u0000\u0000\u0000WAVEfmt ".toByteArray()))
        assertFalse(Jmap.looksLike(DriveView.PDF, "%PD".toByteArray()))
        assertFalse(Jmap.looksLike(DriveView.PICTURE, "%PDF-1.7".toByteArray()))
        assertFalse(Jmap.looksLike(DriveView.NOT_SHOWN, "%PDF-1.7".toByteArray()))
        assertTrue(Jmap.looksLike(DriveView.TEXT, "a,b\n1,2".toByteArray()))
        assertFalse(Jmap.looksLike(DriveView.TEXT, b(0x4D, 0x5A, 0x00, 0x90)))
        assertEquals(DriveFiles.CANNOT_SHOW, MailTrouble.CANNOT_SHOW.sentence)
    }

    @Test
    fun mailValuesNeverGoIntoALog() {
        val opened = (Jmap.opened(openAnswer(openedMail), session) as MailResult.Got).value
        for (value in listOf<Any>(session, kept, kept.mails.first(), kept.folders.first(), session.accounts.first(), opened, opened.parts.first(), opened.attachments.first(), Tokens("secret-a", "secret-r", 0), MailReply.Answer(200, mapOf("x" to "Pour")))) {
            val text = value.toString()
            for (word in listOf(me, "Pour", "Please", "drawing", "secret", "site@", "Inbox")) assertFalse(text, text.contains(word))
        }
    }

    @Test
    fun j36TheRestOfALongMailFromItsOwnFile() {
        // The part's own file asked as an attachment of its size; HTML made plain text; the charset read.
        val part = TextPart("Ab", html = false, blobId = "b9", size = 1_234, charset = "ISO-8859-1")
        assertEquals(MailAttachment("b9", "text", "text/plain", 1_234), Jmap.textFile(part))
        assertEquals(Charsets.ISO_8859_1, Jmap.charset("ISO-8859-1"))
        assertEquals(Charsets.UTF_8, Jmap.charset("no-such-set"))
        assertEquals(Charsets.UTF_8, Jmap.charset(" "))
        assertEquals(Charsets.UTF_8, Jmap.charset(null))
        assertEquals("caf\u00e9", Jmap.htmlText(byteArrayOf(0x63, 0x61, 0x66, 0xE9.toByte()), "ISO-8859-1"))
        assertEquals("Hello\nworld", Jmap.htmlText("<p>Hello</p><script>x</script>world".toByteArray(), null))
        // What "Show the rest" downloads, for the mobile-data question; a part without a file adds nothing.
        assertEquals(1_234L + 10, Jmap.restBytes(listOf(part, part.copy(blobId = "b10", size = 10), part.copy(blobId = "", size = 99))))
        // Try again only where it can help.
        assertTrue(Jmap.againHelps(MailTrouble.NO_CONNECTION))
        assertFalse(Jmap.againHelps(MailTrouble.TEXT_TOO_BIG))
        assertFalse(Jmap.againHelps(MailTrouble.UNREADABLE))
        assertFalse(Regex("(?i)\\bweb\\b|computer").containsMatchIn(Jmap.HTML_CUT))
        // The opened mail names each text part's file.
        val mail = (Jmap.opened(openAnswer(openedMail), session) as MailResult.Got).value
        assertEquals("b1", mail.parts.single().blobId)
        assertTrue("charset" in Jmap.PART_FIELDS)
        // A text attachment keeps its own charset, so it is read as written.
        val csv = mapOf("partId" to "3", "blobId" to "b3", "type" to "text/csv", "name" to "bbs.csv", "size" to 40, "charset" to "windows-1252")
        val withCsv = (Jmap.opened(openAnswer(openedMail + ("attachments" to listOf(csv))), session) as MailResult.Got).value
        assertEquals("windows-1252", withCsv.attachments.single().charset)
        // Shown a page at a time, never a character cut in two.
        val long = "a".repeat(DriveFiles.PAGE_CHARS - 1) + "\uD83D\uDE00" + "b"
        assertEquals(DriveFiles.PAGE_CHARS - 1, DriveFiles.shownUpTo(long, 1))
        assertEquals(long.length, DriveFiles.shownUpTo(long, 2))
    }
}
