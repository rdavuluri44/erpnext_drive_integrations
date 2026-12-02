package com.example.erp.core

import java.net.URI
import java.net.URLDecoder
import java.net.URLEncoder
import java.security.MessageDigest
import java.util.Base64

/*
 * Sign-in: the rules, free of Android. The person signs in with their passkey in the phone's own browser; the
 * server's sign-in (OAuth with PKCE S256, a public client without a secret) hands the app a one-time code through
 * an https App Link, and the app exchanges it for tokens. The server binds those tokens to the browser's passkey
 * session and checks them on every call, so what the app must get right is on this page: which return it believes,
 * what it keeps, when it renews, and what it wipes.
 *
 * Path table: every way in and out, each with its test (SignInTest in `core` for the rules, AccountTest in `app`
 * for the same paths against a pretend server).
 *
 * | #   | Way in or out                                              | What happens                                                        | Test |
 * |-----|------------------------------------------------------------|---------------------------------------------------------------------|------|
 * | S1  | first sign-in on a phone without a key                     | the address names client, S256 challenge, state, scopes and return, | SignInTest s1; AccountTest s1 |
 * |     |                                                            | never a token; the code is exchanged with the verifier; the server  | |
 * |     |                                                            | says who it is; the tokens wait in memory until the key is made,    | |
 * |     |                                                            | then live only in the safe                                          | |
 * | S2  | return with a good code while the app is open (signing in  | the tokens go straight into the safe                                | AccountTest s2 |
 * |     | again after the server ended the sign-in)                  |                                                                     | |
 * | S3  | a return with a wrong `state`                              | refused; nothing is sent to the server; the attempt stays in        | SignInTest s3; AccountTest s3 |
 * |     |                                                            | progress (owner's review, 30 Nov: another app could cancel it)      | |
 * | S4  | the same return a second time (replayed `state`)           | refused; a signed-in person is not touched                          | SignInTest s4; AccountTest s4 |
 * | S5  | a return for another host, path or scheme, with a port, a  | refused                                                             | SignInTest s5 |
 * |     | name before an "@", two codes or two states, or no code    |                                                                     | |
 * | S6  | a code that belongs to another client (or is used, or old) | the server refuses the exchange; nothing is kept                    | SignInTest s6; AccountTest s6 |
 * | S7  | the browser closed half-way                                | still "Sign in", with a line that it was started; a new attempt     | AccountTest s7 |
 * |     |                                                            | makes the old one worthless                                         | |
 * | S8  | the app killed while in the browser                        | the return finds nothing in progress: refused, nothing sent         | SignInTest s8; AccountTest s8 |
 * | S9  | a return more than 10 minutes after the start              | refused (the server's code is dead by then)                         | SignInTest s9 |
 * | S10 | the sign-in page itself reports a problem in the return    | "not finished" for a refusal there, else "reported a problem"       | SignInTest s10 |
 * | S11 | the token expired (by the clock)                           | renewed before the call; the new pair replaces the old in one write | SignInTest s11; AccountTest s11 |
 * | S12 | the token refused (401) although the clock said valid      | one renewal, the call once more                                     | AccountTest s12 |
 * | S13 | 401 and the renewal refused                                | signed out: the tokens go; the person's other data stays for them   | SignInTest s13; AccountTest s13 |
 * | S14 | the renewal got no answer (no connection, server failure,  | the tokens are kept; not signed out                                 | SignInTest s14; AccountTest s14 |
 * |     | a page instead of an answer, a redirect)                   |                                                                     | |
 * | S15 | 401 again right after a good renewal                       | signed out (never a loop)                                           | AccountTest s15 |
 * | S16 | sign-out                                                   | everything is wiped (the list is at `Account.wipe`), the server is  | AccountTest s16 |
 * |     |                                                            | told (alert address removed, token revoked), back to Welcome        | |
 * | S17 | sign-out without a connection                              | the same wipe; the server could not be told, and that is said       | AccountTest s17 |
 * | S18 | a second phone signs in for the same person                | this phone learns it only when the server refuses its token: S13.   | AccountTest s13 (app side) |
 * |     |                                                            | (The server does not end the older phone today.)                    | |
 * | S19 | the person disabled on the server                          | at sign-in: "may not use the app" (403) or S13; later: S13 or S15   | AccountTest s19, s15 |
 * | S20 | `minimum_app_version` higher than the app                  | "Update the app" and nothing else; equal, lower, or not a version:  | SignInTest s20; AccountTest s20 |
 * |     |                                                            | in                                                                  | |
 * | S21 | a `contract` the app does not know                         | in, with one line that the server is newer; a known one: no line    | SignInTest s21; AccountTest s21 |
 * | S22 | a bootstrap without `settings`                             | the defaults, no problem; lock values kept on the phone still hold  | SignInTest s22; AccountTest s22 |
 * | S23 | a bootstrap with `settings`                                | read by `AppSettings.parse`; each lock value is the stricter of the | SignInTest s23; AccountTest s23 |
 * |     |                                                            | one kept on the phone and the one sent; kept where the door reads   | |
 * | S24 | a different person signs in on a phone with another's data | the earlier person's data is wiped first, the key too               | SignInTest s24; AccountTest s24 |
 * | S25 | the same person signs in again                             | their data stays                                                    | SignInTest s25; AccountTest s25 |
 * | S26 | signed in, but the server cannot be asked who it is        | nothing is written to the phone; "try again"                        | AccountTest s26 |
 * | S27 | the app opened without a connection                        | in, from what the last start said (kept in the safe)                | AccountTest s27 |
 * | S28 | a token answer that is not one (no token, not "Bearer")    | refused; nothing is kept                                            | SignInTest s28 |
 * | S29 | a build without a server or a client ID                    | no address is made; a real build says so, a test build keeps the    | SignInTest s29; AccountTest s29 |
 * |     |                                                            | stand-in                                                            | |
 * | S30 | a bootstrap that does not say who the person is            | as S26                                                              | SignInTest s30 |
 */

