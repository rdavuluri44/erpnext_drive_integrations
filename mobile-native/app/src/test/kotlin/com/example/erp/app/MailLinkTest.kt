package com.example.erp.app

import android.content.Context
import com.example.erp.core.Jmap
import com.example.erp.core.MailGate
import com.example.erp.core.MailReply
import com.example.erp.core.MailResult
import com.example.erp.core.MailSignIn
import com.example.erp.core.MailSignInConfig
import com.example.erp.core.MailSignInFailure
import com.example.erp.core.MailTrouble
import com.example.erp.core.Reply
import com.example.erp.core.SignIn
import com.example.erp.core.Tokens
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * The app's side of mail (MailLink) against a pretend JMAP server and a pretend sign-in service: the risky cases of the
 * mail sign-in (lost answer, a renewal at the same time from two threads, a renewal refused, the app locked, a wipe),
 * the session checks and the kept copies. Made-up hosts only.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class MailLinkTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val appHost = "app.example.com"
    private val ssoHost = "sso.example.com"
    private val mailHost = "mail.example.com"
    private val me = "office@example.com"
    private val config = MailSignInConfig("https://$ssoHost", "office-mail", appHost, "/mail-signed-in", "https://$mailHost/.well-known/jmap")
    private var clock = 1_000L
    private var who: String? = "pm@example.com"

    /** The pretend services: what the sign-in service and the mail host answer, and every request they got. */
    private inner class Pretend : HttpTransport("https://$mailHost", signIn = "https://$ssoHost") {
        val forms = mutableListOf<Pair<String, String>>()
        val mails = mutableListOf<Triple<String, Map<String, Any?>?, String>>()
        var token: (String) -> Reply = { good("a1", "r1") }
        var answer: (address: String, json: Map<String, Any?>?, bearer: String) -> MailReply = { address, json, _ -> serve(address, json) }

        override fun signInForm(path: String, fields: String): Reply {
            synchronized(forms) { forms += path to fields }
            return token(fields)
        }

        override fun mail(address: String, json: Map<String, Any?>?, bearer: String): MailReply {
            synchronized(mails) { mails += Triple(address, json, bearer) }
            return answer(address, json, bearer)
        }

        /** b74: the attachments asked for (address, bearer) and what the mail host sends back. */
        val files = mutableListOf<Pair<String, String>>()
        var file: (part: java.io.File, bearer: String) -> Fetched = { part, _ -> part.writeBytes(PDF); Fetched.Whole }

        override fun mailFile(address: String, bearer: String, part: java.io.File, size: Long): Fetched {
            synchronized(files) { files += address to bearer }
            return file(part, bearer)
        }
    }

    private val PDF = "%PDF-1.4 made up".toByteArray()
    private val pdf = com.example.erp.core.MailAttachment("blob-1", "plan.pdf", "application/pdf", PDF.size.toLong())
    private val opened get() = java.io.File(app.filesDir, DriveOpen.FOLDER)

    private fun good(access: String, refresh: String?, seconds: Int = 300) =
        Reply.Answer(200, fields = listOfNotNull("access_token" to access, refresh?.let { "refresh_token" to it }, "token_type" to "Bearer", "expires_in" to "$seconds").toMap())

    private fun sessionBody(user: String = me) = mapOf(
        "capabilities" to mapOf(Jmap.CORE to mapOf("maxCallsInRequest" to 16, "maxObjectsInGet" to 500), Jmap.MAIL to emptyMap<String, Any>()),
        "accounts" to mapOf("a" to mapOf("name" to me, "isReadOnly" to false, "accountCapabilities" to mapOf(Jmap.MAIL to emptyMap<String, Any>()))),
        "primaryAccounts" to mapOf(Jmap.MAIL to "a"), "username" to user,
        "apiUrl" to "https://$mailHost/jmap/", "downloadUrl" to "https://$mailHost/jmap/download/{accountId}/{blobId}/{name}?type={type}", "state" to "s1",
    )

    private fun mailOf(id: String, at: String) = mapOf(
        "id" to id, "mailboxIds" to mapOf("i" to true), "from" to listOf(mapOf("name" to "Site office", "email" to "site@example.com")),
        "subject" to "Pour checklist", "receivedAt" to at, "keywords" to emptyMap<String, Any>(), "preview" to "Please check.", "hasAttachment" to false,
    )

    private val folders = listOf("Mailbox/get", mapOf("list" to listOf(mapOf("id" to "i", "name" to "Inbox", "role" to "inbox", "sortOrder" to 1, "unreadEmails" to 1))), "f")

    /** The pretend JMAP server: the session at its address, a first refresh, and changes since `e1`. */
    @Suppress("UNCHECKED_CAST")
    private fun serve(address: String, json: Map<String, Any?>?): MailReply {
        if (json == null) return MailReply.Answer(200, sessionBody())
        val calls = (json["methodCalls"] as List<List<Any?>>).map { it[0] }
        val responses = if ("Email/changes" in calls) listOf(
            folders,
            listOf("Email/changes", mapOf("newState" to "e2", "hasMoreChanges" to false, "created" to listOf("m2"), "updated" to emptyList<String>(), "destroyed" to emptyList<String>()), "c"),
            listOf("Email/get", mapOf("list" to listOf(mailOf("m2", "2026-12-08T10:00:00Z"))), "n"),
            listOf("Email/get", mapOf("list" to emptyList<Any>()), "u"),
        ) else listOf(folders, listOf("Email/query", mapOf("ids" to listOf("m1")), "q"), listOf("Email/get", mapOf("state" to "e1", "list" to listOf(mailOf("m1", "2026-12-08T09:00:00Z"))), "m"))
        return MailReply.Answer(200, mapOf("methodResponses" to responses, "sessionState" to "s1"))
    }

    private val net = Pretend()
    private fun link(http: HttpTransport? = net) = MailLink(app, config, http, running = { clock }, user = { who }, wall = { clock }, random = { ByteArray(32) { 4 } })

    private val state = SignIn.secret(ByteArray(32) { 4 })
    private fun back(query: String = "code=code-1&state=$state") = "https://$appHost/mail-signed-in?$query"

    /** Signed in to mail with the pair [access] / [refresh], which runs out at [until]. */
    private fun signedIn(mail: MailLink, access: String = "a1", refresh: String = "r1", until: Long = 1_000_000) {
        assertTrue(Safe(app, Safe.MAIL).put(MailLink.TOKENS, Tokens(access, refresh, until).sealed()))
        assertTrue(mail.signedIn)
    }

    @Before
    fun clean() {
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
    }

    @After
    fun lock() {
        DriveOpen.sweep(app)
        Safe.wipe(app)
        Session.lock()
    }

    @Test
    fun theSignInRoundKeepsThePairSealed() {
        val mail = link()
        assertEquals(MailGate.SIGN_IN, mail.gate(listOf("mail"), hasMailbox = true, open = true, offlineDue = false))
        val address = mail.begin()!!
        assertTrue(address.startsWith("https://$ssoHost${MailSignIn.AUTHORISE}?"))
        assertNull(mail.returned(back()))
        assertEquals(MailSignIn.TOKEN, net.forms.single().first)
        assertTrue("the verifier went with the code", "code_verifier=" in net.forms.single().second)
        assertEquals(Tokens("a1", "r1", clock + 300_000), Tokens.parse(Safe(app, Safe.MAIL).get(MailLink.TOKENS)))
        // The whole plain value is looked for (its line breaks never occur in the sealed Base64 text), never two letters
        // that random sealed bytes can hold by chance.
        val plain = Tokens("a1", "r1", clock + 300_000).sealed()
        assertFalse("sealed, never in the clear", Safe(app, Safe.MAIL).sealed(MailLink.TOKENS)!!.contains(plain))
        assertEquals(MailGate.RUN, mail.gate(listOf("mail"), hasMailbox = true, open = true, offlineDue = false))
        // The same return a second time finds nothing in progress.
        assertEquals(MailSignInFailure.NOT_EXPECTED, mail.returned(back()))
        assertEquals(1, net.forms.size)
    }

    private fun signsIn(mail: MailLink, walk: Walk) {
        val done = CountDownLatch(1)
        mail.signIn(walk) { done.countDown() }
        assertTrue(done.await(5, TimeUnit.SECONDS))
        assertFalse(mail.signingIn)
    }

    /** P392: the round inside the app: the address walked to, the code exchanged before [MailLink.signIn] says it is done. */
    @Test
    fun theMailRoundSignsInInsideTheApp() {
        val mail = link()
        val walked = mutableListOf<String>()
        signsIn(mail) { address, back -> walked += address; back(back()) }
        assertTrue(walked.single().startsWith("https://$ssoHost${MailSignIn.AUTHORISE}?"))
        assertEquals(listOf(MailSignIn.TOKEN), net.forms.map { it.first })
        assertNull(mail.note)
        assertTrue(mail.signedIn)
        assertEquals(MailGate.RUN, mail.gate(listOf("mail"), hasMailbox = true, open = true, offlineDue = false))
        // A pair is kept: a second sign-in asks nothing and leaves it.
        val before = Safe(app, Safe.MAIL).sealed(MailLink.TOKENS)
        signsIn(mail) { address, back -> walked += address; back(null) }
        assertEquals(1, walked.size)
        assertEquals(before, Safe(app, Safe.MAIL).sealed(MailLink.TOKENS))
    }

    @Test
    fun aFailedMailRoundSaysSoAndExchangesNothing() {
        val mail = link()
        for (walk in listOf<Walk>({ _, back -> back(null); back(back()) }, { _, _ -> error("a fault of the walk's own") })) {
            signsIn(mail, walk)
            assertEquals("Mail could not be opened. Tap Sign in to mail to try again.", mail.note?.sentence)
            assertEquals("the attempt is over", MailSignInFailure.NOT_EXPECTED, mail.returned(back()))
        }
        // A return with another state: not exchanged, and over as well (no other app can send one here any more).
        signsIn(mail) { _, answer -> answer(back("code=code-1&state=other")) }
        assertEquals(MailSignInFailure.WRONG_LINK, mail.note)
        assertEquals(MailSignInFailure.NOT_EXPECTED, mail.returned(back()))
        // Locked, or nobody signed in: no walk at all.
        Session.lock()
        signsIn(mail) { _, _ -> error("walked while locked") }
        Session.open(ByteArray(32) { 7 })
        who = null
        signsIn(mail) { _, _ -> error("walked for nobody") }
        assertTrue(net.forms.isEmpty())
        assertFalse(mail.signedIn)
    }

    @Test
    fun aTapDuringTheAutomaticRoundStartsNoSecond() {
        val mail = link()
        val inWalk = CountDownLatch(1)
        val done = CountDownLatch(1)
        var answer: ((String?) -> Unit)? = null
        mail.signIn({ _, back -> answer = back; inWalk.countDown() }) { done.countDown() }
        assertTrue(inWalk.await(5, TimeUnit.SECONDS))
        assertTrue(mail.signingIn)
        val tapped = CountDownLatch(1)
        mail.signIn({ _, _ -> error("a second walk") }) { tapped.countDown() }
        assertEquals("answered at once", 0, tapped.count)
        answer!!(back())
        assertTrue(done.await(5, TimeUnit.SECONDS))
        assertTrue(mail.signedIn)
        assertEquals(1, net.forms.size)
    }

    /** B2, B3: a wipe or another person while the walk runs: nothing kept, a pair already given is revoked, nothing said. */
    @Test
    fun aWipeDuringTheMailRoundKeepsNothing() {
        val mail = link()
        signsIn(mail) { _, back -> Safe.wipe(app); back(back()) }
        assertFalse(mail.signedIn)
        assertEquals(listOf(MailSignIn.TOKEN, MailSignIn.REVOKE), net.forms.map { it.first })
        assertNull(mail.note)
        net.forms.clear()
        signsIn(mail) { _, back -> who = "someone@example.com"; back(back()) }
        assertTrue(net.forms.isEmpty())
        assertFalse(mail.signedIn)
    }

    /** A sign-out may first send what waits, for seconds: an answer that comes in that time is revoked, not kept. */
    @Test
    fun anAnswerThatComesWhileASignOutRunsIsRevoked() {
        val mail = link()
        var tell = {}
        signsIn(mail) { _, back -> tell = mail.beforeSignOut(); back(back()) }
        assertFalse(mail.signedIn)
        assertEquals(listOf(MailSignIn.TOKEN, MailSignIn.REVOKE), net.forms.map { it.first })
        tell() // nothing was kept when it was asked
        assertEquals(2, net.forms.size)
    }

    /** Everything of mail that is kept, sealed, as it lies on the phone. */
    private fun mailKept() = Safe(app, Safe.MAIL).let { safe -> safe.names().associateWith { safe.sealed(it) } }

    /** A person with mail read once, chat and the ERP signed in. */
    private fun full(mail: MailLink) {
        signedIn(mail)
        mail.refresh((mail.session(listOf(me)) as MailResult.Got).value, "a")
        assertTrue(Safe(app).put("erp-thing", "kept"))
        assertTrue(Safe(app).put(ChatStore.SESSION, "a chat session"))
        net.mails.clear()
        net.forms.clear()
    }

    private fun noAccounts() = MailReply.Answer(200, sessionBody() + ("accounts" to emptyMap<String, Any>()))

    private val refusedRenewal = Reply.Answer(400, fields = mapOf("error" to "invalid_grant"))

    /** A3, A4: the three clear answers; each takes mail, and only mail. */
    @Test
    fun theMailServerSayingNoMailboxWipesMailOnly() {
        for ((what, play) in listOf<Pair<String, () -> Unit>>(
            "a session without any mail account" to { net.answer = { _, _, _ -> noAccounts() } },
            "an account, but not one with mail" to {
                net.answer = { _, _, _ -> MailReply.Answer(200, sessionBody() + ("accounts" to mapOf("a" to mapOf("name" to me, "isReadOnly" to false, "accountCapabilities" to emptyMap<String, Any>())))) }
            },
            "the renewal refused" to { net.answer = { _, _, _ -> MailReply.Answer(401, null) }; net.token = { refusedRenewal } },
            "a 401 after a fresh renewal" to { net.answer = { _, _, _ -> MailReply.Answer(401, null) }; net.token = { good("a2", "r2") } },
        )) {
            val mail = link()
            net.token = { good("a1", "r1") }
            net.answer = { address, json, _ -> serve(address, json) }
            full(mail)
            play()
            mail.check()
            assertTrue("$what: mail is gone", mailKept().isEmpty())
            assertFalse(what, mail.signedIn)
            assertEquals("$what: the ERP goes on", "kept", Safe(app).get("erp-thing"))
            assertEquals("$what: chat goes on", "a chat session", Safe(app).get(ChatStore.SESSION))
        }
        // The pair of a session without a mailbox is revoked too.
        net.token = { good("a1", "r1") }
        net.answer = { address, json, _ -> serve(address, json) }
        val mail = link()
        full(mail)
        net.answer = { _, _, _ -> noAccounts() }
        mail.check()
        assertEquals(MailSignIn.REVOKE, net.forms.single().first)
    }

    /** A4: everything that is not clear keeps mail to the byte, and the next start answer asks again. */
    @Test
    fun anUnclearMailAnswerWipesNothing() {
        val mail = link()
        full(mail)
        val before = mailKept()
        val page = MailReply.Answer(200, null)
        for (reply in listOf(
            MailReply.Answer(403, null), MailReply.Answer(404, null), MailReply.Answer(429, null), MailReply.Answer(500, null), MailReply.Answer(503, null), MailReply.Answer(302, null), page,
            MailReply.Answer(200, emptyMap()), MailReply.Answer(200, mapOf("accounts" to emptyMap<String, Any>(), "username" to me)), MailReply.Answer(403, noAccounts().body),
            MailReply.Answer(200, noAccounts().body!! - "username"), MailReply.NoConnection, MailReply.Late, MailReply.TooBig, MailReply.Unsafe(clock = false), MailReply.Unsafe(clock = true),
            MailReply.Answer(200, sessionBody()), MailReply.Answer(200, sessionBody(user = "shared@example.com")),
        )) {
            net.mails.clear()
            net.answer = { _, _, _ -> reply }
            mail.check()
            assertEquals("$reply", before, mailKept())
            assertEquals("$reply: asked once", 1, net.mails.size)
        }
        // A 401, but no clear word from the renewal: a page, a gateway's refusal, a limit, a failure, no answer.
        net.answer = { _, _, _ -> MailReply.Answer(401, null) }
        for (renewal in listOf(
            Reply.Answer(200), Reply.Answer(400), Reply.Answer(401), Reply.Answer(403), Reply.Answer(429), Reply.Answer(500), Reply.Answer(400, fields = mapOf("error" to "invalid_client")),
            Reply.NoConnection("x"), Reply.NoConnection("x", sent = true), Reply.Unsafe("x", clock = false),
        )) {
            net.token = { renewal }
            mail.check()
            assertEquals("the renewal: $renewal", before, mailKept())
            assertFalse(mail.ended)
        }
        assertTrue(mail.signedIn)
    }

    /** A3, A4: the start answer's empty list also means "not known": nothing is asked with it, nothing goes. */
    @Test
    fun anEmptyListFromTheStartAnswerAloneWipesNothing() {
        val mail = link()
        full(mail)
        val before = mailKept()
        for (fresh in listOf(false, true)) assertEquals(MailTrouble.NO_MAILBOX, (mail.session(emptyList(), fresh) as MailResult.Failed).why)
        assertTrue("nothing asked", net.mails.isEmpty())
        assertEquals(before, mailKept())
        // The question asks the server; it still has the mailbox: everything stays.
        mail.check()
        assertEquals(1, net.mails.size)
        assertEquals(before, mailKept())
        // Without a pair, or locked: no question.
        net.mails.clear()
        Session.lock()
        mail.check()
        Session.open(ByteArray(32) { 7 })
        assertEquals(before, mailKept())
        mail.forget()
        mail.check()
        assertTrue(net.mails.isEmpty())
    }

    /** B3: a clear "no" to an earlier person's sign-in comes after the wipe: the mail of the next person stays. */
    @Test
    fun aLateClearAnswerNeverTakesTheNextPersonsMail() {
        for ((what, answer) in listOf("no mailbox" to noAccounts(), "a 401" to MailReply.Answer(401, null))) {
            val mail = link()
            net.answer = { address, json, _ -> serve(address, json) }
            full(mail)
            val inCall = CountDownLatch(1)
            val release = CountDownLatch(1)
            net.answer = { _, _, _ -> inCall.countDown(); release.await(5, TimeUnit.SECONDS); answer }
            net.token = { refusedRenewal }
            val asking = thread { mail.check() }
            assertTrue(inCall.await(5, TimeUnit.SECONDS))
            Safe.wipe(app)
            signedIn(mail, access = "b1", refresh = "s1")
            val before = mailKept()
            release.countDown()
            asking.join(5_000)
            assertEquals(what, before, mailKept())
            assertFalse(what, mail.ended)
            assertEquals("$what: never asked with the next person's sign-in", listOf("a1"), net.mails.map { it.third })
            assertTrue("$what: nothing of theirs is revoked", net.forms.none { "s1" in it.second })
            Safe.wipe(app)
        }
    }

    /** P392: with Mail open, the mail server's own "no mailbox" ends mail; one account gone or a 403 does not. */
    @Test
    fun theSessionWithoutAMailboxEndsMailAndA403DoesNot() {
        val mail = link()
        full(mail)
        val before = mailKept()
        net.answer = { _, _, _ -> MailReply.Answer(403, null) }
        assertEquals(MailTrouble.BOX_GONE, (mail.session(listOf(me), fresh = true) as MailResult.Failed).why)
        assertEquals(before, mailKept())
        net.answer = { _, _, _ -> noAccounts() }
        assertEquals(MailTrouble.NO_MAILBOX, (mail.session(listOf(me), fresh = true) as MailResult.Failed).why)
        assertTrue(mailKept().isEmpty())
        assertEquals("kept", Safe(app).get("erp-thing"))
    }

    @Test
    fun aWrongReturnLeavesTheAttemptAndSendsNothing() {
        val mail = link()
        mail.begin()
        assertEquals(MailSignInFailure.WRONG_LINK, mail.returned(back("code=x&state=other")))
        assertTrue(net.forms.isEmpty())
        assertNull("the real return still works", mail.returned(back()))
    }

    @Test
    fun aSignInStartedForAnotherPersonIsNotFinished() {
        val mail = link()
        mail.begin()
        who = "someone@example.com"
        assertEquals(MailSignInFailure.NOT_EXPECTED, mail.returned(back()))
        assertTrue(net.forms.isEmpty())
        assertFalse(mail.signedIn)
    }

    @Test
    fun aLostTokenAnswerKeepsNothingAndALockedAppKeepsNothing() {
        val mail = link()
        mail.begin()
        net.token = { Reply.NoConnection("x", sent = true) }
        assertEquals(MailSignInFailure.NO_CONNECTION, mail.returned(back()))
        assertFalse(mail.signedIn)
        mail.begin()
        net.token = { good("a1", "r1") }
        net.forms.clear()
        Session.lock()
        assertEquals(MailSignInFailure.LOCKED, mail.returned(back()))
        assertEquals("Unlock the app, then sign in to mail again.", MailSignInFailure.LOCKED.sentence)
        assertTrue("nothing exchanged while locked", net.forms.isEmpty())
        Session.open(ByteArray(32) { 7 })
        assertFalse(mail.signedIn)
        // The attempt kept its 10 minutes: the same return after unlocking finishes it.
        assertNull(mail.returned(back()))
        assertTrue(mail.signedIn)
    }

    /** SF1: a wipe while a renewal is on its way: the new pair is never written, and it is revoked. */
    @Test
    fun aWipeDuringARenewalMeansNothingIsWritten() {
        val mail = link()
        signedIn(mail, until = clock + 10_000)
        val inRenewal = CountDownLatch(1)
        val release = CountDownLatch(1)
        net.token = { fields -> if ("grant_type=refresh_token" in fields) { inRenewal.countDown(); release.await(5, TimeUnit.SECONDS) }; good("a2", "r2") }
        val call = thread { mail.session(listOf(me), fresh = true) }
        assertTrue(inRenewal.await(5, TimeUnit.SECONDS))
        Safe.wipe(app) // sign-out, the key erased, another person
        release.countDown()
        call.join(5_000)
        assertTrue("nothing written after the wipe", Safe(app, Safe.MAIL).names().isEmpty())
        assertFalse(mail.signedIn)
        assertEquals(MailSignIn.REVOKE, net.forms.last().first)
        assertTrue("token=r2" in net.forms.last().second)
    }

    /** "No longer open to you" is matched to the mail sign-in that asked. */
    @Test
    fun mailboxGoneIsMatchedToItsSignIn() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        net.answer = { _, _, _ ->
            mail.forget()
            net.answer = { address, json, _ -> serve(address, json) }
            signedIn(mail)
            mail.refresh(session, "a")
            assertNotNull(mail.kept("a"))
            MailReply.Answer(403, null)
        }
        assertEquals(MailTrouble.BOX_GONE, (mail.refresh(session, "a") as MailResult.Failed).why)
        assertNotNull(mail.kept("a"))
        // Without a wipe it goes.
        net.answer = { _, _, _ -> MailReply.Answer(403, null) }
        assertEquals(MailTrouble.BOX_GONE, (mail.refresh(session, "a") as MailResult.Failed).why)
        assertNull(mail.kept("a"))
    }

    /** SF1: a wipe while a refresh is on its way: neither the session nor the recent mail is written. */
    @Test
    fun aWipeDuringARefreshMeansNothingIsWritten() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        val inCall = CountDownLatch(1)
        val release = CountDownLatch(1)
        net.answer = { a, j, _ -> inCall.countDown(); release.await(5, TimeUnit.SECONDS); serve(a, j) }
        val refresh = thread { mail.refresh(session, "a") }
        assertTrue(inCall.await(5, TimeUnit.SECONDS))
        mail.forget()
        release.countDown()
        refresh.join(5_000)
        assertTrue(Safe(app, Safe.MAIL).names().isEmpty())
        val again = CountDownLatch(1)
        signedIn(mail)
        net.answer = { a, j, _ -> again.countDown(); release.await(5, TimeUnit.SECONDS); serve(a, j) }
        val reading = thread { mail.session(listOf(me), fresh = true) }
        assertTrue(again.await(5, TimeUnit.SECONDS))
        reading.join(5_000)
        assertNotNull("a session after the wipe is kept again", Safe(app, Safe.MAIL).get(MailLink.SESSION))
    }

    @Test
    fun aRenewalDueByTheClockStoresTheNewPairBeforeUsingIt() {
        val mail = link()
        signedIn(mail, until = clock + 30_000) // within the minute before the end
        var storedWhenUsed: Tokens? = null
        net.token = { good("a2", "r2") }
        net.answer = { a, j, bearer -> storedWhenUsed = Tokens.parse(Safe(app, Safe.MAIL).get(MailLink.TOKENS)); assertEquals("a2", bearer); serve(a, j) }
        assertTrue(mail.session(listOf(me)) is MailResult.Got)
        assertEquals("r2", storedWhenUsed?.refresh)
        assertTrue("the renewal sent the kept renewal", "refresh_token=r1" in net.forms.single().second)
    }

    @Test
    fun a401RenewsOnceAndASecond401EndsMailOnly() {
        val mail = link()
        signedIn(mail)
        net.token = { good("a2", "r2") }
        net.answer = { a, j, bearer -> if (bearer == "a1") MailReply.Answer(401, null) else serve(a, j) }
        assertTrue(mail.session(listOf(me)) is MailResult.Got)
        assertEquals(listOf("a1", "a2"), net.mails.map { it.third })
        // Now the mail host refuses every pair: one renewal, then mail ends; nothing of the ERP's safe is touched.
        assertTrue(Safe(app).put("erp-thing", "kept"))
        net.answer = { _, _, _ -> MailReply.Answer(401, null) }
        net.token = { good("a3", "r3") }
        assertEquals(MailTrouble.SIGNED_OUT, (mail.session(listOf(me), fresh = true) as MailResult.Failed).why)
        assertFalse(mail.signedIn)
        assertTrue(mail.ended)
        assertEquals(MailGate.ENDED, mail.gate(listOf("mail"), true, true, false))
        assertEquals("kept", Safe(app).get("erp-thing"))
    }

    @Test
    fun aRefusedRenewalEndsMailAndALostOneKeepsThePair() {
        val mail = link()
        signedIn(mail, until = clock + 10_000)
        net.token = { Reply.NoConnection("x") }
        mail.session(listOf(me))
        assertTrue("no answer: the pair is kept", mail.signedIn)
        net.token = { Reply.Answer(400, fields = mapOf("error" to "invalid_grant")) }
        mail.session(listOf(me), fresh = true)
        assertFalse(mail.signedIn)
        assertTrue(mail.ended)
    }

    @Test
    fun twoCallsAtOnceRenewOnce() {
        val mail = link()
        signedIn(mail, until = clock + 10_000)
        val inRenewal = CountDownLatch(1)
        val release = CountDownLatch(1)
        net.token = { inRenewal.countDown(); release.await(5, TimeUnit.SECONDS); good("a2", "r2") }
        val first = thread { mail.session(listOf(me), fresh = true) }
        assertTrue(inRenewal.await(5, TimeUnit.SECONDS))
        val second = thread { mail.session(listOf(me), fresh = true) }
        Thread.sleep(200)
        release.countDown()
        first.join(5000)
        second.join(5000)
        assertEquals(1, net.forms.size)
        assertTrue(net.mails.all { it.third == "a2" })
    }

    @Test
    fun aSessionOfAnotherPersonIsNotKept() {
        val mail = link()
        signedIn(mail)
        net.answer = { _, _, _ -> MailReply.Answer(200, sessionBody(user = "boss@example.com")) }
        assertEquals(MailTrouble.OTHER_PERSON, (mail.session(listOf(me)) as MailResult.Failed).why)
        assertFalse(mail.signedIn)
        // Dropped first, then revoked; nothing of it is kept.
        assertEquals(MailSignIn.REVOKE, net.forms.single().first)
        assertTrue(Safe(app, Safe.MAIL).names().isEmpty())
    }

    @Test
    fun onlyAccountsTheSessionListsAreAskedAndOneNoLongerListedDropsItsCopy() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        mail.refresh(session, "a")
        assertNotNull(mail.kept("a"))
        // Another account's name for the same copy is never read as it.
        val safe = Safe(app, Safe.MAIL)
        assertTrue(safe.put(MailLink.WINDOW + "z", safe.get(MailLink.WINDOW + "a")!!))
        assertNull(mail.kept("z"))
        val asked = net.mails.size
        assertEquals(MailTrouble.BOX_GONE, (mail.refresh(session, "z") as MailResult.Failed).why)
        assertEquals(MailTrouble.BOX_GONE, (mail.open(session, "z", "m1") as MailResult.Failed).why)
        assertEquals("nothing sent for an account not listed", asked, net.mails.size)
        assertNull(safe.get(MailLink.WINDOW + "z"))
        // The next session without account a: its copy goes.
        assertTrue(safe.put(MailLink.WINDOW + "b", safe.get(MailLink.WINDOW + "a")!!))
        net.answer = { _, _, _ -> MailReply.Answer(200, sessionBody() + ("accounts" to mapOf("b" to mapOf("name" to me, "isReadOnly" to false, "accountCapabilities" to mapOf(Jmap.MAIL to emptyMap<String, Any>()))))) }
        assertTrue(mail.session(listOf(me), fresh = true) is MailResult.Got)
        assertNull(mail.kept("a"))
        assertNotNull(safe.get(MailLink.WINDOW + "b"))
    }

    @Test
    fun anAnswerTooLargeIsSaidWithoutTheWeb() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        net.answer = { _, _, _ -> MailReply.TooBig }
        assertEquals(MailTrouble.TOO_BIG, (mail.open(session, "a", "m1") as MailResult.Failed).why)
    }

    @Test
    fun theRestOfALongMailIsItsTextPartsOwnFileInAPrivateFolderReadAPageAtATime() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        // Larger than one page, in its own charset (Latin-1: one byte a letter, read as such page by page).
        val whole = "Line one.\n" + "\u00e9".repeat(com.example.erp.core.DriveFiles.PAGE_CHARS + 10)
        val part = com.example.erp.core.TextPart(whole.take(10), html = false, blobId = "t1", size = whole.toByteArray(Charsets.ISO_8859_1).size.toLong(), charset = "ISO-8859-1")
        net.file = { file, _ -> file.writeBytes(whole.toByteArray(Charsets.ISO_8859_1)); Fetched.Whole }
        val file = (mail.restFile(session, "a", part, DriveOpen.root(app)) as MailResult.Got).value
        assertTrue(net.files.single().first.contains("/t1/"))
        val first = textPage(file, 0, Jmap.charset(part.charset))!!
        val second = textPage(file, 1, Jmap.charset(part.charset))!!
        assertTrue(first.second)
        assertFalse(second.second)
        assertEquals(whole, first.first + second.first)
        // Deleted with its folder when the mail goes; every lock and wipe sweeps the root as well.
        file.parentFile!!.deleteRecursively()
        assertTrue(DriveOpen.root(app).walkTopDown().none { it.isFile })
        net.file = { f, _ -> f.writeBytes(ByteArray(3)); Fetched.Lost("SocketException") }
        assertEquals(MailTrouble.NO_CONNECTION, (mail.restFile(session, "a", part, DriveOpen.root(app)) as MailResult.Failed).why)
        assertTrue("a failed part leaves nothing", DriveOpen.root(app).walkTopDown().none { it.isFile })
        assertEquals(MailTrouble.TEXT_TOO_BIG, (mail.restFile(session, "a", part.copy(size = Jmap.FILE_BYTES + 1), DriveOpen.root(app)) as MailResult.Failed).why)
        assertEquals(MailTrouble.UNREADABLE, (mail.restFile(session, "a", part.copy(blobId = ""), DriveOpen.root(app)) as MailResult.Failed).why)
    }

    @Test
    fun theRecentMailIsKeptSealedAndLaterRefreshesAskForChangesOnly() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        assertEquals(listOf("m1"), (mail.refresh(session, "a") as MailResult.Got).value.mails.map { it.id })
        assertFalse(Safe(app, Safe.MAIL).sealed(MailLink.WINDOW + "a")!!.contains("Pour checklist"))
        val after = (mail.refresh(session, "a") as MailResult.Got).value
        assertEquals(listOf("m2", "m1"), after.mails.map { it.id })
        @Suppress("UNCHECKED_CAST")
        val asked = (net.mails.last().second!!["methodCalls"] as List<List<Any?>>).map { it[0] }
        assertTrue("Email/changes" in asked)
        assertEquals("e2", mail.kept("a")!!.state)
        // Locked: nothing kept can be read.
        Session.lock()
        assertNull(mail.kept("a"))
    }

    @Test
    fun everyWipeTakesMailWithIt() {
        val mail = link()
        signedIn(mail)
        mail.refresh((mail.session(listOf(me)) as MailResult.Got).value, "a")
        assertNotNull(mail.kept("a"))
        Safe.wipe(app) // sign-out, another person, the key erased or made anew
        assertFalse(mail.signedIn)
        assertNull(mail.kept("a"))
        assertTrue(Safe(app, Safe.MAIL).names().isEmpty())
    }

    @Test
    fun signOutRevokesTheRenewalAfterTheWipe() {
        val mail = link()
        signedIn(mail)
        val tell = mail.beforeSignOut()
        Safe.wipe(app)
        tell()
        assertEquals(MailSignIn.REVOKE, net.forms.single().first)
        assertTrue("token=r1" in net.forms.single().second)
    }

    @Test
    fun anAttachmentIsFetchedWholeIntoTheOpenedFilesFolderOnly() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        val got = (mail.file(session, "a", pdf, DriveOpen.root(app)) as MailResult.Got).value
        assertEquals("plan.pdf", got.name)
        assertEquals(DriveOpen.root(app).canonicalPath, got.parentFile!!.parentFile!!.canonicalPath)
        assertTrue(PDF.contentEquals(got.readBytes()))
        // The session's own download address, on the mail host, with the mail sign-in.
        assertEquals("https://$mailHost/jmap/download/a/blob-1/plan.pdf?type=application%2Fpdf" to "a1", net.files.single())
        // Closing the viewer, a lock, a start or any wipe empties it (DriveOpen.sweep, F14).
        DriveOpen.sweep(app)
        assertFalse(opened.exists())
    }

    @Test
    fun anAttachmentNotShownOrTooBigIsNeverFetched() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        val exe = com.example.erp.core.MailAttachment("b", "bill.exe", "application/x-msdownload", 10)
        assertEquals(MailTrouble.FILE_NOT_SHOWN, (mail.file(session, "a", exe, DriveOpen.root(app)) as MailResult.Failed).why)
        assertEquals(MailTrouble.FILE_TOO_BIG, (mail.file(session, "a", pdf.copy(size = Jmap.FILE_BYTES + 1), DriveOpen.root(app)) as MailResult.Failed).why)
        assertEquals(MailTrouble.BOX_GONE, (mail.file(session, "z", pdf, DriveOpen.root(app)) as MailResult.Failed).why)
        assertTrue(net.files.isEmpty())
    }

    @Test
    fun aFailedAttachmentLeavesNothingAndA401RenewsOnce() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        for ((answer, why) in listOf(
            Fetched.Lost("SocketException") to MailTrouble.NO_CONNECTION, Fetched.Lost("cut short") to MailTrouble.FILE_DAMAGED,
            Fetched.Damaged to MailTrouble.FILE_DAMAGED, Fetched.Refused(404, null) to MailTrouble.GONE, Fetched.Refused(503, null) to MailTrouble.FAILED,
            Fetched.Unsafe(clock = true) to MailTrouble.CLOCK,
        )) {
            net.file = { part, _ -> part.writeBytes(PDF); answer }
            assertEquals(answer.toString(), why, (mail.file(session, "a", pdf, DriveOpen.root(app)) as MailResult.Failed).why)
            assertTrue("nothing stays after $answer", opened.listFiles().orEmpty().isEmpty())
        }
        net.files.clear()
        net.token = { good("a2", "r2") }
        net.file = { part, bearer -> if (bearer == "a1") Fetched.Refused(401, null) else { part.writeBytes(PDF); Fetched.Whole } }
        assertTrue(mail.file(session, "a", pdf, DriveOpen.root(app)) is MailResult.Got)
        assertEquals(listOf("a1", "a2"), net.files.map { it.second })
    }

    @Test
    fun aFileWhoseFirstBytesAreNotItsKindIsDeleted() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        net.file = { part, _ -> part.writeBytes("<html>not a pdf</html>".toByteArray()); Fetched.Whole }
        assertEquals(MailTrouble.CANNOT_SHOW, (mail.file(session, "a", pdf.copy(size = 22), DriveOpen.root(app)) as MailResult.Failed).why)
        assertTrue("its folder is deleted", opened.listFiles().orEmpty().isEmpty())
    }

    @Test
    fun aWipeWhileAnAttachmentComesKeepsNothingOfIt() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        val inCall = CountDownLatch(1)
        val release = CountDownLatch(1)
        net.file = { part, _ -> part.writeBytes(PDF); inCall.countDown(); release.await(5, TimeUnit.SECONDS); Fetched.Whole }
        var result: MailResult<java.io.File>? = null
        val fetching = thread { result = mail.file(session, "a", pdf, DriveOpen.root(app)) }
        assertTrue(inCall.await(5, TimeUnit.SECONDS))
        Safe.wipe(app) // sign-out, another person, the key erased
        release.countDown()
        fetching.join(5_000)
        assertEquals(MailTrouble.SIGNED_OUT, (result as MailResult.Failed).why)
        assertTrue(opened.listFiles().orEmpty().isEmpty())
    }

    /** The lock's one sweep can miss an attachment on its way: it is not handed on, and nothing of it stays. */
    @Test
    fun aLockWhileAnAttachmentComesKeepsNothingOfIt() {
        val mail = link()
        signedIn(mail)
        val session = (mail.session(listOf(me)) as MailResult.Got).value
        net.file = { part, _ -> part.writeBytes(PDF); Session.lock(); Fetched.Whole }
        assertEquals(MailTrouble.SIGNED_OUT, (mail.file(session, "a", pdf, DriveOpen.root(app)) as MailResult.Failed).why)
        assertTrue(opened.listFiles().orEmpty().isEmpty())
    }

    @Test
    fun aWipeForgetsTheEndingAndTheNote() {
        val mail = link()
        signedIn(mail)
        net.answer = { _, _, _ -> MailReply.Answer(401, null) }
        net.token = { Reply.Answer(400, fields = mapOf("error" to "invalid_grant")) }
        mail.session(listOf(me), fresh = true)
        assertTrue(mail.ended)
        mail.note = MailSignInFailure.TOO_LATE
        mail.forget()
        assertFalse(mail.ended)
        assertNull(mail.note)
    }

    @Test
    fun aBuildWithoutTheMailValuesSaysOpenOnTheWeb() {
        val mail = MailLink(app, config.copy(clientId = ""), net, running = { clock }, user = { who })
        assertEquals(MailGate.NOT_SET_UP, mail.gate(listOf("mail"), true, true, false))
        assertNull(mail.begin())
        assertEquals(MailGate.NOT_SET_UP, link(http = null).gate(listOf("mail"), true, true, false))
    }
}
