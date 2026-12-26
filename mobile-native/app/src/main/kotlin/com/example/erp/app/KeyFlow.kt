package com.example.erp.app

import com.example.erp.core.Asserted
import com.example.erp.core.AttestationCheck
import com.example.erp.core.AuthFlow
import com.example.erp.core.ConsentFor
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.FlowRefusal
import com.example.erp.core.GetRequest
import com.example.erp.core.Hop
import com.example.erp.core.Invitation
import com.example.erp.core.KeyScope
import com.example.erp.core.Page
import com.example.erp.core.SignInFailure
import com.example.erp.core.Signup
import com.example.erp.core.Stage
import java.net.CookieManager
import java.net.CookiePolicy

/**
 * One session of the app with the sign-in service, without a browser (P82, the owner's contract d6097fb): the enrolment
 * flow that makes the app's key with an invitation ([open], [sendKey]), or the app's own sign-in ([signIn],
 * [sendSignature]). Its own cookie jar, in memory only, gone with this object; every request through the app's one
 * connection ([HttpTransport.hop]), https only, no redirect followed by the connection: each step is decided by
 * core `AuthFlow` and taken here. The key itself is made and used by the caller ([AppKey], with the fingerprint)
 * between the steps. Every function blocks: off the main thread. Nothing is logged but [unknown]'s one line per stop
 * and (b121) [note]'s one line per step sent and per redirect (the step's name and the answer's shape, never a value).
 *
 * @param erpBase the ERP's https address (scheme and host) and [signInBase] the sign-in service's: the only two places it goes.
 * In a chat or mail [Round] (P392) the ERP is not one of them: [erpBase] is then the chat sign-in service's address, or for mail the sign-in service's own.
 * @param returnAddress the sign-in's App Link return: a redirect there ends the walk and is handed back, never opened.
 */