/** What a build knows about its server's sign-in. All public values, set privately when the app is built. */
data class SignInConfig(val server: String, val clientId: String, val linkHost: String, val linkPath: String) {
    /** False for a build that can sign in nowhere (S29). */
    val ready: Boolean get() = server.isNotEmpty() && clientId.isNotEmpty() && linkHost.isNotEmpty() && linkPath.startsWith("/")

    /** Where the browser hands the person back to the app: an https App Link only this app can receive. */
    val returnAddress: String get() = "https://$linkHost$linkPath"

    /** The server's name without anything else, for "signed in to ...". */
    val host: String get() = server.substringAfter("://")
}

/** Why a sign-in did not happen or ended. [sentence] is what the person reads. */
enum class SignInFailure(val sentence: String) {
    NOT_SET_UP("This copy of the app has no server to sign in to. Ask your admin for the right app."),
    NO_BROWSER("This phone has no browser to sign in with. Switch one on in the phone's Settings, then come back."),
    NOT_EXPECTED("No sign-in was in progress on this phone, so that link was not used."),
    WRONG_LINK("That link did not belong to the sign-in this phone started, so it was not used. Sign in again."),
    TOO_LATE("Signing in took longer than 10 minutes, so it was stopped. Sign in again."),
    NOT_FINISHED("The sign-in was not finished in the browser. Sign in again."),
    PAGE_PROBLEM("The sign-in page reported a problem, so you are not signed in. Sign in again."),
    REFUSED("The server did not accept this sign-in. Sign in again."),
    NO_CONNECTION("No connection, so the sign-in could not be finished. Sign in again when you have signal."),
    SERVER_FAILED("The server has a problem right now, so you are not signed in. Sign in again in a few minutes."),
    ENDED("The server ended your sign-in on this phone. It does that when you sign out in the browser, after a long pause, or when your account is switched off. Sign in again."),
    NOT_ALLOWED("You are signed in, but this account may not use the app. Ask your admin."),
    WHO_UNKNOWN("You signed in, but the server could not be asked who you are, so nothing was kept on this phone."),
}

