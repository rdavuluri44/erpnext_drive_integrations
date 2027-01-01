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
 * | S13 | 401 and the renewal refused: 400 or 401 with `error`       | signed out: the tokens go; the person's other data stays for them   | SignInTest s13; AccountTest s13 |
 * |     | `invalid_grant` or `invalid_client` only; also             |                                                                     | |
 * |     | `unauthorized_client` while the admin's switch is yes (S35)|                                                                     | |
 * | S14 | the renewal got no answer (no connection, server failure,  | the tokens are kept; not signed out                                 | SignInTest s14; AccountTest s14 |
 * |     | a 429 or any other refusal, a page, a redirect)            |                                                                     | |
 * | S15 | 401 again right after a good renewal                       | signed out (never a loop)                                           | AccountTest s15 |
 * | S16 | sign-out (asked once in a dialog)                          | everything is wiped (the list is at `Account.wipe`), then the server| AccountTest s16 |
 * |     |                                                            | is told, best effort (alert address removed, then the token         | |
 * |     |                                                            | revoked); the person reads only "successful"                        | |
 * | S17 | sign-out without a connection                              | the same wipe and the same sentence: nothing about the server shown | AccountTest s17 |
 * | S18 | a second phone signs in for the same person                | this phone learns it only when the server refuses its token: S13.   | AccountTest s13 (app side) |
 * |     |                                                            | (The server does not end the older phone today.)                    | |
 * | S19 | the person disabled on the server                          | at sign-in: "may not use the app" (403) or S13; later: S13 or S15   | AccountTest s19, s15 |
 * | S19b| DA-1: 403 `no_access` or 401 `account_disabled`; any other | those two only: the account's data, grants, faces and unsent work   | AccountTest da1 |
 * |     | 403 of the start                                           | go; another 403, a 429 or another 4xx refusal of the start keeps    | SignInTest s19b |
 * |     |                                                            | everything: "try again later" (S26 path)                            |                 |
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
 * | S31 | a bootstrap with P141-P143 and M3 (`employee_name`,         | read as the server sends them, lists also as JSON text, yes/no as   | SignInTest s31; AccountTest s31 |
 * |     | `role_word(s)`, `latest_app_version`, `app_download_url`,  | "true"; the role line is "Name (Supervisor)", never the user ID;    | |
 * |     | `has_mailbox`, `mailboxes`, `settings`, `settings_version`)| yes/no settings arrive as "yes" and "no"                            | |
 * | S32 | `latest_app_version` newer than the app                    | one line "A newer version of the app is ready", the download page's | SignInTest s32; AccountTest s31 |
 * |     |                                                            | address as text, only on the app's own server (https); never opened;| |
 * |     |                                                            | equal, older, longer than 40 or not a version: no line              | |
 * | S34 | the app not opened for `key_unused_days` (owner-only, 1 to  | signed out: the tokens go (as S13), the server is told (revoke,     | SignInTest s34; AccountTest s34 |
 * |     | 90, 7 by default; S2 on #225)                              | alert address), "This app was not opened for too long ..."; within  | |
 * |     |                                                            | the days: in. Measured by the time since boot within one start of   | |
 * |     |                                                            | the phone; after a restart the phone's clock is a first check only: | |
 * |     |                                                            | too long by it shows nothing kept (Busy) until the start answer     | |
 * |     |                                                            | decides by the server's own time (offline, B46 shows nothing first);| |
 * |     |                                                            | every start answer is checked, only one an opening asked for counts | |
 * |     |                                                            | as a use (not the open app's own); any ending of a sign-in clears | |
 * |     |                                                            | it, so signing in again: in                                         | |
 * | B46 | no start answer for `offline_lock_hours` (1 to 24)         | nothing kept is shown: Busy, then "Try again" (the sign-in stays).  | AccountTest b46 |
 * |     |                                                            | Same start: by the time since boot since the last answer; after a   | |
 * |     |                                                            | restart the phone's clock only with automatic time on, not before   | |
 * |     |                                                            | the last use and within the hours of the answer's server time       | |
 * | S35 | 400 or 401 with the OAuth `error` `unauthorized_client`    | the admin's `signout_on_unauthorized_client` (B70, default no): yes | SignInTest s35 |
 * |     | (the login service no longer accepts this app)             | ends the sign-in as S13; no keeps the tokens as S14 (no answer)     | |
 * | S33 | the return path                                            | `/signed-in` by default (the owner, 1 Dec: `/app/signed-in` is refused);  | test_mobile_native.py |
 * |     |                                                            | the App Link filter takes the same setting                          | |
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
    NOT_SET_UP("This copy of the app is not set up to sign in anywhere. Ask your admin for the right app."),
    NO_BROWSER("This phone has no browser to sign in with. Switch one on in the phone's Settings, then come back."),
    NOT_EXPECTED("No sign-in was in progress on this phone, so that link was not used."),
    WRONG_LINK("That link did not belong to the sign-in this phone started, so it was not used. Sign in again."),
    TOO_LATE("Signing in took longer than 10 minutes, so it was stopped. Sign in again."),
    NOT_FINISHED("The sign-in was not finished in the browser. Sign in again."),
    PAGE_PROBLEM("The sign-in page reported a problem, so you are not signed in. Sign in again."),
    REFUSED("The company system did not accept this sign-in. Sign in again."),
    NO_CONNECTION("No connection, so the sign-in could not be finished. Sign in again when you have signal."),
    SERVER_FAILED("The company system has a problem right now, so you are not signed in. Sign in again in a few minutes."),
    UNSAFE(com.example.erp.core.UNSAFE),
    CLOCK_WRONG(com.example.erp.core.CLOCK_WRONG),
    ENDED("The company system ended your sign-in on this phone. It does that when you sign out in the browser, after a long pause, or when your account is switched off. Sign in again."),
    NOT_ALLOWED("You are signed in, but this account may not use the app. Ask your admin."),
    TRY_LATER("This did not work just now. Please try again later."),
    WHO_UNKNOWN("You signed in, but the company system could not be asked who you are, so nothing was kept on this phone."),
    /** P216 (S9): `refresh_reused`, the server ended the sign-in because its renewal token was sent again. Blames nobody. */
    REUSED("For safety, this sign-in on the phone has ended. Sign in again."),
    /** `sign_in_expired`: the sign-in passed the server's maximum age (30 days by default). */
    TOO_OLD("Your sign-in on this phone is too old, so it has ended for safety. Sign in again."),
    UNUSED("This app was not opened for too long, so you are signed out on this phone. Sign in again."),
    OFFLINE_TOO_LONG("The app was without a connection for too long, so it shows nothing until the company system is reached. Connect to the internet. The app tries again by itself."),
}

/** The tokens the app keeps. [expiresAt] is the phone's clock in milliseconds; 0 when the server did not say. */
data class Tokens(val access: String, val refresh: String?, val expiresAt: Long) {
    /** One text for one write into the safe, so a renewed pair can never be half stored. */
    fun sealed(): String = listOf(access, refresh.orEmpty(), expiresAt.toString()).joinToString("\n")

    /** Never the pair itself in a log or a crash report (b61 review). */
    override fun toString() = "Tokens"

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
    data class Code(val code: String) : Returned {
        override fun toString(): String = "Code(…)" // P392: never a code in a log
    }

    data class Refused(val why: SignInFailure) : Returned
}

/** The token endpoint's answer, sorted. */
sealed interface TokenAnswer {
    data class Got(val tokens: Tokens) : TokenAnswer

    /** The server said no: the code or the renewal is worthless. */
    data object Refused : TokenAnswer

    /** P216 (S9): the server ended this sign-in with its own code ([SignIn.ENDING_CODES]); [why] is what the person reads. */
    data class Ended(val why: SignInFailure) : TokenAnswer

    /**
     * Nothing usable came back; the server did not say no. [failed] when it answered with a failure of its own.
     * [unsafe]: the connection was refused as not safe ([Reply.Unsafe]), never "no connection"; the sign-in is kept.
     * [raced] (P216, `refresh_raced`): another renewal of the same token won; the pair it stored is read again.
     * [paused] (P216, `client_revoked`): the server does not take this app for now; nothing was ended, tried again later.
     */
    data class NoAnswer(val failed: Boolean, val unsafe: Reply.Unsafe? = null, val raced: Boolean = false, val paused: Boolean = false) : TokenAnswer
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

/**
 * Who the server says is signed in, and what it lets the app know about them (API.md `bootstrap`). Roles are shown,
 * never trusted: every call checks them on the server.
 */
data class SignedIn(
    val user: String,
    val fullName: String,
    val manager: Boolean,
    val roles: List<String>,
    val sites: List<String>,
    /** P142: the Employee's name, or the user's full name without an Employee record. */
    val employeeName: String = fullName,
    /** P142: the organisation's word for what the person is (`role_word`, the first that applies) and all that apply. */
    val roleWord: String? = null,
    val roleWords: List<String> = emptyList(),
    /** P142, P143: the release the download page really offers (null: none), and the page's address. */
    val latestAppVersion: String? = null,
    val appDownloadUrl: String? = null,
    /** M3: every mailbox the person reaches, and the first. Mail is offered only with `has_mailbox` (Access R9). */
    val mailboxes: List<String> = emptyList(),
    val officeMailbox: String? = null,
    /** P141: the number of the settings in force (0 until the first is recorded); null when the server sent none. */
    val settingsVersion: Int? = null,
    /** P349: the server offers the person's own face for the check-in hint (`own_face`); null on a server without it. */
    val ownFace: OwnFace.Offer? = null,
    /** P383: the exact name to type on a computer's sign-in page (`signin_user`, P284); null: the server has not told it. Never logged. */
    val signinUser: String? = null,
) {
    /**
     * "Name (Supervisor)" (P142), or the name alone when no word applies. Never the user ID, which is a mail address:
     * a name that is the ID (the server's last fallback) or holds an "@" is "Signed in".
     */
    val label: String get() {
        val name = shownName ?: "Signed in"
        return roleWord?.let { "$name ($it)" } ?: name
    }

    /** The person's name as it may be shown (the account button's letters too); null when only the user ID is held. */
    val shownName: String? get() = employeeName.takeIf { it != user && '@' !in it }
}

/** What the server's `bootstrap` means for this app. */
sealed interface Start {
    /**
     * @param newerServer the server's `contract` is one this app was not built against (S21).
     * @param lock the lock numbers to use and to keep: the stricter of the phone's and the server's (S23).
     */
    data class Go(val person: SignedIn, val settings: ParsedSettings, val lock: LockNumbers, val newerServer: Boolean, val contract: String? = null) : Start

    /** The server accepts only a newer app (S20). */
    data class Update(val have: String, val need: String) : Start

    /** The answer does not say who the person is (S30). */
    data object Unreadable : Start
}

/**
 * S34: one use of the app: the server's own time in milliseconds (from its start answer's `server_now_utc`; null when
 * there was none), the phone's clock, the time since the phone started, and which start of the phone it was (its boot
 * count; -1: unknown).
 */
data class UseMark(val serverMs: Long?, val wallMs: Long, val sinceBootMs: Long, val boot: Int)

/** What the phone does with what it holds when a sign-in names a person. */
enum class Earlier { NOBODY, SAME_PERSON, DIFFERENT_PERSON }

/** Where the sign-in stands, for the screens. */
sealed interface Door {
    /** Nobody is signed in. [why] the last sign-in ended or failed; [started] one is under way in the browser. */
    data class Out(val why: String? = null, val started: Boolean = false) : Door

    /** The return from the browser is being checked with the server. */
    data object Busy : Door

    /** Signed in. [problems] are the settings the server sent wrongly. */
    /** [contract]: the start answer's `contract`, so a screen is offered only where the server has its calls (b113). */
    /** [accessChanged] (P396): this start answer's access is not the one the app showed before; the person is told. */
    data class In(val person: SignedIn, val newerServer: Boolean = false, val problems: List<String> = emptyList(), val facts: Facts? = null, val contract: String? = null, val accessChanged: Boolean = false) : Door

    data class Update(val have: String, val need: String) : Door

    /**
     * Signed in, but the app cannot go on. [noAnswer] (b133): the server gave no answer at all (no connection, or the call's
     * time limit). [quick] (P308): the start's own quick tries apply (`StartWait`): no answer or a server failure (5xx),
     * also past the offline hours; any other stuck start (a gateway's 403, a refused safe connection, a paused app) keeps
     * Recovery's pace.
     */
    data class Stuck(val sentence: String, val retry: Boolean, val noAnswer: Boolean = false, val quick: Boolean = false) : Door
}

object SignIn {
    /** The server's own function names (Frappe's OAuth provider and the app's start call). */
    const val AUTHORISE = "frappe.integrations.oauth2.authorize"
    const val TOKEN = "frappe.integrations.oauth2.get_token"
    const val REVOKE = "frappe.integrations.oauth2.revoke_token"
    const val BOOTSTRAP = "erpnext_drive_integrations.custom_hr.api.bootstrap"
    const val REGISTER_PHONE = "erpnext_drive_integrations.mobile_push.api.register_device"
    const val FORGET_PHONE = "erpnext_drive_integrations.mobile_push.api.unregister_device"
    const val SCOPE = "all openid"

    /** The server's code lives 10 minutes; a return after that is not tried. */
    const val RETURN_WITHIN_MS = 10 * 60_000L

    /** A token is renewed this long before it runs out, so a call never leaves with one about to die. */
    const val RENEW_BEFORE_MS = 60_000L

    /** The `contract` fingerprints of the server versions this app was built against (P104). */
    // efcb14974f4d and 5d654d7d7377 (912e282): #218's p155/roles-and-switch (1 Dec 2026); bootstrap's shape is unchanged.
    // 296332beea50 (c27242c1): #218 without the face switch, a PM anywhere is one everywhere, G4, Q5 (1 Dec 2026).
    // 64089e43b406 (1dd261c8): P141-P143 (settings, role words, release, mailboxes), P157 (every write once), P150
    // (crash reports, Cockpit cards), the return path `/signed-in` (1 Dec 2026).
    // 812c91d84a95 (cf8dc20): P118 approvals, P144 pay privacy. 301c914b7eed (ead47fb, the test site since 2 Dec 2026):
    // Poor GPS sites (not additive: no location only there), `captured_by_name`, HR confirmations once in `waiting`.
    val KNOWN_CONTRACTS = setOf(
        "c41365d957e6", "efcb14974f4d", "5d654d7d7377", "296332beea50", "f146733e58b8", "a6edef44805b", "64089e43b406", "812c91d84a95", "301c914b7eed",
        // 3a83b2c49787 (3da0443): settings by their types, `may_ask_reregistration` on `team`, `seq` on alerts (additive).
        // test/p82-signup (2 Dec 2026, all additive): 27366772fbf6 and 3fd8eddd9530 (the P82 sign-up before and after its
        // alignment), 4fc7b8f3ddfa and 92d4d1534890 (S1-S6 joined with P82; the test site should report 92d4d1534890).
        // 5ce39daadfb9 (p82/erp-signup) and defb6bc1b5de (test/p82-signup, the build the test site should report now).
        "3a83b2c49787", "27366772fbf6", "3fd8eddd9530", "4fc7b8f3ddfa", "92d4d1534890", "5ce39daadfb9", "defb6bc1b5de",
        // 62148e689e35: the owner's launch round 2 (the test site from 5 Dec 2026), with P172/P173: the signed check-in with
        // its step (`check_in_cue`). f35a04c22c24: launch rounds 3 to 6 (test/launch-round-6, what the test site reports
        // from 6 Dec 2026); the own check-in's part is unchanged from round 2.
        "62148e689e35", "f35a04c22c24",
        // 9dcad2aef121: round 8 (test/launch-round-8, the test site from 6 Dec 2026): CI-2 decoded bytes, CI-7 signed place fields.
        "9dcad2aef121",
        // cc5065183fe5: p157/late-saves (0870cc1, additive): `made_at` and `clock_offset_s` on `self_correct` and the team
        // tasks' `add` and `act`, `late_save_max_days`, the refusals `too_old_to_save`, `time_invalid`, `online_only`.
        "cc5065183fe5",
        // 4aec240c266b: the owner's main before our server PRs S1-S3 (10 Dec 2026). 58bea1355f79: with S3 (additive:
        // `auto_checkout_at` on `my_attendance`). Both kept, so a rolled-back server is not reported as newer.
        "4aec240c266b", "58bea1355f79",
        // af4dd9747dd0: our server PR S4 (names and role words beside other people, NM-1; additive). 3b1c4c8c58ca: S4
        // with S5 (the boundary walk's `seq`, `session_open` with `yours`, `busy`; additive; BoundaryWalk.SEQ_CONTRACTS).
        "af4dd9747dd0", "3b1c4c8c58ca",
        // 10 Dec 2026, b85 (additive): 99c825c543ce, S6 alone (P213: the receivers' silent mark, last four digits,
        // `number_check_receiver_add` and `_remove`); 5222f136c096, S7 alone (P214: an online check-in's own time,
        // `marks_final`, `send_wake`). The fingerprint of S1 to S7 merged together is added when it is known.
        "99c825c543ce", "5222f136c096",
        // 10 Dec 2026, b85 recheck: b68ab49e6a51, S6 as its final PR #318 (the server changed after 99c825c543ce);
        // ca5cbfaaff58, S1 to S5 with S7 merged together (what our test ERPNext reports).
        "b68ab49e6a51", "ca5cbfaaff58",
        // 11 Dec 2026, b86 (additive): dc161e3d7a9a, S8 alone (P215, PR #319: zones per site, `outside_zones` on check-ins
        // and approvals, `review_many`'s `review_one_by_one` skip, the zone walk's `walk_open`). Built without S5.
        "dc161e3d7a9a",
        // 11 Dec 2026, b86 review (additive): 5e492f859333, S8 as PR #319 after a9b7a3ca (one open invitation per
        // person and site, `token_already_open`; `department` on people rows). dc161e3d7a9a stays known as the earlier one.
        "5e492f859333",
        // 11 Dec 2026, b87 (additive): d9d9d8da3701, S9 (P216, the renewal grace, `refresh_reused`, `refresh_raced`,
        // `sign_in_ended`, `client_revoked`; the admin's request trace `admin_request_trace`).
        "d9d9d8da3701",
        // 11 Dec 2026, b92 (additive): 0290a0959b72 and 2f46d81a615b, S5 renewed (the boundary walk's `seq`;
        // BoundaryWalk.SEQ_CONTRACTS); 89bdaff6678a, S8 after the owner's review (zone decisions on the key phone with a
        // `reason`, `phone_only`, `reason_needed`; Zones.ZONE_CONTRACTS). 5e492f859333 stays known as the earlier one.
        "0290a0959b72", "2f46d81a615b", "89bdaff6678a",
        // 11 Dec 2026, b95 (additive): e63c2e9a2173, S10 (P217, the signed decisions: `X-Signed-Decision` on every
        // verify, approve and pay, the refusals `signature_*`, `rekey_undo`; core SignedDecision).
        "e63c2e9a2173",
        // 11 Dec 2026, b96 (additive): af73aa097477, S10 (P217) before the owner's main was merged in; 08feda27490c, S10 as
        // PR #328 merged with the owner's main e69a80e2 (S1 to S3); neither has S5's `seq` nor S8's zones. 1e27474ad5a5, S10 as
        // PR #328 at 95dd9505, merged with the owner's main b54a4375 (S4, S5): S5's `seq` (BoundaryWalk.SEQ_CONTRACTS), no zones.
        "af73aa097477", "08feda27490c", "1e27474ad5a5",
        // 11 Dec 2026, b96 (additive): d0428a2c64e4, the owner's join of S4 to S9 with P220; 669353f820fe, that join with
        // the P215 follow-up; ec963aa6c1ef, the P215 follow-up on our S4-S9 test join. All three carry S5's `seq` and S8's
        // zones (BoundaryWalk.SEQ_CONTRACTS, Zones.ZONE_CONTRACTS).
        "d0428a2c64e4", "669353f820fe", "ec963aa6c1ef",
        // 12 Dec 2026, b100 (additive): 2fcbbe845df8, S10 (PR #328 at dec96694) joined onto the owner's main 7bb79a40: S5's
        // `seq` and S8's zones (BoundaryWalk.SEQ_CONTRACTS, Zones.ZONE_CONTRACTS).
        "2fcbbe845df8",
        // 14 Dec 2026: the renewed fingerprint of #364 (P243).
        // 13 Dec 2026, b112 (additive): bf73e5977e28, batch S-D (R17, R18: `attendance_exception_photo`,
        // `attendance_exception_detail.can_record_day`, `attendance_exception_record_day`); S5's `seq` and S8's zones.
        "bf73e5977e28",
        // 14 Dec 2026: the renewed fingerprint of #360 (P241).
        // 13 Dec 2026, b108 (additive): 11477f79132f, the server's private-network join (`custom_hr.api.pn_join`, a signed
        // decision; core PrivateNetwork.JOIN_CALL) on the owner's main: S5's `seq` and S8's zones (BoundaryWalk.SEQ_CONTRACTS, Zones.ZONE_CONTRACTS).
        "11477f79132f",
        // 13 Dec 2026, b110 (additive): b0a2a89e096e, the owner's P237 with P145 (not merged yet): `leave_apply`,
        // `leave_cancel`, `my_leave`, `my_attendance` with `month`, `team` with `offset` (core LeaveSend, Outbox C51, C52).
        "b0a2a89e096e",
        // 13 Dec 2026, b111 (additive): b584ec7f6d4e, P238 on the owner's main 88445c35 (not merged): every approval's
        // amount and `money`, `approval_document`, `approval_amend`; with S5's `seq` and S8's zones.
        "b584ec7f6d4e",
        // 14 Dec 2026, b113 (additive): fa6ff30a58d0, the owner's needs 8, 9, 10 after the Opus review (#362, not merged yet;
        // `admin_setting_set` `before`, `save_site` `modified` and kept `enabled`): the admin's jobs from the key
        // phone, `admin_users`, `admin_role_set`, `admin_user_enable`, `admin_settings`, `admin_setting_set`, `save_site` and
        // `create_shifts` with `reason` and `request_id` (core AdminPhone.ADMIN_CONTRACTS); S5's `seq` and S8's zones.
        "fa6ff30a58d0",
        // 14 Dec 2026, b118: the owner's main after each merge of our server PRs (merge order #365, #359, #364, #360, #362),
        // each carrying all merged before it, with S5's `seq` and S8's zones: 3d64c8d6d057 after #364 (P243, exceptions and
        // the record day; with #359's leave), 29d3a1b6e527 after #360 (P241, the private-network join), 215c6c8cbc7d after
        // #362 (P242, the admin's jobs; AdminPhone.ADMIN_CONTRACTS), the owner's main today. #361 (P238) is not merged.
        "3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d",
        // 15 Dec 2026, b117 on #383 (additive): ca1b57b0b8a3, sg-hr-writes on the owner's main 144dda54 (not merged): HR's work
        // for other people from the key phone (core HrWrites.CONTRACTS, with `payroll_done` and `status_changed`); with #359's
        // leave, S5's `seq`, S8's zones and #362's admin jobs; with the owner's answers on #383 (Q3, Q4, Q5, Q8, Q10, Q11,
        // Q13: leave days, mobile and mail, the owner's switch for marking, made offline). Replaces the unmerged
        // 56a8fce8a43e, 664b93eadcd8, 75e736c8345b, 5fc08c9617a6, 376d24e9eab2, a55aac3de641 and 6ca52315dac9 (the Opus reviews; Q5's second approver).
        "ca1b57b0b8a3",
        // a3beb9083b9d: the owner's P284 (#407, 16 Dec 2026, additive): `/login` forwards the phone client's OAuth
        // authorize to the sign-in service; `signin_user` in bootstrap. Carries everything 215c6c8cbc7d does.
        "a3beb9083b9d",
        // 17 Dec 2026, 18 Dec 2026: P284 (additive) 4eb884e227ec, and P288 db4e6b1afd16 on the owner's main 28cdbc4b, with the site entry and exit
        // times (`fence_event`, `fence_claim`, `fence_day`; core FenceTimes.CONTRACTS); 19 Dec 2026: 8ae66ec98b64, P288 on the owner's
        // main b75b0c49 (#361, #393), both sides kept, nothing of P288 changed.
        "db4e6b1afd16", "8ae66ec98b64",
        // 17 Dec 2026, #361 (P238) merged with the owner's main 462bbf62 (additive, no app-visible change): 04853b047267
        "04853b047267",
        // 19 Dec 2026: what the owner's main b75b0c49 serves (#361 with main 3d676dce, then #393; additive): e364eb40225b
        "e364eb40225b",
        // 17 Dec 2026, P299 on the owner's main 462bbf62 (additive): 3048e22cb2b4 (70f315748538 after the P293-to-P299 renumber, 19 Dec) on the owner's main with P284 (4eb884e227ec, also kept), every phone alert carries `alert_id`; retries,
        // a day's life for approval alerts, the push queue (server only). Carries everything of ca1b57b0b8a3.
        "4eb884e227ec", "3048e22cb2b4", "70f315748538",
        // 19 Dec 2026: P299 (#418) merged with the owner's main b75b0c49 (e364eb40225b): b00727192a23; both sides kept.
        "b00727192a23",
        // 19 Dec 2026 (additive): 0a9857c26983, P297 (#426) on the owner's main: new call `app_home`; `waiting` under the send-only token.
        "0a9857c26983",
        // 19 Dec 2026 (additive): fd05fb30087d, P297 (#426) merged with the owner's main 650d0171 (P299 #418).
        "fd05fb30087d",
        // 19 Dec 2026 (additive): d594da4ad1f9, P290 merged with the owner's main 78d6080f (not merged):
        // `face_registrations_list` (HR's list of new face registrations, core NewFaces) and `face_registration_decide`
        // without "check in first" for a first registration while the deciding project manager has no confirmed face;
        // with everything of that main. It replaced the unreleased d1407fa05658, 4bbf0eed2835, cc8870aac3e3 and 59aeb792f3be.
        "d594da4ad1f9",
        // 19 Dec 2026 (additive): 3e67820e6eab, P288 (#417) merged with the owner's main d24a8c70 (fd05fb30087d).
        "3e67820e6eab",
        // 20 Dec 2026 (additive): 272004e00d84, P288 (#417) merged with the owner's main b3d1db70 (d594da4ad1f9).
        "272004e00d84",
        // 16 Dec 2026: ca1b57b0b8a3, the owner's main after #383 merged (462bbf62): HR's work for other people (core
        // HrWrites.CONTRACTS), with everything of 215c6c8cbc7d; no HR requests (not in HrRequests.CONTRACTS).
        // fedeecfdd66f: #391 on that main (additive): HR's requests for other people (core HrRequests.CONTRACTS) too.
        // dc5d92087e8c (#391 alone: sh-hr-requests on the owner's main a20c8933) was never merged.
        // 19 Dec 2026: 84283ae39460, #391 with the owner's main b75b0c49 (#361 P238, #393) merged in; additive, both sides kept.
        // 20 Dec 2026 (additive): fc2bda881496, #391 (HR's requests) merged with the owner's main 6621fdd9; both sides kept.
        "fedeecfdd66f", "ca564738c547", "84283ae39460", "fc2bda881496",
        // 20 Dec 2026 (additive): 16a549d1e82a, #391 (HR's requests) merged with the owner's main 83b6feab (P288 #417); both sides kept.
        "16a549d1e82a",
        // P291 (#419), the approver's role, on #391: 0fa4b2bb04ff (18 Dec 2026); 2f58301064fe (19 Dec 2026, on #391 at e03bffd5).
        // 20 Dec 2026 (additive): c6c9bc675119, P291 (#419) on #391 at faacd011 (the owner's main 6621fdd9); both sides kept.
        "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119",
        // 20 Dec 2026 (additive): 020a21ee72f5, P291 (#419) on #391 at cd31e40f (the owner's main 83b6feab); both sides kept.
        "020a21ee72f5",
        // 20 Dec 2026 (additive): 45c1662f4a50, P310: the task calls read the setting tasks_soon_days; nothing else changes.
        "45c1662f4a50",
        // 20 Dec 2026 (additive): 6fb98e0d2abf, P310 merged with the owner's main 2f9786dc; both sides kept.
        "6fb98e0d2abf",
        // 20 Dec 2026 (additive): 274a0b14753c, P310 merged with the owner's main 83b6feab (272004e00d84); both sides kept.
        "274a0b14753c",
        // 20 Dec 2026 (additive): 3318ed07602a, P310 merged with the owner's main 399fd2dd (020a21ee72f5); both sides kept.
        "3318ed07602a",
        // 20 Dec 2026 (additive): cd5d3d2ab7ee, P316: `review` / `review_many` take an optional `cause` with Reject, and `attendance_exception_review` a tapped `action_choice` (it replaced the unreleased 431c959f3c90).
        "cd5d3d2ab7ee",
        // 20 Dec 2026 (additive): 8e95269e8bd6, P316 merged with the owner's main 08b55513; both sides kept.
        "8e95269e8bd6",
        // 20 Dec 2026, P302 (additive): 2d87382645f9, corner points in the edge walk (`start` `way`, a typed corner, `boundary_corner_min_stood`; BoundaryWalk.CORNER_CONTRACTS).
        "2d87382645f9",
        // 20 Dec 2026, P302 (additive): fe2180b24980, the corner points merged with the owner's main 399fd2dd (#419 020a21ee72f5); settings B79-B82.
        "fe2180b24980",
        // 21 Dec 2026, P302 (additive): 1311a1388d16, the corner walk's own crossing sentence (owner, #430) on the owner's main e91e0b61.
        "1311a1388d16",
        // 21 Dec 2026 (additive): 1c7fd88a7909, P310 merged with the owner's main e72aa193 (1311a1388d16); both sides kept.
        "1c7fd88a7909",
        // 21 Dec 2026 (additive): 6798e23f5201, P316 merged with the owner's main 02b4f654 (P302 corner walk, #430); both sides kept.
        "6798e23f5201",
        // 20 Dec 2026 (additive): 490ec160f0ec, P313 on the owner's main 83b6feab: `approvals` also sends `checkout_outside_fence`.
        // 21 Dec 2026 (additive): b1d0ba18307e, P313 on the owner's main 08b55513; both sides kept.
        "490ec160f0ec", "b1d0ba18307e",
        // 21 Dec 2026 (additive): 72a591ce189d, P313 on the owner's main a08b3f49 (#430 1311a1388d16); both sides kept.
        "72a591ce189d",
        // 21 Dec 2026 (additive): bfb2db5c9d8d, P310 merged with the owner's main 8bcfa2bb (72a591ce189d); both sides kept.
        "bfb2db5c9d8d",
        // 21 Dec 2026 (additive): b931936690b6, P316 merged with the owner's main 8bcfa2bb (P313, 72a591ce189d); both sides kept.
        "b931936690b6",
        // 21 Dec 2026 (additive): 0286ab0788c0, P352/P353: `register_device` answers `waiting` (a count); the app reads its Inbox again.
        "0286ab0788c0",
        // 21 Dec 2026 (additive): cf96263c3e3f, P331 adds upload_test_report (phone reports) on the owner's main 8bcfa2bb (72a591ce189d); 98e28489cc68, P331 merged with the owner's main 6e64c2fc (P316, b931936690b6); both sides kept.
        "cf96263c3e3f", "98e28489cc68",
        // 20 Dec 2026, P298 on P302 (additive): 6dbc54010b83, a zone drawn on the map (`bootstrap` `drawn_zones`, `site_zones.propose_drawn`, `site_map`, `start` `confirm`).
        "6dbc54010b83",
        // 21 Dec 2026, P298 after the Opus review (additive): 21970997e75f, `site_map` URL-encodes the site in its `url`.
        "21970997e75f",
        // 21 Dec 2026 (additive): 3140ae79b584, P298 merged with the owner's main 6e7fe5b7 (b931936690b6); both sides kept.
        "3140ae79b584",
        // 21 Dec 2026 (additive): 18bc581c5304, then `site_map_file` answers with no-store and nosniff.
        "18bc581c5304",
        // 21 Dec 2026 (additive): 5612f99a564c, then the site map upload only from the private side (Opus review).
        "5612f99a564c",
        // 21 Dec 2026 (additive): dc89fc661a31, P310 merged with the owner's main 6e64c2fc (b931936690b6); both sides kept.
        "dc89fc661a31",
        // 22 Dec 2026 (additive): e3f44921a022, P331 (98e28489cc68) merged with the owner's main 9fdbc5a1 (P310, dc89fc661a31); both sides kept.
        "e3f44921a022",
        // 22 Dec 2026 (additive): 95a2582b83b6, P298 (5612f99a564c) merged with the owner's main 9fdbc5a1 (dc89fc661a31); both sides kept.
        "95a2582b83b6",
        // 22 Dec 2026 (additive): 29eb5338091d, then `propose_drawn` refuses over the corner cap first (the owner's review).
        "29eb5338091d",
        // 22 Dec 2026 (additive): b71032abb88e, then `propose_drawn` refuses a non-list first (Opus review).
        "b71032abb88e",
        // 22 Dec 2026 (additive): 132a8f3b2130, P298 (b71032abb88e) merged with the owner's main a240569d (P331, e3f44921a022); both sides kept.
        "132a8f3b2130",
        // 22 Dec 2026 (additive): 253800c10e1c, P298: corners nested too deep refused, a drawing's own largest area (also in `decide_zone`).
        "253800c10e1c",
        // 22 Dec 2026 (additive): 38d2e50222a1, P352/P353 (0286ab0788c0) merged with the owner's main a240569d (P331, e3f44921a022); both sides kept.
        "38d2e50222a1",
        // 22 Dec 2026 (additive): d9f69f66ef7c, P298 (253800c10e1c) merged with the owner's main 73357ddca (P352/P353, 38d2e50222a1); both sides kept.
        "d9f69f66ef7c",
        // 21 Dec 2026 (additive): cbed8e6f3223, P349 on the owner's main 33a98440: the `own_face` call and bootstrap's `own_face` offer.
        "cbed8e6f3223",
        // 22 Dec 2026 (additive): a425e6c41bbe, P349 (cbed8e6f3223) merged with the owner's main a240569d (P331, e3f44921a022); both sides kept.
        "a425e6c41bbe",
        // 22 Dec 2026 (additive): dd07727b38fe, P349 (a425e6c41bbe) merged with the owner's main cca79145 (P352/P353, 38d2e50222a1); both sides kept.
        "dd07727b38fe",
        // 23 Dec 2026 (additive): 329b15b3ff9e, P349 (dd07727b38fe) merged with P298 (#476, d9f69f66ef7c); both sides kept.
        "329b15b3ff9e",
        // 22 Dec 2026 (additive): 89153dbb3a2b, P364's server part (admin work on a computer) on the owner's main a240569d (e3f44921a022).
        "89153dbb3a2b",
        // 22 Dec 2026 (additive): 6b84afbca833, P364's server part (89153dbb3a2b) merged with the owner's main 1385ee8a (P352/P353, 38d2e50222a1); both sides kept.
        "6b84afbca833",
        // 23 Dec 2026 (additive): 015040a7ec2c, P364 (6b84afbca833) merged with P349 on P298 (#482 on #476, 329b15b3ff9e); both sides kept.
        "015040a7ec2c",
        // 20 Dec 2026 (additive): e48a71ca195e, P315 (a decision per entry in review_many, has_photo) on the owner's main a64b2fc5;
        // 43c4b34fe2cb, P315 on his main 399fd2dd (#391, #419).
        "e48a71ca195e", "43c4b34fe2cb",
        // 0d1b73eaf3e8, P315 with `site` on `review_many` (mixed_sites), on his main 08b55513.
        "0d1b73eaf3e8",
        // 21 Dec 2026 (additive): e793d4c20318, P315 merged with the owner's main 8bcfa2bb (#447, #452 P313 72a591ce189d); both sides kept.
        "e793d4c20318",
        // 21 Dec 2026 (additive): 670cb2b9816b, the #457 review's review_many docstring on e793d4c20318.
        "670cb2b9816b",
        // 21 Dec 2026 (additive): af5aaa1d110a, P315 merged with the owner's main 6e64c2fc (#460 P316 b931936690b6); both sides kept.
        "af5aaa1d110a",
        // 22 Dec 2026 (additive): fc477f994ced, P315 (af5aaa1d110a) merged with the owner's main a240569d (P331, e3f44921a022); both sides kept.
        "fc477f994ced",
        // 22 Dec 2026 (additive): adeba4b6ab75, P315 (fc477f994ced) merged with the owner's main 2697ba4e (P352/P353, 38d2e50222a1); both sides kept.
        "adeba4b6ab75",
        // 23 Dec 2026 (additive): f23f9c9640d5, P315 (adeba4b6ab75) merged with P364 on P349 and P298 (#496, 015040a7ec2c); both sides kept.
        "f23f9c9640d5",
        // 23 Dec 2026 (additive): 6b6a70fde74a, P24 adds attendance_day_cancel, attendance_days_approved and attendance_day_cancelled, the entry state Cancelled, an exception kind (core ApprovedDays), and half_day in my_attendance, team and entry.
        "6b6a70fde74a",
        // 24 Dec 2026 (additive): 5d0e217dae26, P24 (6b6a70fde74a, and the shift on the worker's cancelled day) merged with P315 on P364, P349 and P298 (#457, f23f9c9640d5); both sides kept.
        "5d0e217dae26",
        // 24 Dec 2026 (additive): dae1d1feaab7, one fingerprint for a new zone and its approval (#225) on f23f9c9640d5.
        "dae1d1feaab7",
        // 24 Dec 2026 (additive): 2e05b45a4edb, P24 (5d0e217dae26) merged with one fingerprint for a new zone and its approval (dae1d1feaab7); both sides kept.
        "2e05b45a4edb",
        // 25 Dec 2026 (additive): 0bdd580b3682, an optional field sent only by the Desk in the Windows client (P198); no call of the app changed.
        "0bdd580b3682",
        // 25 Dec 2026 (additive): df1c4ee31634, the calls for the owner and the administrators (P398); no call of the app changed.
        "df1c4ee31634",
        // 25 Dec 2026 (additive): 0782269b987a, P390: the fingerprint covers more modules, hooks and records, on 2e05b45a4edb; no call changed.
        "0782269b987a",
        // 27 Dec 2026 (additive): fa5cc7eaf751, the two above joined (P390 with P398); no call of the app changed.
        "fa5cc7eaf751",
        // 28 Dec 2026 (additive): 21a43dea1f24, `person_block_state` and `person_unblock` for the admin's phone; no call of the app changed.
        "21a43dea1f24",
        // 29 Dec 2026 (additive): 602210afa813, `people` for `chat_link` and `chat_upload` (P181), `check_inside` before a mail to colleagues (P17); no call of the app changed.
        "602210afa813",
        // 29 Dec 2026 (additive): 0481f82df58f, `person_block` and `administrator_pause` answer a fourth step, `chat`; no call of the app changed.
        "0481f82df58f",
        // 29 Dec 2026 (additive): e47a0cfbdc69, `attendance_closing`, `attendance_closing_enter` and `attendance_closing_late_seen` (P416); no call of the app changed.
        "e47a0cfbdc69",
        // 1 Jan 2027 (additive): bf3c7d35401e, `file_rule` is new, `chat_upload` may answer `file_locked` and `file_macros`, and `mail_files.finish` also `file_uncheckable` (P17); no call of the app changed.
        "bf3c7d35401e",
        // 1 Jan 2027 (additive): 79986fef5eff, three calls of Frappe HR's promotion form and `save_details` of its profile page (P260); no call of the app changed.
        "79986fef5eff",
        // 1 Jan 2027 (additive): 4bddd07f33ff, `computer_sign_in` in the start answer's settings (P422); no call of the app changed.
        "4bddd07f33ff",
    )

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
     * The token endpoint's answer. Only a clear "no" from the server ends a sign-in (S13): a 400 or 401 whose OAuth
     * `error` is `invalid_grant` or `invalid_client`, or `unauthorized_client` when [unauthorizedClientEnds] (S35). No connection, a server failure, a redirect, a page, a rate limit
     * (429) or any other refusal without that code keep what the phone has (S14; b59, Opus S1: a 429 signed people out). [before] is the pair being renewed: a server that
     * sends no new renewal token means the old one stays.
     */
    fun tokens(reply: Reply, now: Long, before: Tokens? = null, unauthorizedClientEnds: Boolean = false): TokenAnswer {
        if (reply is Reply.Unsafe) return TokenAnswer.NoAnswer(failed = false, unsafe = reply)
        if (reply !is Reply.Answer) return TokenAnswer.NoAnswer(failed = false)
        // P216 (S9): the server's own codes on a 401. `client_revoked` does not end the sign-in: nothing was ended on the
        // server for a setting left out, so it is kept and tried again later, with its own sentence ([PAUSED]).
        if (reply.status == 401) {
            ENDING_CODES[reply.fields["code"]]?.let { return TokenAnswer.Ended(it) }
            if (reply.fields["code"] == RACED) return TokenAnswer.NoAnswer(failed = true, raced = true)
            if (reply.fields["code"] == CLIENT_REVOKED) return TokenAnswer.NoAnswer(failed = true, paused = true)
        }
        // S13, S35: only a clear "no" ends a sign-in; `unauthorized_client` only with the admin's switch (B70).
        if ((reply.status == 400 || reply.status == 401) && (reply.fields["error"] in CLEAR_NO || (unauthorizedClientEnds && reply.fields["error"] == UNAUTHORIZED_CLIENT))) return TokenAnswer.Refused
        if (reply.status !in 200..299) return TokenAnswer.NoAnswer(failed = true)
        val access = reply.fields["access_token"].orEmpty()
        if (access.isEmpty() || !reply.fields["token_type"].orEmpty().equals("bearer", ignoreCase = true)) return TokenAnswer.Refused
        val seconds = reply.fields["expires_in"]?.toDoubleOrNull()?.takeIf { it > 0 && it < 366 * 86_400.0 }?.toLong()
        return TokenAnswer.Got(Tokens(access, reply.fields["refresh_token"]?.takeIf { it.isNotEmpty() } ?: before?.refresh, if (seconds == null) 0 else now + seconds * 1000))
    }

    /** The OAuth errors (RFC 6749 5.2) that say the pair or this app is not taken any more: the only ones that end a sign-in. */
    private val CLEAR_NO = setOf("invalid_grant", "invalid_client")
    private const val UNAUTHORIZED_CLIENT = "unauthorized_client"

    /** P216 (S9), `portal/mobile.py`: the renewal codes that end the sign-in on the server, each with its sentence. */
    val ENDING_CODES = mapOf(
        "refresh_reused" to SignInFailure.REUSED,
        "sign_in_ended" to SignInFailure.ENDED,
        "sign_in_expired" to SignInFailure.TOO_OLD,
    )
    private const val RACED = "refresh_raced"
    const val CLIENT_REVOKED = "client_revoked"

    /** `client_revoked` (P216): what a call says instead of "no connection" while the server does not take this app. */
    const val PAUSED = "The company has paused this app for now. Try again later."

    /** The sentence for a 401's code: an ending code's own, else the plain [SignInFailure.ENDED]. */
    fun endedBy(code: String?): SignInFailure = ENDING_CODES[code] ?: SignInFailure.ENDED

    /** True when the clock says the token is about to run out and there is something to renew it with (S11). */
    fun renewDue(tokens: Tokens, now: Long): Boolean = tokens.refresh != null && tokens.expiresAt != 0L && now >= tokens.expiresAt - RENEW_BEFORE_MS

    /** The first sentence for a sign-in that the token endpoint did not complete. */
    fun failure(answer: TokenAnswer): SignInFailure? = when (answer) {
        is TokenAnswer.Got -> null
        TokenAnswer.Refused -> SignInFailure.REFUSED
        is TokenAnswer.Ended -> answer.why
        is TokenAnswer.NoAnswer -> when {
            answer.unsafe != null -> if (answer.unsafe.clock) SignInFailure.CLOCK_WRONG else SignInFailure.UNSAFE
            answer.failed -> SignInFailure.SERVER_FAILED
            else -> SignInFailure.NO_CONNECTION
        }
    }

    /**
     * True when the download page offers a release newer than this app (P142 `latest_app_version`). A release that is
     * not `number.number.number` (a build mark after "+" or "-" aside), or an app version that cannot be read: false,
     * so a mistyped release never nags anyone. Two test builds of the same release (`-test.<number>`, the build's
     * erpVersionCode) are told apart by that number; a test build is never offered to a release or the other way round.
     */
    fun newerRelease(appVersion: String, latest: String?): Boolean {
        val offered = version(latest?.substringBefore("+")?.substringBefore("-")) ?: return false
        val have = version(appVersion.substringBefore("+").substringBefore("-")) ?: return false
        for (i in 0..2) if (have[i] != offered[i]) return have[i] < offered[i]
        val testHave = testNumber(appVersion) ?: return false
        val testOffered = testNumber(latest) ?: return false
        return testHave < testOffered
    }

    /** The number of a test build's name (`1.0.0-test.<number>`, a build mark after "+" aside), or null. */
    private fun testNumber(name: String?): Long? =
        name?.substringBefore("+")?.let { Regex("""\d+\.\d+\.\d+-test\.(\d{1,10})""").matchEntire(it) }?.groupValues?.get(1)?.toLong()

    /**
     * The update line (P142, P143): only when the server offers a newer release. The download page's address is shown
     * as text for the person to open in the phone's browser; the app never opens it by itself. An address that is not
     * https is not shown.
     */
    fun updateNotice(appVersion: String, person: SignedIn, server: String): String? = updateNotice(appVersion, person.latestAppVersion, person.appDownloadUrl, server)

    /** The same from the start answer's own fields, for a person whose app is too old to go on (P384). */
    fun updateNotice(appVersion: String, latestVersion: String?, url: String?, server: String): String? {
        val latest = latestVersion?.trim()?.takeIf { it.length <= 40 } ?: return null
        if (!newerRelease(appVersion, latest)) return null
        return "A newer version of the app is ready ($latest)." +
            (downloadAddress(url, server)?.let { " Download it in the phone's browser from $it" } ?: " Ask your admin where to download it.")
    }

    /** The download page's address as it may be shown, or null. */
    fun downloadAddress(url: String?, server: String): String? {
        // Only an https address on the app's own server (second review of 04187cb), never another host.
        fun authority(address: String): String? = try {
            URI(address).takeIf { it.scheme == "https" && it.rawUserInfo == null }?.rawAuthority
        } catch (e: java.net.URISyntaxException) {
            null
        }
        val own = authority(server)
        return url?.trim()?.takeIf { own != null && it.length <= 300 && it.none { c -> c <= ' ' } && authority(it) == own }
    }

    /** S34: the same start of the phone (the same known boot count, the time since boot not smaller). */
    fun sameStart(last: UseMark, now: UseMark): Boolean = now.boot >= 0 && now.boot == last.boot && now.sinceBootMs >= last.sinceBootMs

    /**
     * S34: not used for more than [days] days since [last]. Within one start of the phone the time since boot tells
     * it, whatever the clock did. After a restart: the server's own time when both uses have it (a start answer), else
     * the phone's clock (offline). No stored offset and no ratchet (second review of b5014ac8). Never used yet: false.
     * The phone's clock decides only offline, and offline nothing kept is shown past `offline_lock_hours` (1 to 24)
     * after the last start answer ([LockRules.offlineDue], checked first): past them the person sees "Try again" until
     * the server decides, so the phone's clock alone judges at most those hours.
     */
    fun unusedTooLong(last: UseMark?, now: UseMark, days: Int): Boolean {
        if (last == null) return false
        val limit = days * 86_400_000L
        if (sameStart(last, now)) return now.sinceBootMs - last.sinceBootMs > limit
        val before = last.serverMs
        val after = now.serverMs
        return if (before != null && after != null) after - before > limit else now.wallMs - last.wallMs > limit
    }

    /**
     * S34: the use to keep after [now] passed the check. A start answer: its own server time. Within one start of the
     * phone: the server time moved on by the time since boot (exact). After a restart without a start answer: only the
     * phone's clock moves; the next start answer decides with the server's time.
     */
    fun afterUse(last: UseMark?, now: UseMark): UseMark = when {
        now.serverMs != null || last == null -> now
        sameStart(last, now) -> now.copy(serverMs = last.serverMs?.plus(now.sinceBootMs - last.sinceBootMs))
        else -> last.copy(wallMs = now.wallMs)
    }

    /** The plausible server times (S5): anything outside is no time at all. */
    private const val EARLIEST_MS = 1_577_836_800_000L // 2020-01-01
    private const val LATEST_MS = 7_258_118_400_000L // 2200-01-01

    /** S34: `bootstrap`'s `server_now_utc` (ISO 8601 with its offset) in milliseconds; null when unreadable or implausible. */
    fun serverTimeMs(serverNowUtc: String?): Long? = try {
        serverNowUtc?.let { java.time.OffsetDateTime.parse(it.trim()).toInstant().toEpochMilli() }?.takeIf { it in EARLIEST_MS..LATEST_MS }
    } catch (e: java.time.format.DateTimeParseException) {
        null
    } catch (e: ArithmeticException) {
        null // a time too far out for milliseconds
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
        fun text(name: String): String? = (answer[name] as? String)?.trim()?.takeIf { it.isNotEmpty() }
        val fullName = text("full_name") ?: user
        val person = SignedIn(
            user, fullName, answer["manager"] == true,
            roles = texts(answer["roles"]), sites = texts(answer["sites"], "label"),
            employeeName = text("employee_name") ?: fullName,
            roleWord = text("role_word"), roleWords = texts(answer["role_words"]),
            latestAppVersion = text("latest_app_version"), appDownloadUrl = text("app_download_url"),
            mailboxes = texts(answer["mailboxes"]), officeMailbox = text("office_mailbox"),
            // A number, or the number as text (the connection hands every field on as text).
            settingsVersion = (answer["settings_version"] as? Number)?.toInt() ?: text("settings_version")?.toIntOrNull(),
            ownFace = OwnFace.offer(answer["own_face"]), signinUser = text("signin_user"),
        )
        @Suppress("UNCHECKED_CAST")
        val sent = (answer["settings"] as? Map<String, Any?>).orEmpty()
        // Settings that are not an object are not guessed at: the defaults, and it is said (never silently).
        val unreadable = if (answer["settings"] != null && answer["settings"] !is Map<*, *>) listOf("settings: not an object; the defaults are used.") else emptyList()
        // Read once to know the server's lock numbers (then inside the hard limits), and again with the stricter ones.
        val parsed = AppSettings.parse(sent)
        val lock = LockNumbers.of(parsed.settings).stricter(kept)
        val settings = ParsedSettings(AppSettings.parse(sent + lock.asSettings()).settings, unreadable + parsed.problems)
        val contract = answer["contract"] as? String
        return Start.Go(person, settings, lock, newerServer = contract !in KNOWN_CONTRACTS, contract = contract)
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
    fun startTrouble(outcome: Outcome, refused: Boolean = false): SignInFailure = when {
        // S19b (DA-1): a refusal without `no_access` (a 403, a 429, another 4xx) is no account refusal: nothing goes, try later.
        refused || outcome == Outcome.REFUSED -> SignInFailure.TRY_LATER
        else -> startTroubleOf(outcome)
    }

    private fun startTroubleOf(outcome: Outcome): SignInFailure = when (outcome) {
        Outcome.NOT_ALLOWED -> SignInFailure.NOT_ALLOWED
        Outcome.NO_CONNECTION -> SignInFailure.NO_CONNECTION
        else -> SignInFailure.WHO_UNKNOWN
    }
}
