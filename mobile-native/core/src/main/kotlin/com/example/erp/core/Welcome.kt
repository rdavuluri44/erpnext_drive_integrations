package com.example.erp.core

/**
 * Which first screen a person gets. It is decided here, from what the phone knows (its key) and what the server
 * says about this phone's access request. The person never chooses a path, so they cannot land on a wrong one.
 */

/**
 * The app's name as people see it: set privately for each build (`erpAppName`, never in this repository), else the
 * neutral [DEFAULT]. Nothing the app does depends on it.
 */
object AppName {
    const val DEFAULT = "ERP"

    fun shown(raw: String?): String = raw?.trim().orEmpty().ifEmpty { DEFAULT }
}

/** What this phone knows about its own key. */
enum class KeyState { NONE, PRESENT, LOST }

/** Why a key that existed is gone. */
enum class KeyLoss(val sentence: String) {
    MISSES("The fingerprint was not recognised too many times in a row, so the key was erased to keep your account safe."),
    NEW_FINGERPRINT("The fingerprints or the screen lock of this phone were changed, so the key was destroyed. A key only opens for the fingerprints that were on the phone when it was made."),
    REMOVED("The key was removed because it was not used for 7 days, or an admin removed it."),
    /** The person's own choice on the lock page, after its warning, when the phone's key store did not answer: nothing more to say. */
    SET_UP_AGAIN(""),
}

sealed interface Welcome {
    /** New here: no key and no request. */
    data object RequestAccess : Welcome

    /** "Request access" was tapped: the form (mail, mobile, name, photo, the confirmation). */
    data object SignUp : Welcome

    /** The re-key's form (P172): mail, mobile, why, the confirmation; [preset] the reason the phone already knows. */
    data class ReKey(val preset: RekeyReason? = null) : Welcome

    /**
     * Nobody is signed in: the person signs in with the app's own key and their fingerprint (P82, 3a; test builds
     * also in the phone's browser). [why] the last sign-in ended or failed; [started] one is under way.
     */
    data class NeedsSignIn(val why: String? = null, val started: Boolean = false) : Welcome

    /** The sign-in's return is being checked with the server. */
    data object Working : Welcome

    /** Signed in, but the app cannot go on; [retry] when asking the server again may help. */
    data class Stuck(val sentence: String, val retry: Boolean) : Welcome

    /** The server accepts only a newer app. This screen offers nothing else. */
    data class UpdateApp(val have: String, val need: String) : Welcome

    /** A request this phone sent, as the server last said; [words] what it means now. */
    data class Asked(val signup: SignupRecord, val words: String) : Welcome

    /** Approved: the invitation is in memory and the app's sign-in key is being made (P82 enrolment). */
    data object MakeAppKey : Welcome

    /** Signed in in the browser (test builds only) and this phone has no fingerprint key yet. */
    data object MakeKey : Welcome

    /** The daily screen: this phone has a key. */
    data object Unlock : Welcome

    /** The key that was here is gone and nothing new was asked for yet. */
    data class KeyGone(val why: KeyLoss) : Welcome
}

/**
 * What a phone shows while nobody is signed in, in a real build (P82 sign-up; path table W1-W6, WelcomeTest). Decided
 * here, never by the person. [signIn] is the sign-in's own screen (`SignIn.screen`); [hasKey]: this phone holds an
 * enrolled sign-in key of the app and the name it signs in with; [signup] the request this phone sent; [enrolling]:
 * an invitation is in memory and the key is being made; [form]: "Request access" was tapped; [words] what the server's
 * last answer means for the request (`Signup.words`).
 *
 * | #  | Way in                                         | Screen                                                     |
 * |----|------------------------------------------------|------------------------------------------------------------|
 * | W1 | an invitation in memory                        | make the app's key (whatever else is true)                 |
 * | W2 | an enrolled key and its name on this phone     | sign in with the fingerprint                               |
 * | W3 | "Request access" tapped                        | the form                                                   |
 * | W4 | no key, no request                             | Request access                                             |
 * | W5 | a request in any state                         | its state and words; the check code while it waits         |
 * | W6 | `enrolled`, but this phone holds no key        | closed: "ask again" ([NOT_HERE])                           |
 * | W7 | the re-key's form opened ([rekey])             | the re-key's form, its reason preset                       |
 * | W8 | a re-key waiting for its face check            | its words; the face check is offered (the screen)          |
 * | W9 | a re-key whose face matched, or refused        | the re-key's own words (`Signup.words`)                    |
 */
fun signedOut(
    signIn: Welcome.NeedsSignIn, hasKey: Boolean, signup: SignupRecord?, enrolling: Boolean, form: Boolean, words: String? = null,
    rekey: Welcome.ReKey? = null,
): Welcome = when {
    enrolling -> Welcome.MakeAppKey
    hasKey -> signIn
    form -> Welcome.SignUp
    rekey != null -> rekey
    signup == null -> Welcome.RequestAccess
    signup.state == SignupState.ENROLLED -> Welcome.Asked(signup, NOT_HERE)
    else -> Welcome.Asked(signup, words ?: Signup.words(signup))
}

/**
 * b121, test builds only ([invitations]): an administrator's invitation link waiting ([offered]) is shown in place of
 * the signed-out Welcome screens. Only in place of [Welcome.NeedsSignIn] (the door's [screen] before [signedOut]: never
 * over Unlock, a lost key or "update the app"), only when the phone can sign up ([ready]), never while a key is being
 * made ([enrolling]) and never on a phone that holds its key ([hasKey]: its invitation page has no button there).
 */
fun inviteInstead(screen: Welcome?, invitations: Boolean, ready: Boolean, offered: Boolean, enrolling: Boolean, hasKey: Boolean): Boolean =
    invitations && screen is Welcome.NeedsSignIn && ready && offered && !enrolling && !hasKey

/** W6. */
const val NOT_HERE = "The company system says your key was made, but this phone does not hold it. Ask for access again."