/** The tokens the app keeps. [expiresAt] is the phone's clock in milliseconds; 0 when the server did not say. */
data class Tokens(val access: String, val refresh: String?, val expiresAt: Long) {
    /** One text for one write into the safe, so a renewed pair can never be half stored. */
    fun sealed(): String = listOf(access, refresh.orEmpty(), expiresAt.toString()).joinToString("\n")

    companion object {
        /** Null for anything that is not what [sealed] wrote. */
        fun parse(text: String?): Tokens? {
            val lines = text?.split("\n") ?: return null
            val expires = lines.getOrNull(2)?.toLongOrNull()
            if (lines.size != 3 || lines[0].isEmpty() || expires == null) return null
            return Tokens(lines[0], lines[1].ifEmpty { null }, expires)
        }
    }
}

/** The return link, checked. */
sealed interface Returned {
    data class Code(val code: String) : Returned

    data class Refused(val why: SignInFailure) : Returned
}

/** The token endpoint's answer, sorted. */
sealed interface TokenAnswer {
    data class Got(val tokens: Tokens) : TokenAnswer

    /** The server said no: the code or the renewal is worthless. */
    data object Refused : TokenAnswer

    /** Nothing usable came back; the server did not say no. [failed] when it answered with a failure of its own. */
    data class NoAnswer(val failed: Boolean) : TokenAnswer
}

/** The three lock numbers the door needs before the fingerprint (B44 to B46). */
data class LockNumbers(val awayMinutes: Int, val misses: Int, val offlineHours: Int) {
    /** For every number the stricter of the two: asked again sooner, erased after fewer misses, fewer hours offline. */
    fun stricter(other: LockNumbers?): LockNumbers = if (other == null) this else
        LockNumbers(minOf(awayMinutes, other.awayMinutes), minOf(misses, other.misses), minOf(offlineHours, other.offlineHours))

    /** As settings, for [AppSettings.parse]. */
    fun asSettings(): Map<String, Any?> = mapOf(
        AppSettings.LOCK_AWAY_MINUTES.key to awayMinutes, AppSettings.LOCK_MISSES.key to misses, AppSettings.OFFLINE_LOCK_HOURS.key to offlineHours,
    )

    companion object {
        fun of(settings: AppSettings) = LockNumbers(settings.lockAwayMinutes, settings.lockMisses, settings.offlineLockHours)
    }
}

/** Who the server says is signed in, and what it lets the app know about them. Roles are shown, never trusted. */
data class SignedIn(val user: String, val fullName: String, val manager: Boolean, val roles: List<String>, val sites: List<String>)

/** What the server's `bootstrap` means for this app. */
sealed interface Start {
    /**
     * @param newerServer the server's `contract` is one this app was not built against (S21).
     * @param lock the lock numbers to use and to keep: the stricter of the phone's and the server's (S23).
     */
    data class Go(val person: SignedIn, val settings: ParsedSettings, val lock: LockNumbers, val newerServer: Boolean) : Start

    /** The server accepts only a newer app (S20). */
    data class Update(val have: String, val need: String) : Start

    /** The answer does not say who the person is (S30). */
    data object Unreadable : Start
}

/** What the phone does with what it holds when a sign-in names a person. */
enum class Earlier { NOBODY, SAME_PERSON, DIFFERENT_PERSON }

/** Where the sign-in stands, for the screens. */
sealed interface Door {
    /** Nobody is signed in. [why] the last sign-in ended or failed; [started] one is under way in the browser. */
    data class Out(val why: String? = null, val started: Boolean = false) : Door

    /** The return from the browser is being checked with the server. */
    data object Busy : Door

    /** Signed in. [problems] are the settings the server sent wrongly. */
    data class In(val person: SignedIn, val newerServer: Boolean = false, val problems: List<String> = emptyList()) : Door

    data class Update(val have: String, val need: String) : Door

    /** Signed in, but the app cannot go on. */
    data class Stuck(val sentence: String, val retry: Boolean) : Door
}

