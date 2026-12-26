package com.example.erp.app

import android.content.Context
import android.os.Handler
import android.os.Looper
import com.example.erp.core.Asserted
import com.example.erp.core.ChatConnect
import com.example.erp.core.ChatSignInConfig
import com.example.erp.core.ConsentFor
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.MailSignInConfig
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/**
 * P392: walks one sign-in round (chat's or mail's) inside the app, from the service's own address to its return.
 * [back] gets the return link, which is read and never opened, or null: the round failed.
 */
typealias Walk = (address: String, back: (link: String?) -> Unit) -> Unit

/**
 * P392: the sign-in service's cookies after one fingerprint, in memory only: never kept, sealed or logged. [over] is the
 * one word that ends every round on them: the lock, a sign-out, a wipe, any ending of the ERP sign-in and the time limit
 * all say it ([end], [endAll]), and it is never taken back.
 */
class SignInJar {
    internal val cookies = KeyFlow.newJar()

    @Volatile
    var over = false
        private set

    private val afterwards = ArrayList<() -> Unit>()

    /** From here on [endAll] ends it too. */
    internal fun held(): SignInJar = apply { synchronized(HELD) { if (!over) HELD += this } }

    /** Over first, then emptied, so an answer still on its way puts nothing back ([KeyFlow.emptyJar]). Safe to call twice. */
    fun end() {
        val run = synchronized(HELD) {
            over = true
            HELD -= this
            afterwards.toList().also { afterwards.clear() }
        }
        KeyFlow.emptyJar(cookies)
        run.forEach { it() }
    }

    /** [run] once at the end, or now when it is over already. It must take no lock: the lock and the wipe wait for it. */
    internal fun whenOver(run: () -> Unit) {
        if (!synchronized(HELD) { !over && afterwards.add(run) }) run()
    }

    override fun toString(): String = "SignInJar(…)"

    companion object {
        private val HELD = HashSet<SignInJar>()

        /** The lock, a sign-out, a wipe, an ending of the ERP sign-in: every round on this phone is over. */
        fun endAll() = synchronized(HELD) { HELD.toList() }.forEach { it.end() }
    }
}

/**
 * P392 (the owner and the MD, 24 December 2026): one fingerprint opens the ERP, Mail and Chat. The cookies of the ERP's own
 * sign-in are kept until its start answer came ([keep]), then mail and chat sign in with them by themselves, once, one
 * after the other, each with its own code, proof and client ([afterStart]). Later, a tap on a service's own button is a
 * round of its own, with fresh cookies and one fingerprint ([tapped]).
 *
 * A round never touches the ERP sign-in: whatever a service answers and whatever becomes of the fingerprint question,
 * the sign-in key, [SignupStore], the ERP's tokens and the door stay as they were. A failed round is only `back(null)`.
 */
