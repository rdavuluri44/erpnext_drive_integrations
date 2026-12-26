package com.example.erp.app

import android.content.Context
import android.os.Looper
import com.example.erp.core.Asserted
import com.example.erp.core.AuthFlow
import com.example.erp.core.ChatConnect
import com.example.erp.core.ChatSignInConfig
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.Door
import com.example.erp.core.FlowRefusal
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.MailSignIn
import com.example.erp.core.MailSignInConfig
import com.example.erp.core.Page
import com.example.erp.core.Reply
import com.example.erp.core.SignIn
import com.example.erp.core.SignInConfig
import com.example.erp.core.Tracer
import com.example.erp.core.WebAuthn
import java.net.CookieManager
import java.net.URI
import java.util.concurrent.CopyOnWriteArrayList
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
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * P392: the chat and mail rounds around the ERP's own sign-in: a real [Account], [SignupStore] and [KeyFlow]; the ERP, the
 * sign-in service and the chat sign-in service are stand-ins at the connection. What a round is like inside is
 * RoundWalkTest's; here: when it runs, that `back` always comes, and that it never touches the ERP's sign-in (A1).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class OneSignInTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val web = "https:" + "//"
    private val erpHost = "erp.example.invalid"
    private val sso = web + "sso.example.invalid"
    private val chatBase = web + "chat-auth.example.invalid"
    private val chat = ChatSignInConfig("$chatBase/", "chat-client", "$web$erpHost/chat-signed-in")
    private val mail = MailSignInConfig(sso, "mail-client", erpHost, "/mail-signed-in", web + "mail.example.invalid/jmap")
    private val scope = KeyScope.of("sso.example.invalid")!!
    private val person = "a@example.com"
    private val state = "c3RhdGUtb2YtdGhpcy1vbmU"
    private val chatAddress = "$chatBase/authorize?" + SignIn.form(linkedMapOf(
        "client_id" to "chat-client", "redirect_uri" to chat.returnLink, "response_type" to "code", "scope" to "urn:matrix:client:api:* urn:matrix:client:device:AbCdEfGhIj", "state" to state,
        "code_challenge" to SignIn.challenge("v".repeat(43)), "code_challenge_method" to "S256",
    ))
    private val mailAddress = MailSignIn.authorise(mail, state, "w".repeat(43))!!
    private val oneAccount = Account::class.java.getDeclaredField("one").apply { isAccessible = true }
    private val oneBefore = oneAccount.get(null)
    private val settingsBefore = SettingsInUse.now

    // ---- the ERP ----
    private val erpAsked = CopyOnWriteArrayList<Pair<String, String>>()
    @Volatile private var bootstrap: () -> Reply = { start() }
    @Volatile private var renewal: Reply = Reply.Answer(401, fields = mapOf("code" to "sign_in_ended"))
    private var issued = 0

    private fun start(user: String = person, vararg more: Pair<String, String?>) = Reply.Answer(200, fields = mapOf(
        "user" to user, "full_name" to "Person", "has_mailbox" to "true", "chat_name" to "name", "sites" to "[]", "check_in_sites" to "[]",
        "contract" to SignIn.KNOWN_CONTRACTS.first(), "minimum_app_version" to "0.0.0",
    ) + more)

    private inner class Erp(base: String) : HttpTransport(base, "0.1.0") {
        override fun form(method: String, fields: String, trackingId: String, bearer: String?, streamed: Boolean): Reply {
            erpAsked += method to fields
            if (method != SignIn.TOKEN) return Reply.Answer(200)
            if ("grant_type=refresh_token" in fields) return renewal
            issued++
            return Reply.Answer(200, fields = mapOf("access_token" to "erp-access-$issued", "refresh_token" to "erp-refresh-$issued", "token_type" to "Bearer", "expires_in" to "3600"))
        }

        override fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean, start: Boolean, go: () -> Boolean): Reply {
            erpAsked += method to args.toString()
            return if (method == SignIn.BOOTSTRAP) bootstrap() else Reply.Answer(200)
        }
    }

    // ---- the sign-in service and the chat sign-in service ----
    private class Hop(val address: String, val json: Map<String, Any?>?, val form: String?, val jar: CookieManager, val cookies: Int)

    private val hops = CopyOnWriteArrayList<Hop>()

    /** What a round's authorize answers with a session; null: the return, as it should. */
    @Volatile private var authorize: ((chat: Boolean) -> Page?)? = null

    /** The body of the login flow's first answer in place of a signature question; null: the question. */
    @Volatile private var refused: String? = null
    @Volatile private var held: CountDownLatch? = null
    @Volatile private var signedIn = true

    private inner class Services(base: String) : HttpTransport(base, "0.1.0", sso) {
        private val chats = base == chatBase

        override fun hop(jar: CookieManager, address: String, json: Map<String, Any?>?, enrol: Boolean): Page = throw AssertionError("a round uses roundHop")

        override fun roundHop(jar: CookieManager, address: String, json: Map<String, Any?>?, form: String?, go: () -> Boolean): Page? {
            hops += Hop(address, json, form, jar, jar.cookieStore.cookies.size)
            held?.await(60, TimeUnit.SECONDS) // longer than [until]: only the end itself brings `back`
            val page = page(URI(address), json)
            synchronized(jar) { if (go()) keepCookies(jar, URI(address), mapOf("Set-Cookie" to listOf("late=1; Secure; Path=/"))) }
            return page
        }

        private fun page(uri: URI, json: Map<String, Any?>?): Page? = when {
            uri.rawPath.startsWith("/api/v3/flows/executor/") -> when (json?.get("component")) {
                null -> refused?.let { Page(200, null, mapOf("component" to "ak-stage-access-denied", "error_message" to it)) }
                    ?: Page(200, null, mapOf("component" to AuthFlow.IDENTIFY))
                AuthFlow.IDENTIFY -> Page(200, null, mapOf(
                    "component" to AuthFlow.VALIDATE,
                    "device_challenges" to listOf(mapOf("device_class" to "webauthn", "challenge" to mapOf("rpId" to "sso.example.invalid", "challenge" to WebAuthn.b64url(ByteArray(32) { 7 }), "allowCredentials" to emptyList<Any>()))),
                ))
                else -> {
                    signedIn = true
                    Page(200, null, mapOf("component" to AuthFlow.REDIRECT, "to" to if (chats) chatAddress else mailAddress))
                }
            }
            !signedIn -> Page(302, "$sso/if/flow/sign-in/?next=%2Fx", null)
            authorize != null -> authorize!!(chats)
            else -> Page(302, (if (chats) chat.returnLink else mail.asSignIn.returnAddress) + "?code=the-code&state=$state", null)
        }
    }

    private lateinit var account: Account
    private lateinit var one: OneSignIn
    private val timers = CopyOnWriteArrayList<Pair<Long, () -> Unit>>()
    private val backs = CopyOnWriteArrayList<Pair<OneSignIn.Service, String?>>()
    private val chain = CopyOnWriteArrayList<Thread>()

    private fun oneSignIn(chainMs: Long = OneSignIn.CHAIN_MS) = OneSignIn(
        account, scope, sso, { SignupStore(app).name }, { ChatConnect.chatName(account.keptStart()) }, chat, mail, { base, signIn ->
            assertEquals(sso, signIn)
            Services(base)
        },
        main = { it() }, worker = { block -> chain += thread { block() } }, later = { ms, block -> timers += ms to block }, chainMs = chainMs,
    )

    @Before
    fun begin() {
        Account.reportsContact = ""
        app.getSharedPreferences(SignupStore.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        account = Account(app, SignInConfig(web + erpHost, "client-1", erpHost, "/signed-in"), "0.1.0", PhoneLock(app), Tracer(), transport = { base, _ -> Erp(base) })
        oneAccount.set(null, account)
        SignupStore(app).apply { making(person, ByteArray(32) { 5 }); taken() }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
        Session.open(ByteArray(32) { 7 })
        one = oneSignIn()
    }

    @After
    fun end() {
        held?.countDown()
        chain.forEach { it.join(10_000) }
        Session.lock()
        ChatStore.forget(app)
        SettingsInUse.now = settingsBefore
        Account.reportsContact = BuildConfig.REPORTS_CONTACT
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().clear().commit()
        oneAccount.set(null, oneBefore)
        synchronized(app) { shadowOf(Looper.getMainLooper()).idle() }
    }

    private fun param(address: String, name: String) = address.substringAfter("?").split("&").first { it.startsWith("$name=") }.substringAfter("=")

    /** The ERP's own sign-in, through [Account]'s real way; [jar]: its cookies, handed over as [SignupDesk] does. */
    private fun erpSignsIn(jar: SignInJar? = cookies()): SignInJar? {
        val address = account.begin()!!
        jar?.let(one::keep)
        account.returned("$web$erpHost/signed-in?code=code-1&state=" + param(address, "state"))
        assertTrue("${account.door}", account.door is Door.In)
        return jar
    }

    private fun cookies() = SignInJar().also { keepCookies(it.cookies, URI("$sso/"), mapOf("Set-Cookie" to listOf("authentik_session=s1; Secure; Path=/"))) }
    private fun empty(jar: CookieManager) = jar.cookieStore.cookies.isEmpty()

    /** A service's own sign-in as part 2 makes it: the walk off the main thread, `done` after its `back`. */
    private fun round(service: OneSignIn.Service, due: () -> Boolean = { true }) = OneSignIn.Round(service, due) { walk, done ->
        thread { walk(if (service == OneSignIn.Service.CHAT) chatAddress else mailAddress) { backs += service to it; done() } }
    }

    private val both get() = listOf(round(OneSignIn.Service.MAIL), round(OneSignIn.Service.CHAT))

    private fun until(what: String, check: () -> Boolean) {
        val end = System.nanoTime() + 10_000_000_000
        while (!check()) {
            assertTrue(what, System.nanoTime() < end)
            Thread.sleep(5)
        }
    }

    /** Everything a round must never change (A1), read as it lies on the phone and in memory. */
    private fun erpSignIn() = listOf(
        account.door, account.signInNumber, account.user, account.waiting,
        app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).all.toMap(),
        app.getSharedPreferences(SignupStore.FILE, Context.MODE_PRIVATE).all.toMap(),
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).all.toMap(),
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).all.toMap(),
        PhoneLock.hasKey(app),
    )

    /** The app's own calls go on (its reports, its faces): none is a sign-in, and none carries anything of a round. */
    private fun nothingToTheErpSince(before: Int) {
        val since = erpAsked.drop(before)
        assertTrue(since.none { it.first == SignIn.TOKEN || it.first == SignIn.AUTHORISE })
        for (word in listOf("the-code", state, "mail-client", "chat-client", "mail-access", "mail-refresh")) assertTrue(word, since.none { word in it.second })
    }

    private val signature = Asserted(ByteArray(16) { 1 }, "{}".toByteArray(), ByteArray(37), ByteArray(64), ByteArray(32) { 6 })

    /** One tapped round to its end; [answer]: what the fingerprint question comes to. */
    private fun tap(service: OneSignIn.Service, asked: MutableList<GetRequest> = mutableListOf(), answer: KeyOutcome<Asserted> = KeyOutcome.Done(signature)): String? {
        backs.clear()
        signedIn = false
        one.tapped(service) { request, done -> asked += request; done(answer) }(if (service == OneSignIn.Service.CHAT) chatAddress else mailAddress) { backs += service to it }
        until("back always comes") { backs.isNotEmpty() }
        return backs.single().second
    }

    /** The ERP's refusal texts, as its flow API says them, by what the app makes of each. */
    private val refusals = mapOf(
        FlowRefusal.INVITATION to "APP_KEY_INVITATION_REFUSED: no", FlowRefusal.KEY to "APP_KEY_REFUSED: no", FlowRefusal.SIGN_IN to "APP_KEY_SIGNIN_REFUSED: no",
        FlowRefusal.PROVIDER to "APP_KEY_PROVIDER_REFUSED: no", FlowRefusal.INVITE_UNKNOWN to "Invalid invite/invite not found",
        FlowRefusal.NO_KEY to "No (allowed) MFA authenticator configured.", FlowRefusal.SUSPENDED to "APP_KEY_SUSPENDED: no",
        FlowRefusal.SESSION to "APP_KEY_SESSION_REFUSED: no", FlowRefusal.OTHER to "Something else",
    )

    @Test
    fun oneFingerprintThenMailAndThenChatSignInWithTheSameCookies() {
        val jar = erpSignsIn()!!
        val before = erpSignIn()
        val erp = erpAsked.size
        one.afterStart(both)
        until("both") { backs.size == 2 && jar.over }
        assertEquals(listOf(
            OneSignIn.Service.MAIL to mail.asSignIn.returnAddress + "?code=the-code&state=$state",
            OneSignIn.Service.CHAT to chat.returnLink + "?code=the-code&state=$state",
        ), backs.toList())
        assertTrue("the ERP sign-in's own cookies", hops.all { it.jar === jar.cookies && it.cookies > 0 })
        assertTrue("then they are gone", empty(jar.cookies))
        assertEquals("the ERP's sign-in is untouched", before, erpSignIn())
        nothingToTheErpSince(erp)
    }

    @Test
    fun theRoundsRunOnceAndOnlyWhereTheyAreDue() {
        erpSignsIn()
        one.afterStart(listOf(round(OneSignIn.Service.MAIL, due = { false }), round(OneSignIn.Service.CHAT)))
        until("chat") { backs.size == 1 }
        chain.toList().forEach { it.join(10_000) }
        assertEquals(OneSignIn.Service.CHAT, backs.single().first)
        account.start()
        one.afterStart(both) // the next start answers: no cookies, no round
        one.afterStart(both)
        chain.toList().forEach { it.join(10_000) }
        assertEquals(1, backs.size)
    }

    /** Point 4 of the plan's meeting place: mail's failure does not stop chat's. */
    @Test
    fun mailsFailureLeavesChatItsRound() {
        erpSignsIn()
        authorize = { chats -> if (chats) Page(302, chat.returnLink + "?code=c&state=$state", null) else null }
        one.afterStart(both)
        until("both") { backs.size == 2 }
        assertEquals(listOf(OneSignIn.Service.MAIL to null, OneSignIn.Service.CHAT to chat.returnLink + "?code=c&state=$state"), backs.toList())
    }

    @Test
    fun aPhoneAlreadySignedInNoticesNothing() {
        erpSignsIn(jar = null) // as after an update: a sign-in without kept cookies
        Session.lock()
        Session.open(ByteArray(32) { 7 })
        assertTrue(account.opened())
        account.start()
        val before = erpSignIn()
        one.afterStart(both.map { r -> OneSignIn.Round(r.service, { throw AssertionError("not even asked") }, r.signIn) })
        chain.toList().forEach { it.join(10_000) }
        assertTrue(hops.isEmpty() && backs.isEmpty())
        assertEquals(before, erpSignIn())
        assertTrue(SignupStore(app).enrolled)
    }

    @Test
    fun theRoundsStartOnlyAfterTheErpTokensAreStored() {
        // The start answer never came: nobody is known, so nothing starts, and the cookies go.
        val address = account.begin()!!
        val jar = cookies()
        one.keep(jar)
        bootstrap = { Reply.NoConnection("no signal") }
        account.returned("$web$erpHost/signed-in?code=code-1&state=" + param(address, "state"))
        assertTrue(account.waiting)
        one.afterStart(both)
        until("over") { jar.over }
        assertTrue(hops.isEmpty() && backs.isEmpty())
        // With it: the pair lies in the safe before the first request of a round leaves.
        bootstrap = { start() }
        authorize = { chats ->
            assertNotNull("stored first", Safe(app).get(Account.TOKENS))
            assertFalse(account.waiting)
            Page(302, (if (chats) chat.returnLink else mail.asSignIn.returnAddress) + "?code=c&state=$state", null)
        }
        erpSignsIn()
        one.afterStart(both)
        until("both") { backs.size == 2 }
        assertTrue(backs.all { it.second != null })
    }

    @Test
    fun aSignatureAskedInTheAutomaticRoundEndsItQuietly() {
        val jar = erpSignsIn()!!
        val before = erpSignIn()
        signedIn = false // the service forgot the session: a login page
        one.afterStart(both)
        until("both") { backs.size == 2 && jar.over }
        assertTrue(backs.all { it.second == null })
        assertTrue("the login flow is never entered", hops.none { "/flows/" in it.address })
        assertEquals(before, erpSignIn())
    }

    @Test
    fun aTapIsOneFingerprintWithFreshCookies() {
        erpSignsIn(jar = null)
        for (service in OneSignIn.Service.entries) {
            val asked = mutableListOf<GetRequest>()
            hops.clear()
            assertNotNull("$service", tap(service, asked))
            assertEquals("exactly one signature", 1, asked.size)
            assertEquals("fresh cookies", 0, hops.first().cookies)
            assertTrue("gone afterwards", empty(hops.first().jar))
        }
    }

    @Test
    fun aNewSignInHasAFreshJar() {
        val first = cookies()
        val second = cookies()
        one.keep(first)
        one.keep(second)
        assertTrue("an earlier sign-in's cookies are over", first.over && empty(first.cookies))
        assertFalse(second.over)
        assertFalse("nothing in common", first.cookies === second.cookies || first.cookies.cookieStore === second.cookies.cookieStore)
        assertEquals("SignInJar(…)", second.toString())
    }

    /** A1, the most important rule: whatever the service answers and whatever becomes of the fingerprint question. */
    @Test
    fun aFailedChatOrMailRoundLeavesTheErpSignedInAndTheKeyKept() {
        erpSignsIn(jar = null)
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().putString("a-key", "its record").commit()
        val before = erpSignIn()
        val erp = erpAsked.size
        assertEquals("every refusal", FlowRefusal.entries.toSet(), refusals.keys)
        for (service in OneSignIn.Service.entries) {
            for ((refusal, text) in refusals) {
                refused = text
                assertNull("$service $refusal", tap(service))
                assertEquals("$service $refusal", before, erpSignIn())
            }
            refused = null
            for (outcome in listOf(KeyOutcome.Cancelled, KeyOutcome.Gone, KeyOutcome.NotNamed, KeyOutcome.AlreadyRegistered, KeyOutcome.NotSupported) +
                listOf(AppKey.NO_COUNT, AppKey.DAMAGED, AppKey.NOT_KEPT).map { KeyOutcome.Trouble(it) }) {
                assertNull("$service $outcome", tap(service, answer = outcome))
                assertEquals("$service $outcome", before, erpSignIn())
            }
            authorize = { null } // no answer at all
            assertNull(tap(service))
            authorize = null
            assertEquals(before, erpSignIn())
        }
        nothingToTheErpSince(erp)
    }

    /**
     * The owner's side, 24 December 2026 (#225): the services refuse with a 200 access-denied PAGE, not with a redirect, the
     * suspended person and the ended session too: that ends only this round.
     */
    @Test
    fun aRefusalAsAPageEndsOnlyThatRound() {
        for (text in listOf("APP_KEY_SUSPENDED", "APP_KEY_SESSION_REFUSED", "Permission denied")) {
            val jar = erpSignsIn()!!
            val before = erpSignIn()
            backs.clear()
            authorize = { Page(200, null, null, "<!DOCTYPE html><html><body><h1>Permission denied</h1><p>$text: no</p></body></html>") }
            one.afterStart(both)
            until("both") { backs.size == 2 && jar.over }
            assertTrue(text, backs.all { it.second == null })
            assertEquals("$text: the ERP's tokens, the key and the door", before, erpSignIn())
            for (service in OneSignIn.Service.entries) {
                assertNull(tap(service))
                assertEquals("$text tapped", before, erpSignIn())
            }
            signedIn = true
            authorize = null
        }
    }

    /**
     * Every end of a round (B4): `back(null)` comes at once while the request still waits, the cookies are gone, and the
     * late answer neither fills them again nor is handed over.
     */
    private fun ends(what: String, event: (SignInJar) -> Unit) {
        for (tapped in listOf(false, true)) {
            hops.clear()
            backs.clear()
            bootstrap = { start() }
            one = oneSignIn()
            Session.open(ByteArray(32) { 7 })
            if (SignupStore(app).name == null) SignupStore(app).making(person, ByteArray(32) { 5 })
            app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
            val jar = erpSignsIn()!!
            signedIn = true
            held = CountDownLatch(1)
            if (tapped) {
                one.tapped(OneSignIn.Service.MAIL) { _, _ -> throw AssertionError("no question") }(mailAddress) { backs += OneSignIn.Service.MAIL to it }
            } else {
                one.afterStart(both)
            }
            until("$what: on its way") { hops.size == 1 }
            event(jar)
            until("$what (tapped $tapped): back comes though the request still waits") { backs.isNotEmpty() }
            val used = hops.single().jar
            until("$what: the cookies are gone") { empty(used) }
            held!!.countDown()
            held = null
            chain.toList().forEach { it.join(10_000) }
            assertEquals("$what: once, with nothing, and no further round", listOf(OneSignIn.Service.MAIL to null), backs.toList())
            assertEquals("$what: no further request", 1, hops.size)
            assertTrue("$what: the late answer puts no cookie back", empty(used))
        }
    }

    @Test
    fun theLockEndsARound() = ends("the lock") { Session.lock() }

    @Test
    fun theTapOnSignOutEndsARound() = ends("the tap on Sign out") {
        assertTrue(account.beginSignOut())
        account.signOutEnded()
        shadowOf(Looper.getMainLooper()).idle()
    }

    @Test
    fun aWipeEndsARound() = ends("the wipe") { account.signOut() }

    @Test
    fun anotherPersonEndsARound() = ends("another person") { assertTrue(account.forgetEarlier("someone.else")) }

    private fun refusedStart(code: String, status: Int = 401) = Reply.Answer(status, "No.", mapOf("code" to code))

    @Test
    fun theServerEndingTheSignInEndsARound() = ends("sign_in_ended") {
        bootstrap = { refusedStart("") }
        account.start()
        assertTrue("${account.door}", account.door is Door.Out)
    }

    @Test
    fun anAccountSwitchedOffEndsARound() = ends("account_disabled") {
        bootstrap = { refusedStart("account_disabled") }
        account.start()
        assertTrue("${account.door}", account.door is Door.Out)
    }

    @Test
    fun anAccountThatMayNotUseTheAppEndsARound() = ends("no_access") {
        bootstrap = { refusedStart("no_access", 403) }
        account.start()
        assertTrue("${account.door}", account.door is Door.Stuck)
    }

    @Test
    fun tenMinutesEndARound() = ends("10 minutes") { timers.filter { it.first == OneSignIn.KEEP_MS }.forEach { it.second() } }

    /** The 60 seconds are the automatic rounds'; a tapped one waits for a finger and has the 10 minutes. */
    @Test
    fun theAutomaticRoundsEndTogetherAfterTheirTime() {
        assertEquals(60_000L, OneSignIn.CHAIN_MS)
        one = oneSignIn(chainMs = 200)
        val jar = erpSignsIn()!!
        held = CountDownLatch(1)
        one.afterStart(both)
        until("back though the request still waits") { backs.isNotEmpty() }
        until("over") { jar.over && empty(jar.cookies) }
        held!!.countDown()
        chain.toList().forEach { it.join(10_000) }
        assertEquals("chat's round does not begin", listOf(OneSignIn.Service.MAIL to null), backs.toList())
        assertEquals(1, hops.size)
    }

    /** B2: the sign-in's number moved on in another way than the events above: the round's answer is not used. */
    @Test
    fun aRoundOfAnEarlierSignInIsNeverUsed() {
        erpSignsIn(jar = null)
        authorize = {
            Account::class.java.getDeclaredField("generation").apply { isAccessible = true }.let { it.setInt(account, it.getInt(account) + 1) }
            Page(302, mail.asSignIn.returnAddress + "?code=c&state=$state", null)
        }
        assertNull(tap(OneSignIn.Service.MAIL))
    }

    @Test
    fun theJarIsEmptyAfterSuccessFailureLockWipeAndTenMinutes() {
        val ended = mapOf<String, (SignInJar) -> Unit>(
            "success" to { one.afterStart(both) }, "failure" to { authorize = { null }; one.afterStart(both) }, "the lock" to { Session.lock() },
            "the wipe" to { account.signOut() }, "10 minutes" to { timers.last().second() },
        )
        for ((why, event) in ended) {
            Session.open(ByteArray(32) { 7 })
            authorize = null
            app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString(PhoneLock.WRAPPED, "a-locked-data-key").commit()
            val jar = erpSignsIn()!!
            assertFalse(empty(jar.cookies))
            event(jar)
            until(why) { jar.over && empty(jar.cookies) }
        }
        Session.lock()
        val late = cookies()
        one.keep(late)
        assertTrue("locked meanwhile: not kept at all", late.over && empty(late.cookies))
    }

    /** Nothing of a round is on the phone's storage: not a cookie, a code, a state or an address. */
    @Test
    fun nothingOfARoundIsKeptOnThePhone() {
        erpSignsIn()
        one.afterStart(both)
        until("both") { backs.size == 2 }
        val files = app.dataDir.walkTopDown().filter { it.isFile }.map { it.readBytes().toString(Charsets.ISO_8859_1) }.toList()
        assertTrue(files.isNotEmpty())
        for (word in listOf("authentik_session", "the-code", state, "chat-auth.example.invalid")) assertTrue(word, files.none { word in it })
    }

    @Test
    fun withoutAChatNameOrABelievedAddressNothingIsAsked() {
        bootstrap = { start(more = arrayOf("chat_name" to null)) }
        erpSignsIn(jar = null)
        assertNull("no chat name", tap(OneSignIn.Service.CHAT))
        bootstrap = { start() }
        account.start()
        for (bad in listOf(chatAddress.replace("S256", "plain"), chatAddress.replace("chat-auth.", "other."), "")) {
            backs.clear()
            one.tapped(OneSignIn.Service.CHAT) { _, _ -> throw AssertionError("no question") }(bad) { backs += OneSignIn.Service.CHAT to it }
            until("back") { backs.size == 1 }
            assertNull(backs.single().second)
        }
        assertTrue("not one request", hops.isEmpty())
    }

    @Test
    fun allThreeAddressesAreGetWithS256AndOneChallenge() {
        val erp = account.begin()!!
        val addresses = listOf(erp, mailAddress, chatAddress)
        for (address in addresses) {
            assertEquals(address.substringBefore('?'), 1, Regex("[?&]code_challenge=[A-Za-z0-9_-]{43}(?=&|$)").findAll(address).count())
            assertEquals("S256", param(address, "code_challenge_method"))
            assertFalse("never the proof itself", "code_verifier" in address || "client_secret" in address)
        }
        assertEquals("each its own", 3, addresses.map { param(it, "code_challenge") }.toSet().size)
        assertEquals("each its own client", 3, addresses.map { param(it, "client_id") }.toSet().size)
        erpSignsIn()
        one.afterStart(both)
        until("both") { backs.size == 2 }
        assertEquals("fetched as the service made it", listOf(mailAddress, chatAddress), hops.map { it.address })
        assertTrue("with GET", hops.all { it.json == null && it.form == null })
    }

    /** Mail's own real sign-in on the walk: its code goes with its proof and client to the sign-in service only. */
    @Test
    fun mailAndChatEachSendTheirOwnProofAndNoTokenGoesToTheErp() {
        val exchanged = CopyOnWriteArrayList<Pair<String, String>>()
        val link = MailLink(app, mail, object : HttpTransport(web + "mail.example.invalid", signIn = sso) {
            override fun signInForm(path: String, fields: String): Reply {
                exchanged += path to fields
                return Reply.Answer(200, fields = mapOf("access_token" to "mail-access", "refresh_token" to "mail-refresh", "token_type" to "Bearer", "expires_in" to "300"))
            }
        }, { 1_000L }, { account.user })
        erpSignsIn()
        val erp = erpAsked.size
        var sent = ""
        authorize = { chats ->
            val asked = hops.last().address
            if (!chats) sent = asked
            Page(302, (if (chats) chat.returnLink else mail.asSignIn.returnAddress) + "?code=the-code&state=" + param(asked, "state"), null)
        }
        val order = CopyOnWriteArrayList<String>()
        one.afterStart(listOf(
            OneSignIn.Round(OneSignIn.Service.MAIL, { true }) { walk, done -> link.signIn(walk) { order += "mail done, stored ${link.signedIn}"; done() } },
            OneSignIn.Round(OneSignIn.Service.CHAT, { order += "chat begins"; true }) { walk, done -> thread { walk(chatAddress) { backs += OneSignIn.Service.CHAT to it; done() } } },
        ))
        until("both") { backs.size == 1 }
        assertEquals("chat after mail's own exchange", listOf("mail done, stored true", "chat begins"), order.toList())
        val (path, fields) = exchanged.single()
        assertEquals(MailSignIn.TOKEN, path)
        assertEquals("the proof of its own address", param(sent, "code_challenge"), SignIn.challenge(param("?$fields", "code_verifier")))
        assertEquals("mail-client", param("?$fields", "client_id"))
        assertEquals("authorization_code", param("?$fields", "grant_type"))
        assertNotNull(backs.single().second)
        nothingToTheErpSince(erp)
        assertTrue("the ERP's own exchange named only its own client", erpAsked.filter { it.first == SignIn.TOKEN }.all { "client-1" in it.second && "mail-client" !in it.second })
        link.forget()
    }

    @Test
    fun noPasswordGrantAndNoRegistrationCallInAnyRound() {
        erpSignsIn()
        one.afterStart(both)
        until("both") { backs.size == 2 }
        OneSignIn.Service.entries.forEach { tap(it) }
        val said = hops.map { it.address + " " + it.json + " " + it.form } + erpAsked.map { it.first + " " + it.second }
        assertTrue(said.isNotEmpty())
        for (never in listOf("grant_type=password", "registration", "client_secret", "password=")) assertTrue(never, said.none { never in it })
        assertTrue("only the two services", hops.all { URI(it.address).host in listOf("sso.example.invalid", "chat-auth.example.invalid") })
    }

    /** The desk's own part: the cookies of the ERP's sign-in are kept only when it came back and signed in. */
    @Test
    fun theDeskHandsTheCookiesOnOnlyAfterASignInThatHolds() {
        val jars = mutableListOf<SignInJar>()
        val seen = mutableListOf<Door>()
        var back = true
        var signs: KeyOutcome<Asserted> = KeyOutcome.Done(signature)
        val keys = object : KeyAsk {
            override fun confirm(what: String, done: (Boolean, String?) -> Unit) = done(true, null)
            override fun make(request: CreateRequest, userName: String, done: (KeyOutcome<Created>) -> Unit) = done(KeyOutcome.Cancelled)
            override fun sign(request: GetRequest, done: (KeyOutcome<Asserted>) -> Unit) = done(signs)
            override fun confirmed(credentialId: ByteArray) = true
            override fun discard(credentialId: ByteArray) = true
            override fun giveUp(credentialId: ByteArray) = true
        }
        var used: CookieManager? = null
        val service = object : HttpTransport(web + erpHost, "0.1.0", sso) {
            override fun hop(jar: CookieManager, address: String, json: Map<String, Any?>?, enrol: Boolean): Page? {
                used = jar
                keepCookies(jar, URI("$sso/"), mapOf("Set-Cookie" to listOf("authentik_session=s1; Secure; Path=/")))
                return when {
                    address.startsWith(web + erpHost) && back -> Page(302, "$web$erpHost/signed-in?code=code-1&state=" + param(address, "state"), null)
                    address.startsWith(web + erpHost) -> Page(302, "$sso/if/flow/sign-in/?next=%2Fx", null)
                    json == null -> Page(200, null, mapOf("component" to AuthFlow.IDENTIFY))
                    json["component"] == AuthFlow.IDENTIFY -> Page(200, null, mapOf("component" to AuthFlow.VALIDATE, "device_challenges" to listOf(mapOf("device_class" to "webauthn", "challenge" to
                        mapOf("rpId" to "sso.example.invalid", "challenge" to WebAuthn.b64url(ByteArray(32) { 7 }), "allowCredentials" to emptyList<Any>())))))
                    else -> null
                }
            }
        }
        val desk = SignupDesk(app, account, service, scope, (web + erpHost) to sso, erpHost, main = { it() }, worker = { it() }, keep = { jars += it; seen += account.door })
        desk.signIn(keys)
        assertTrue(account.door is Door.In)
        assertFalse("kept for mail and chat", jars.single().over || empty(jars.single().cookies))
        assertTrue("before the ERP's code is exchanged", seen.single() is Door.Out)
        assertTrue("the very cookies of the walk", jars.single().cookies === used)
        // The server ends it; the next sign-in is stopped at the fingerprint, then comes back but is not taken.
        bootstrap = { refusedStart("account_disabled") }
        account.start()
        back = false
        signs = KeyOutcome.Cancelled
        desk.signIn(keys)
        assertTrue("stopped: emptied, not handed on", jars.size == 1 && empty(used!!))
        back = true
        desk.signIn(keys)
        assertTrue("${account.door}", account.door is Door.Out)
        assertTrue("came back, not signed in: over", jars.size == 2 && jars[1].over && empty(used!!))
    }
}