object SignIn {
    /** The server's own function names (Frappe's OAuth provider and the app's start call). */
    const val AUTHORISE = "frappe.integrations.oauth2.authorize"
    const val TOKEN = "frappe.integrations.oauth2.get_token"
    const val REVOKE = "frappe.integrations.oauth2.revoke_token"
    const val BOOTSTRAP = "erpnext_drive_integrations.custom_hr.api.bootstrap"
    const val FORGET_PHONE = "erpnext_drive_integrations.mobile_push.api.unregister_device"
    const val SCOPE = "all openid"

    /** The server's code lives 10 minutes; a return after that is not tried. */
    const val RETURN_WITHIN_MS = 10 * 60_000L

    /** A token is renewed this long before it runs out, so a call never leaves with one about to die. */
    const val RENEW_BEFORE_MS = 60_000L

    /** The `contract` fingerprints of the server versions this app was built against (P104). */
    val KNOWN_CONTRACTS = setOf("c41365d957e6")

    private val encoder = Base64.getUrlEncoder().withoutPadding()

    /** 32 random bytes as 43 letters: the PKCE verifier, and the `state`. [random] comes from the phone's secure source. */
    fun secret(random: ByteArray): String {
        require(random.size == 32) { "32 random bytes" }
        return encoder.encodeToString(random)
    }