class KeyFlow(
    private val http: HttpTransport,
    private val scope: KeyScope,
    private val erpBase: String,
    private val signInBase: String,
    private val returnAddress: String,
    /** The session's cookies: the one place where they are kept (in memory only, the MD deciding; see [newJar]). */
    private val jar: CookieManager = newJar(),
    /** b122: test builds only ([TestParts.keyChecks]; never in a release): the key check's one line when the key is refused. */
    private val keyChecks: Boolean = TestParts.keyChecks,
    /** P392: the rules of a chat or mail round; null: the ERP's own sign-in or the enrolment. */
    private val round: Round? = null,
    /** P395: the pause before a step is read again ([readAgain]); the tests wait for nothing. */
    private val rest: (ms: Long) -> Unit = Thread::sleep,
) {
    /**
     * P392: one chat or mail sign-in after the ERP's, on a session of its own. Not [tapped]: it goes on in the ERP
     * sign-in's cookies and ends where a signature would be needed; [tapped]: exactly one signature. [consent]: chat's
     * consent page is answered, once, only when it shows this. [go] false: over (a sign-out, a lock, its time): no
     * further request, nothing of an answer still on its way is used, and none of its cookies is kept.
     */
    class Round(val tapped: Boolean, val consent: ConsentFor? = null, val go: () -> Boolean)

    /** What the caller does next. */
    sealed interface Step {
        /** Make the key with the fingerprint, then [sendKey]. [userName] is whom the invitation is for. */
        class MakeKey(val request: CreateRequest, val userName: String) : Step

        /** Sign with the key and the fingerprint, then [sendSignature]. */
        class SignKey(val request: GetRequest) : Step

        /** The key was taken (`xak-flow-redirect` after the prompt step): confirm it with [AppKey.confirmed]. */
        class Enrolled(val credentialId: ByteArray) : Step

        /** The sign-in came back to the app: hand [link] to [Account.returned]. */
        class Back(val link: String) : Step

        /**
         * Stopped; [refusal] when the service refused, with what that means. [again]: the same step may be tried again.
         * [lost]: because no answer came ([readAgain]), never because of one.
         */
        class Stop(val sentence: String, val refusal: FlowRefusal? = null, val again: Boolean = false, val lost: Boolean = false) : Step
    }

    private val origin = "https://" + scope.rpId
    private var executor: String? = null
    private var userName: String? = null
    @Volatile private var made: Created? = null

    /** P395: the key was made and sent in this session: a lost answer is read again ([readAgain]), so a wait can take minutes. */
    val keySent: Boolean get() = made != null
    /** The prompt step was sent: the key may be taken although its last answer was lost. */
    var prompted = false
        private set
    private var enrolment = false
    /** P395: [readAgain] is reading by itself: nothing that was sent already is sent again, and no new key is asked for. */
    private var reading = false
    /** P395: whether [readAgain] may still go on: false once this session was dropped or a wipe began. Set by the desk with each step. */
    @Volatile var go: () -> Boolean = { true }
    /** The steps of one call from outside ([open], [sendKey], [signIn], [sendSignature]): a retry starts its own count. */
    private var hops = 0
    /** P392: the signature questions still allowed: in a round none or one, never a second by itself. */
    private var signatures = when {
        round == null -> Int.MAX_VALUE
        round.tapped -> 1
        else -> 0
    }
    /** P392: the consent was posted (once a round, whatever came back). */
    private var agreed = false
    /** The walk line's fixed word for [erpBase]. */
    private val host = when {
        round == null -> "erp"
        round.consent != null -> "chat"
        else -> "sign-in"
    }
    /** The last answer of this call, for the one log line of [unknown] (its status, whether it had a body, its component). */
    private var last: Page? = null

    /** Contract 2.1: opens the invitation (or, after a lost answer, the same session's step again). */
    fun open(invitation: Invitation): Step {
        enrolment = true
        hops = 0
        last = null
        val address = executor ?: AuthFlow.executor(signInBase, Signup.FLOW, AuthFlow.invitationQuery(invitation)) ?: return unknown("executor-null")
        executor = address
        // Opened again after the key was sent: the key exists, and only its answer is missing.
        return readAgain(answer(hop("open", address), lost = if (made == null) ENROL_LOST else KEY_SENT_LOST))
    }

    /** Contract 2.2, then 2.3 when the service asks for the prompt step. */
    fun sendKey(created: Created): Step {
        made = created
        hops = 0
        last = null
        val body = AuthFlow.registration(created) ?: return unknown("registration-body")
        return readAgain(post(body, KEY_SENT_LOST, "key"))
    }

    /**
     * P395, point 3 (core `AuthFlow` FL20): the key was sent and no answer came: the session's step is read again (a GET,
     * nothing sent) by itself, after each of [READ_PAUSES_MS]. What is read may only carry on what was sent once: the
     * prompt step not sent yet, the end, a refusal. A step the service still waits for (the key's, or the prompt sent
     * already) is not answered by itself: that is the person's next tap on Make my key (FL18), as before.
     */
    private fun readAgain(first: Step): Step {
        var step = first
        if (made == null) return step
        reading = true
        for (pause in READ_PAUSES_MS) {
            if ((step as? Step.Stop)?.lost != true) break
            rest(pause)
            if (!go()) break
            step = answer(hop("read", executor ?: break), KEY_SENT_LOST)
        }
        reading = false
        return step
    }

    private fun noAnswer(sentence: String) = Step.Stop(sentence, again = true, lost = true)

    /** Contract 3a: from the sign-in's start address to the return, as [name] (the user name the key was made for). */
    fun signIn(address: String, name: String): Step {
        userName = name
        hops = 0
        last = null
        return walk(address, null)
    }

    /** Contract 3a.3. */
    fun sendSignature(asserted: Asserted): Step {
        hops = 0
        last = null
        val body = AuthFlow.signature(asserted) ?: return unknown("signature-body")
        return post(body, SignInFailure.NO_CONNECTION.sentence, "signature")
    }

    /** [what]: the step's name for the one line of [note] (b121). */
    private fun post(body: Map<String, Any?>, lost: String, what: String): Step {
        val address = executor ?: return unknown("post-no-executor")
        return answer(hop(what, address, body), lost)
    }

    /**
     * b121: one step to the service and its one line: [what] (a fixed name), the answer's shape, and the whole seconds it
     * took (a lost answer: "status=none"; near the call's time limit, the service was slow, not away).
     */
    private fun hop(what: String, address: String, body: Map<String, Any?>? = null): Page? {
        val began = System.nanoTime()
        // b121: the enrolment's steps (open, follow, the key and prompt posts) wait the longer total of CallLimits.ENROL.
        val page = ask(address, body)
        val seconds = (System.nanoTime() - began) / 1_000_000_000
        val line = sentLine(what, page)
        note("$line s=$seconds")
        return page
    }

    /** One request; in a round (P392) on its own terms ([HttpTransport.roundHop]), and nothing once the round is over. */
    private fun ask(address: String, json: Map<String, Any?>? = null, form: String? = null): Page? {
        val now = round ?: return http.hop(jar, address, json, enrol = enrolment)
        return if (now.go()) http.roundHop(jar, address, json, form, now.go).takeIf { now.go() } else null
    }

    /** One answer of the flow API to what the app does next (core `AuthFlow.stage`). */
    private fun answer(page: Page?, lost: String): Step {
        page ?: return noAnswer(lost)
        last = page
        // A gateway's failure or page (502 at a site with poor signal) is no answer of the flow: the same step again.
        if (page.status >= 500 || (page.body == null && page.status !in 300..399)) return noAnswer(lost)
        if (++hops > AuthFlow.MOST_HOPS) return Step.Stop(AuthFlow.TOO_MANY)
        // FL19: authentik answers a passed stage with a plain 302 to the same executor: followed with a GET, nowhere else.
        if (page.status in 300..399 && page.body == null) {
            val at = executor ?: return unknown("post-no-executor")
            val to = AuthFlow.executorRedirect(at, page.location, signInBase) ?: return unknown("redirect-off-executor")
            note("executor 302 followed")
            executor = to
            return answer(hop("follow", to), lost)
        }
        return when (val stage = AuthFlow.stage(page.body)) {
            Stage.Identify -> userName?.let { post(AuthFlow.identify(it), lost, "identify") } ?: unknown("identify-no-user")
            is Stage.Register -> {
                if (!enrolment) return unknown("register-not-enrolment")
                if (reading) return noAnswer(lost)
                // The relying party must be this build's sign-in host, the origin exactly its https address (K1-K3).
                CreateRequest.own(scope, stage.rpId, origin, stage.challenge, stage.userHandle, stage.algorithms, stage.excluded, stage.challengeText)
                    ?.let { Step.MakeKey(it, stage.userName) } ?: Step.Stop(WRONG_SERVICE)
            }
            Stage.Prompt -> {
                val key = made ?: return unknown("prompt-before-key")
                // Also when the key was lost or a wipe began while the answer was on its way: nothing more is sent.
                if (reading && (prompted || !go())) return noAnswer(lost)
                prompted = true
                post(AuthFlow.prompt(key) ?: return unknown("prompt-body"), lost, "prompt")
            }
            is Stage.Validate -> if (signatures-- <= 0) unknown("signature-not-allowed") else GetRequest.own(scope, stage.rpId, origin, stage.challenge, stage.allow)?.let { Step.SignKey(it) } ?: Step.Stop(WRONG_SERVICE)
            is Stage.Consent -> if (enrolment) unknown("consent-in-enrolment") else post(AuthFlow.consent(stage.token), lost, "consent")
            is Stage.Redirect -> {
                // b121: one line at the flow's end: whether this is an enrolment and a key was sent (never the address).
                note("redirect enrolment=$enrolment key=${made != null}")
                when {
                    // FL18: after a lost connection the same session may already be done: the key that was sent is enrolled.
                    enrolment && made != null -> Step.Enrolled(made!!.credentialId)
                    enrolment -> unknown("redirect-before-key")
                    else -> walk(executor!!, Page(302, stage.to, null))
                }
            }
            is Stage.Denied -> {
                keyCheck()
                Step.Stop(if (stage.refusal == FlowRefusal.OTHER) "${stage.refusal.sentence} ${stage.text}".trim() else stage.refusal.sentence, stage.refusal)
            }
            is Stage.Rejected -> {
                keyCheck()
                Step.Stop("The login service did not accept this: ${stage.text}", again = true)
            }
            is Stage.Unreadable -> unknown("unreadable", stage.why)
        }
    }

    /**
     * b122, test builds only: the service refused or answered again with an error after this enrolment's key was made: the
     * one line of core [AttestationCheck] (lengths and true/false, never a value), so a refused key shows on the next try
     * whether the phone's own signature holds against x5c[0] and whether x5c[0] is the key in authData.
     */
    private fun keyCheck() {
        val key = made ?: return
        if (keyChecks && enrolment) note(AttestationCheck.of(key).line())
    }

    /** FL12 to FL16: from [address] (or from [first], an answer already in hand at that address) until the return or a flow. */
    private fun walk(address: String, first: Page?): Step {
        var at = address
        var page = first
        while (true) {
            if (++hops > AuthFlow.MOST_HOPS) return Step.Stop(AuthFlow.TOO_MANY)
            val now = page ?: ask(at) ?: return Step.Stop(SignInFailure.NO_CONNECTION.sentence, again = true)
            last = now
            page = null
            round?.consent?.let { AuthFlow.consentCsrf(at, now, erpBase, it) }?.let { return agree(at, it) }
            val hop = AuthFlow.next(at, now, returnAddress, listOf(erpBase, signInBase), signInBase)
            // b124: one line per step of the walk (which host, which kind of step, the answer, where it leads; never a value).
            note(walkLine(at, erpBase, now, hop, host))
            when (hop) {
                is Hop.Back -> return back(hop)
                is Hop.Stop -> return Step.Stop(hop.sentence)
                is Hop.Go -> at = hop.address
                is Hop.Flow -> {
                    // P392: the session is gone: a round without a signature left never enters the login flow.
                    if (signatures <= 0) return unknown("flow-not-allowed")
                    val flow = AuthFlow.executor(signInBase, hop.slug, hop.query) ?: return Step.Stop(AuthFlow.ELSEWHERE)
                    executor = flow
                    return answer(hop("flow", flow), SignInFailure.NO_CONNECTION.sentence)
                }
            }
        }
    }

    /** The return, handed over as it came. In a round (P392) only an empty fragment may follow it (the chat sign-in service adds one). */
    private fun back(hop: Hop.Back): Step =
        if (round != null && hop.link.substringAfter('#', "").isNotEmpty()) Step.Stop(AuthFlow.ELSEWHERE) else Step.Back(hop.link)

    /**
     * P392: the consent, posted once to the page's own address [at] with its [csrf]. Only a 303 to the return address counts;
     * another page, another place or no answer ends the round, and it is never sent again.
     */
    private fun agree(at: String, csrf: String): Step {
        if (agreed) return unknown("consent-again")
        agreed = true
        if (++hops > AuthFlow.MOST_HOPS) return Step.Stop(AuthFlow.TOO_MANY)
        val now = ask(at, form = "csrf=$csrf") ?: return Step.Stop(SignInFailure.NO_CONNECTION.sentence)
        last = now
        val hop = AuthFlow.next(at, now, returnAddress, listOf(erpBase, signInBase), signInBase)
        note(walkLine(at, erpBase, now, hop, host))
        return if (now.status == 303 && hop is Hop.Back) back(hop) else unknown("consent-not-taken")
    }

    /** Every stop with [AuthFlow.UNKNOWN_STEP]: one log line saying which [branch] and what the last answer was like. */
    private fun unknown(branch: String, why: String? = null): Step {
        android.util.Log.w("KeyFlow", unknownLine(branch, last, why))
        return Step.Stop(AuthFlow.UNKNOWN_STEP)
    }

    companion object {
        /**
         * The line of [unknown]: the branch, the last answer's HTTP status, whether it had a body, its component when it is a
         * plain stage name, and [why] (core's field name and shape, FL2). Never an address, token, challenge, id or value.
         */
        internal fun unknownLine(branch: String, page: Page?, why: String? = null): String =
            "unknown step: branch=$branch ${shape(page)}" + (why?.let { " why=$it" } ?: "")

        /**
         * b124: the line of one step of the walk: `host=erp|chat|sign-in` ([first]: the fixed word for [erpBase], P392), the kind of step (the ERP gate's own path, an
         * authorize, the ERP's login, a flow page, or other), the answer's status and where it leads (go, flow, back,
         * stop). Fixed words only: never an address, query, code or cookie.
         */
        internal fun walkLine(at: String, erpBase: String, page: Page, hop: Hop, first: String = "erp"): String {
            val uri = runCatching { java.net.URI(at) }.getOrNull()
            val host = if (uri != null && runCatching { java.net.URI(erpBase).rawAuthority == uri.rawAuthority }.getOrDefault(false)) first else "sign-in"
            val path = uri?.rawPath.orEmpty()
            val step = when {
                path.startsWith("/outpost.goauthentik.io/callback") -> "gate-callback"
                path.startsWith("/outpost.goauthentik.io/") -> "gate"
                path.startsWith("/application/o/authorize") || path.endsWith(".authorize") -> "authorize"
                path.startsWith("/api/method/") -> "method"
                path.startsWith("/login") -> "login"
                path.startsWith("/upstream/") -> "upstream"
                path.startsWith("/consent/") -> "consent"
                path == "/authorize" -> "authorize"
                path.startsWith("/flows/") || path.startsWith("/if/flow/") -> "flow-page"
                else -> "other"
            }
            val next = when (hop) {
                is Hop.Go -> "go"
                is Hop.Flow -> "flow"
                is Hop.Back -> "back"
                is Hop.Stop -> "stop"
            }
            return "walk: host=$host step=$step status=${page.status} next=$next"
        }

        /** b121: the line of a step sent ([what]: its fixed name) and its answer's shape, as [unknownLine]'s. */
        internal fun sentLine(what: String, page: Page?): String = "sent: $what ${shape(page)}"

        /** The answer's HTTP status, whether it had a body, and its component when that is a plain stage name. */
        private fun shape(page: Page?): String {
            val component = page?.body?.get("component")?.let { c -> (c as? String)?.takeIf { it.length in 1..64 && it.all { ch -> ch in 'a'..'z' || ch in '0'..'9' || ch == '-' } } ?: "other" }
            return "status=${page?.status ?: "none"} body=${if (page?.body != null) "yes" else "no"}" + (component?.let { " component=$it" } ?: "")
        }

        /** b121: one step's line (fixed words and shapes only, never a value), so a stop after the fingerprint shows where. */
        internal fun note(line: String) {
            android.util.Log.i("KeyFlow", line)
        }

        /** The cookie jar of one session. In memory only (the MD decides whether it may be kept sealed): change it here. */
        fun newJar(): CookieManager = CookieManager(null, CookiePolicy.ACCEPT_ORIGINAL_SERVER)

        /**
         * P392: empties a round's jar. After its [Round.go] answers false, no cookie of an answer still on its way comes back
         * into it: [HttpTransport.roundHop] asks [Round.go] and keeps under this same lock.
         */
        fun emptyJar(jar: CookieManager) {
            synchronized(jar) { jar.cookieStore.removeAll() }
        }

        /** P395: after a lost answer the step is read again after each of these pauses, then the person is told. */
        val READ_PAUSES_MS = listOf(2_000L, 5_000L, 10_000L)

        const val ENROL_LOST = "No connection, so the key was not made yet. Your approval is kept while the app stays open: tap Make my key when you have signal."
        const val KEY_SENT_LOST = "Your key was made and sent, but no answer came back, so the app cannot tell whether the login service took it. Your approval is kept while the app stays open: tap Make my key when you have signal. The app asks the login service first, and makes a new key only if the first one did not arrive."
        const val WRONG_SERVICE = "The login service asked for a key for a different service, so nothing was made or signed. Ask your admin."

        /** This build's two addresses. Null when it has no sign-in host (no key is made or used). */
        fun bases(): Pair<String, String>? {
            if (BuildConfig.SERVER.isEmpty() || AppKey.scope() == null) return null
            return BuildConfig.SERVER to "https://" + BuildConfig.SIGN_IN_HOST
        }
    }
}