class OneSignIn internal constructor(
    private val account: Account,
    private val scope: KeyScope?,
    /** The sign-in service's https address. */
    private val signInBase: String?,
    /** The user name the phone's sign-in key was made for. */
    private val name: () -> String?,
    private val chatName: () -> String?,
    private val chat: ChatSignInConfig,
    private val mail: MailSignInConfig,
    private val http: (base: String, signIn: String) -> HttpTransport,
    /** Runs a block on the main thread. */
    private val main: (() -> Unit) -> Unit,
    /** Runs a block off the main thread, each on its own. */
    private val worker: (() -> Unit) -> Unit = { block -> thread { block() } },
    /** Runs a block after so many ms. */
    private val later: (Long, () -> Unit) -> Unit,
    private val chainMs: Long = CHAIN_MS,
) {
    /** The services, in the order of the automatic rounds. */
    enum class Service { MAIL, CHAT }

    /** One automatic round: [due] when the service is offered to this person and not signed in; [signIn] is its own whole sign-in. Both on the main thread. */
    class Round(val service: Service, val due: () -> Boolean, val signIn: (walk: Walk, done: () -> Unit) -> Unit)

    private var kept: SignInJar? = null

    /** The ERP sign-in came back: its cookies wait for the start answer, at most [KEEP_MS]; an earlier one's are over. */
    fun keep(jar: SignInJar) {
        synchronized(this) { kept.also { kept = jar } }?.end()
        jar.held()
        if (!Session.isOpen) jar.end()
        later(KEEP_MS) { jar.end() }
    }

    /**
     * The start answer came: the due [rounds], one after the other, at most [CHAIN_MS] in all, then the cookies go. Once
     * for a sign-in: without the cookies of one just made (a phone already signed in, a second start answer) nothing.
     */
    fun afterStart(rounds: List<Round>) {
        val jar = synchronized(this) { kept.also { kept = null } } ?: return
        worker {
            try {
                // Waits for the start answer's own work to end; the ERP's tokens are stored before anything else begins.
                val who = account.signedInAs()?.takeIf { !account.waiting } ?: return@worker
                val go = goesOn(jar, who)
                val until = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(chainMs)
                for (round in rounds) {
                    val done = CountDownLatch(1)
                    main {
                        if (go() && round.due()) round.signIn(walk(round.service, jar, go, null)) { done.countDown() } else done.countDown()
                    }
                    if (!done.await(until - System.nanoTime(), TimeUnit.NANOSECONDS)) break
                }
            } finally {
                jar.end()
            }
        }
    }

    /** A tap on [service]'s own button: fresh cookies and exactly one signature, which [sign] asks for on the main thread. */
    fun tapped(service: Service, sign: (GetRequest, (KeyOutcome<Asserted>) -> Unit) -> Unit): Walk = { address, back ->
        val jar = SignInJar().held() // before anything is looked at, so nothing that ends rounds is missed
        later(KEEP_MS) { jar.end() }
        worker {
            val who = account.signedInAs()
            if (who == null) {
                jar.end()
                back(null)
            } else {
                walk(service, jar, goesOn(jar, who), sign)(address, back)
            }
        }
    }

    /** Still the same sign-in of the same person, the app open and no sign-out asked for. Takes no lock (asked in the middle of a request). */
    private fun goesOn(jar: SignInJar, who: Pair<Int, String>): () -> Boolean = {
        !jar.over && Session.isOpen && !account.signingOut && !account.signOutDue && account.signInNumber == who.first && account.user == who.second
    }

    /** One round; [sign] null: an automatic one, which ends where a signature would be needed. [Walk]'s `back` runs once, off the main thread. */
    private fun walk(service: Service, jar: SignInJar, go: () -> Boolean, sign: ((GetRequest, (KeyOutcome<Asserted>) -> Unit) -> Unit)?): Walk = { address, back ->
        val answered = AtomicBoolean()
        fun finish(link: String?) {
            if (!answered.compareAndSet(false, true)) return
            val ours = link?.takeIf { go() }
            if (sign != null) jar.end() // a tapped round's cookies are its own
            worker { back(ours) }
        }
        fun step(next: KeyFlow.Step, flow: KeyFlow) {
            when {
                next is KeyFlow.Step.Back -> finish(next.link)
                next is KeyFlow.Step.SignKey && sign != null -> main {
                    if (!go()) finish(null) else sign(next.request) { outcome ->
                        // No other outcome says anything about the key here: the ERP sign-in alone decides on it.
                        if (outcome is KeyOutcome.Done && go()) worker { step(flow.sendSignature(outcome.value), flow) } else finish(null)
                    }
                }
                else -> finish(null)
            }
        }
        jar.whenOver { finish(null) }
        worker {
            val flow = flow(service, address, jar, sign != null, go)
            val who = name()
            if (flow == null || who == null) finish(null) else step(flow.signIn(address, who), flow)
        }
    }

    /** The round's own session: its two hosts, its own return and, for chat, the one consent it may give. Null: it cannot begin. */
    private fun flow(service: Service, address: String, jar: SignInJar, tapped: Boolean, go: () -> Boolean): KeyFlow? {
        val signIn = signInBase ?: return null
        val scope = scope ?: return null
        val (base, returns, consent) = when (service) {
            Service.MAIL -> Triple(signIn, mail.asSignIn.returnAddress, null)
            Service.CHAT -> {
                val state = ChatConnect.checkAddress(chat, address) ?: return null
                Triple("https://" + java.net.URI(chat.issuer).rawAuthority, chat.returnLink, ConsentFor(state, chatName() ?: return null))
            }
        }
        return KeyFlow(http(base, signIn), scope, base, signIn, returns, jar.cookies, round = KeyFlow.Round(tapped, consent, go))
    }

    companion object {
        /** The longest the cookies of a sign-in are kept, as the sign-ins' own 10 minutes. */
        const val KEEP_MS = 10 * 60_000L

        /** The automatic rounds together. */
        const val CHAIN_MS = 60_000L

        @android.annotation.SuppressLint("StaticFieldLeak") // the application's context only, as Account's
        @Volatile
        private var one: OneSignIn? = null

        /** The app's one: it outlives the screen, as [Account.of]. */
        fun of(context: Context, account: Account): OneSignIn = one ?: synchronized(this) {
            val store = SignupStore(context)
            val handler = Handler(Looper.getMainLooper())
            one ?: OneSignIn(
                account, AppKey.scope(), KeyFlow.bases()?.second, { store.name }, { ChatConnect.chatName(account.keptStart()) },
                ChatAttempt.CONFIG, MailLink.CONFIG, { base, signIn -> HttpTransport(base, BuildConfig.VERSION_NAME, signIn) },
                main = { handler.post(it) }, later = { ms, block -> handler.postDelayed(block, ms) },
            ).also { one = it }
        }
    }
}