    /** The S256 challenge of a verifier (RFC 7636): the server refuses any other method. */
    fun challenge(verifier: String): String = encoder.encodeToString(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII)))

    private fun enc(value: String) = URLEncoder.encode(value, "UTF-8")

    /** `name=value&...` for an address or a form body. */
    fun form(fields: Map<String, String>): String = fields.entries.joinToString("&") { enc(it.key) + "=" + enc(it.value) }

    /** The address the browser opens. Null for a build that can sign in nowhere (S29). It never holds a secret. */
    fun authorise(config: SignInConfig, state: String, verifier: String): String? {
        if (!config.ready) return null
        return config.server + "/api/method/" + AUTHORISE + "?" + form(
            linkedMapOf(
                "client_id" to config.clientId, "redirect_uri" to config.returnAddress, "response_type" to "code", "scope" to SCOPE,
                "state" to state, "code_challenge" to challenge(verifier), "code_challenge_method" to "S256",
            ),
        )
    }

    /** Compared in full whatever the first difference, so the time taken says nothing about the expected text. */
    private fun same(a: String, b: String): Boolean = MessageDigest.isEqual(a.toByteArray(), b.toByteArray())

    /**
     * Whether a link that opened the app is the return of the sign-in this phone started.
     * @param expectedState the `state` of the attempt in progress; null when there is none (S4, S8).
     * @param startedAt when that attempt began, by a clock the person cannot set.
     */
    fun checkReturn(config: SignInConfig, expectedState: String?, startedAt: Long, now: Long, link: String): Returned {
        if (expectedState == null) return Returned.Refused(SignInFailure.NOT_EXPECTED)
        val wrong = Returned.Refused(SignInFailure.WRONG_LINK)
        val uri = try {
            URI(link)
        } catch (e: java.net.URISyntaxException) {
            return wrong
        }
        if (uri.scheme != "https" || uri.rawAuthority != config.linkHost || uri.rawPath != config.linkPath || uri.rawFragment != null) return wrong
        val values = mutableMapOf<String, String>()
        for (part in uri.rawQuery.orEmpty().split("&")) {
            if (part.isEmpty()) continue
            val name = try {
                URLDecoder.decode(part.substringBefore("="), "UTF-8")
            } catch (e: IllegalArgumentException) {
                return wrong
            }
            val value = try {
                URLDecoder.decode(part.substringAfter("=", ""), "UTF-8")
            } catch (e: IllegalArgumentException) {
                return wrong
            }
            // A name twice: which one the server's side and this side would each read is not certain. Refused.
            if (values.put(name, value) != null) return wrong
        }
        // The state first: nothing else in a link is believed, not even its "error", before it is this phone's own.
        if (!same(values["state"].orEmpty(), expectedState)) return wrong
        if (now < startedAt || now - startedAt > RETURN_WITHIN_MS) return Returned.Refused(SignInFailure.TOO_LATE)
        values["error"]?.let { return Returned.Refused(if (it == "access_denied") SignInFailure.NOT_FINISHED else SignInFailure.PAGE_PROBLEM) }
        val code = values["code"].orEmpty()
        if (code.isEmpty() || code.length > 512) return wrong
        return Returned.Code(code)
    }

    fun exchangeForm(config: SignInConfig, code: String, verifier: String): Map<String, String> = linkedMapOf(
        "grant_type" to "authorization_code", "code" to code, "redirect_uri" to config.returnAddress, "client_id" to config.clientId, "code_verifier" to verifier,
    )

    fun renewForm(config: SignInConfig, refresh: String): Map<String, String> = linkedMapOf("grant_type" to "refresh_token", "refresh_token" to refresh, "client_id" to config.clientId)

    /**
     * The token endpoint's answer. Only a clear "no" from the server ends a sign-in (S13); no connection, a server
     * failure, a redirect or a page keep what the phone has (S14). [before] is the pair being renewed: a server that
     * sends no new renewal token means the old one stays.
     */
    fun tokens(reply: Reply, now: Long, before: Tokens? = null): TokenAnswer {
        if (reply !is Reply.Answer) return TokenAnswer.NoAnswer(failed = false)
        if (reply.status in 400..499) return TokenAnswer.Refused
        if (reply.status !in 200..299) return TokenAnswer.NoAnswer(failed = true)
        val access = reply.fields["access_token"].orEmpty()
        if (access.isEmpty() || !reply.fields["token_type"].orEmpty().equals("bearer", ignoreCase = true)) return TokenAnswer.Refused
        val seconds = reply.fields["expires_in"]?.toDoubleOrNull()?.takeIf { it > 0 && it < 366 * 86_400.0 }?.toLong()
        return TokenAnswer.Got(Tokens(access, reply.fields["refresh_token"]?.takeIf { it.isNotEmpty() } ?: before?.refresh, if (seconds == null) 0 else now + seconds * 1000))
    }

    /** True when the clock says the token is about to run out and there is something to renew it with (S11). */
    fun renewDue(tokens: Tokens, now: Long): Boolean = tokens.refresh != null && tokens.expiresAt != 0L && now >= tokens.expiresAt - RENEW_BEFORE_MS

    /** The first sentence for a sign-in that the token endpoint did not complete. */
    fun failure(answer: TokenAnswer): SignInFailure? = when (answer) {
        is TokenAnswer.Got -> null
        TokenAnswer.Refused -> SignInFailure.REFUSED
        is TokenAnswer.NoAnswer -> if (answer.failed) SignInFailure.SERVER_FAILED else SignInFailure.NO_CONNECTION
    }

    /** `number.number.number` as three numbers; null for anything else. */
    private fun version(text: String?): List<Int>? {
        val parts = text?.trim()?.split(".") ?: return null
        if (parts.size != 3 || parts.any { it.isEmpty() || it.length > 4 || !it.all { c -> c in '0'..'9' } }) return null
        return parts.map { it.toInt() }
    }

    /**
     * True when the server accepts only a newer app. A minimum that is not a version is no minimum (as on the
     * server, so a mistyped setting locks nobody out); an app version that cannot be read is older than any minimum.
     */
    fun mustUpdate(appVersion: String, minimum: String?): Boolean {
        val need = version(minimum) ?: return false
        if (need.all { it == 0 }) return false
        val have = version(appVersion.substringBefore("-")) ?: return true
        for (i in 0..2) if (have[i] != need[i]) return have[i] < need[i]
        return false
    }

    /** The ID of the person a start answer is about; null when it names nobody (S30). */
    fun who(answer: Map<String, Any?>): String? = (answer["user"] as? String)?.trim()?.takeIf { it.isNotEmpty() && !it.equals("Guest", ignoreCase = true) }

    /**
     * The server's `bootstrap` answer, as plain values (a JSON object as a Map, a list as a List; the app's
     * `settingsMap` makes them). [kept] are the lock numbers already on the phone.
     */
    fun start(answer: Map<String, Any?>, appVersion: String, kept: LockNumbers?): Start {
        val user = who(answer) ?: return Start.Unreadable
        val minimum = answer["minimum_app_version"] as? String
        if (mustUpdate(appVersion, minimum)) return Start.Update(appVersion, minimum.orEmpty().trim())
        fun texts(value: Any?, field: String? = null): List<String> = (value as? List<*>).orEmpty().mapNotNull {
            (if (field == null) it else (it as? Map<*, *>)?.get(field)) as? String
        }
        val person = SignedIn(
            user, (answer["full_name"] as? String)?.trim().orEmpty().ifEmpty { user }, answer["manager"] == true,
            roles = texts(answer["roles"]), sites = texts(answer["sites"], "label"),
        )
        @Suppress("UNCHECKED_CAST")
        val sent = (answer["settings"] as? Map<String, Any?>).orEmpty()
        // Settings that are not an object are not guessed at: the defaults, and it is said (never silently).
        val unreadable = if (answer["settings"] != null && answer["settings"] !is Map<*, *>) listOf("settings: not an object; the defaults are used.") else emptyList()
        // Read once to know the server's lock numbers (then inside the hard limits), and again with the stricter ones.
        val parsed = AppSettings.parse(sent)
        val lock = LockNumbers.of(parsed.settings).stricter(kept)
        val settings = ParsedSettings(AppSettings.parse(sent + lock.asSettings()).settings, unreadable + parsed.problems)
        return Start.Go(person, settings, lock, newerServer = (answer["contract"] as? String) !in KNOWN_CONTRACTS)
    }

    /** Whose data the phone holds, against who just signed in (S24, S25). Compared exactly: an ID, not a name. */
    fun earlier(keptUser: String?, user: String): Earlier = when {
        keptUser.isNullOrEmpty() -> Earlier.NOBODY
        keptUser == user -> Earlier.SAME_PERSON
        else -> Earlier.DIFFERENT_PERSON
    }

    /**
     * The screen in front of the app's own screens; null when the app itself is shown. Decided here, never by the
     * person. "Update the app" comes before everything (S20). Behind the fingerprint ([open]) only a signed-in
     * person sees the app. At the door a key on the phone always wins, and a key is made only after a sign-in.
     *
     * @param waiting a finished sign-in waits in memory for the key to be made.
     * @param standIn a test build without a server: nobody signs in, and the app's screens are stand-ins.
     */
    fun screen(key: KeyState, loss: KeyLoss?, open: Boolean, door: Door, waiting: Boolean, standIn: Boolean): Welcome? = when {
        door is Door.Update -> Welcome.UpdateApp(door.have, door.need)
        open && (standIn || door is Door.In) -> null
        !open && key == KeyState.PRESENT -> Welcome.Unlock
        !open && key == KeyState.LOST -> Welcome.KeyGone(loss ?: KeyLoss.REMOVED)
        !open && (standIn || (waiting && door is Door.In)) -> Welcome.MakeKey
        door is Door.Busy -> Welcome.Working
        door is Door.Stuck -> Welcome.Stuck(door.sentence, door.retry)
        door is Door.Out -> Welcome.NeedsSignIn(door.why, door.started)
        // "In" without a key and without tokens waiting: the key went while the app was open. Sign in again.
        else -> Welcome.NeedsSignIn()
    }

    /** What a person reads when the start call did not answer with a start. */
    fun startTrouble(outcome: Outcome): SignInFailure = when (outcome) {
        Outcome.NOT_ALLOWED -> SignInFailure.NOT_ALLOWED
        Outcome.NO_CONNECTION -> SignInFailure.NO_CONNECTION
        else -> SignInFailure.WHO_UNKNOWN
    }
}
