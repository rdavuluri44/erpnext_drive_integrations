package com.example.erp.core

/*
 * P384 (the MD, 24 Dec 2026; the owner's yes the same day): the app updates itself from the company's own download page
 * (P143). When a release is offered, what each answer to the file request means, the checks before Android is asked, and
 * the sentences ([UpdateWords], the owner's agreed table word for word). An update erases nothing; the app only ever
 * deletes its own update folder.
 *
 * Path table: every way in and out, each with a test (`core` SelfUpdateTest for the rules, `app` AppUpdateTest for the
 * same paths against a pretend server and a pretend phone).
 *
 * | #   | Way in or out                                              | What happens                                                |
 * |-----|------------------------------------------------------------|-------------------------------------------------------------|
 * | U1  | `latest_app_version` newer than the app (SignIn S32), with | offered; [UpdateOffer.required] when the app is below       |
 * |     | a SHA-256                                                  | `minimum_app_version` (S20)                                 |
 * | U2  | the same version, an older one, none, or not a version     | nothing offered                                             |
 * | U3  | `latest_app_sha256` missing or not 64 hex digits           | nothing offered: the app never installs a file it cannot    |
 * |     |                                                            | check (the line with the page's address stays, as today)    |
 * | U4  | a server that is not https                                 | nothing offered                                             |
 * | U5  | where the file comes from                                  | the app's own server, [PATH], always; never an address from |
 * |     |                                                            | an answer; no sign-in token, tracking number or app version |
 * | U6  | the phone does not let this app install (first time)       | ALLOW, before anything is downloaded; asked again before    |
 * |     |                                                            | the file is handed over; the file stays                     |
 * | U7  | mobile data, not agreed to                                 | ASK_DATA with the bytes left; nothing more is downloaded    |
 * | U8  | not enough free space ([spaceNeeded])                      | NO_ROOM with the bytes needed; nothing more is downloaded   |
 * | U9  | larger than [MAX_BYTES]                                    | TOO_BIG; the part deleted                                   |
 * | U10 | no signal, or the file cut short                           | tried again by itself ([RETRY_MS]) from where it stopped;   |
 * |     |                                                            | (WAITING meanwhile); then LOST, the part kept, and it goes  |
 * |     |                                                            | on by itself while the app is open ([BY_ITSELF])            |
 * | U11 | the app is closed or killed at any moment                  | the part stays; the next run goes on from it, and a whole   |
 * |     |                                                            | file is not downloaded again; old sessions are abandoned    |
 * | U12 | a redirect; 404; 429; any other refusal                    | REDIRECTED; GONE (part deleted); TOO_MANY; SERVER           |
 * | U13 | another range than asked, or more bytes than said          | DAMAGED; the part deleted                                   |
 * | U14 | the certificate of the server refused (the app's TLS rules)| UNSAFE, or CLOCK when only its dates are wrong; part kept   |
 * |     |                                                            | (UNSAFE in the update's own words, not the app's [UNSAFE])  |
 * | U15 | the file's SHA-256 is not the one the owner entered        | NOT_THE_RELEASE; deleted                                    |
 * | U16 | Android cannot read the file as an app                     | UNREADABLE; deleted                                         |
 * | U17 | another package name                                       | OTHER_APP; deleted                                          |
 * | U18 | other signing certificates: one differs, one more, one     | OTHER_KEY; deleted                                          |
 * |     | fewer, none read                                           |                                                             |
 * | U19 | a versionCode not higher than the installed one            | NOT_NEWER; deleted                                          |
 * | U20 | work on this phone not sent yet                            | sending starts and is waited for ([SEND_WAIT_MS]); what     |
 * |     |                                                            | still waits is said (UNSENT) and the person decides; a      |
 * |     |                                                            | locked app sends nothing: said at once. Never said of none  |
 * | U21 | the bytes given to Android are not the checked ones        | the session is abandoned; NOT_THE_RELEASE; deleted          |
 * | U22 | Android asks the person                                    | ASKED, with Android's own window                            |
 * | U23 | the person says no, or Play Protect stops it (Android uses | CANCELLED or BLOCKED; the checked file kept                 |
 * |     | one status for both on some versions)                      |                                                             |
 * | U24 | Android has no room, takes too long, or fails              | NO_ROOM, FAILED; the checked file kept                      |
 * | U25 | Android says the file does not fit this phone or app       | NOT_FOR_PHONE; deleted                                      |
 * | U26 | a late answer of an earlier session                        | ignored                                                     |
 * | U27 | installed (the app is replaced and restarted by Android)   | the update folder deleted, everything else untouched        |
 * | U28 | the person stops the download                              | OFFER; the part kept                                        |
 * | U29 | "Later", or OK under a refused file                        | off the first page until the next day, never off This phone |
 * |     |                                                            | (app UpdateCardTest, as U30 to U33)                         |
 * | U30 | what the person began, the app in front again              | goes on by itself; not on mobile data without a yes, not    |
 * |     |                                                            | without signal, not sooner than [restMs]; never what waits  |
 * |     |                                                            | for the person's own tap                                    |
 * | U31 | too old to go on, no release the app can check             | today's line, or that the new one is not ready; no button   |
 * | U32 | Android's own window or settings page                      | opened by a tap only; one that does not open is FAILED      |
 * | U33 | the first opening after an update of this app's own        | said once, until OK                                         |
 * | U34 | Android has the file and does not answer ([ANSWER_MS])     | OFFER again, for the person's tap; a late answer still counts |
 * | U35 | another file waits for the app's one place for big files   | given up at the next megabyte, then on from there; while the |
 * |     | (core Lanes L12), or has it                                | update waits itself, the download's own row, with "Stop"    |
 * | U36 | sign-out, another person, every other wipe                 | the download stops; the folder and what is kept of it go    |
 * | U37 | a start answer that offers nothing, no run on its way      | a left-over folder is deleted                               |
 * | U38 | a test build named to a release, or the other way round    | nothing offered                                             |
 * | U39 | the private network holds the app's calls until the phone  | the file is loaded all the same, over the public address:   |
 * |     | has joined (PrivateNetwork PN20)                           | exactly GET [PATH] is exempt (PN25), no token with it, every |
 * |     |                                                            | check of the file as always; every other call stays held    |
 * | U40 | "Try again" after NOT_THE_RELEASE (the release may have    | the start answer is asked for first, then the release it    |
 * |     | been replaced since the last start answer)                 | names is loaded; no answer: nothing is loaded. A locked app |
 * |     |                                                            | cannot ask: loaded as before (UpdateCardTest)               |
 * | U41 | a release this phone refused for good ([forGood]), named   | not loaded again: its sentence stays on This phone and on   |
 * |     | again by its SHA-256                                       | "Update the app", without a button, off the first page.     |
 * |     |                                                            | Another SHA-256, another Android version or a wipe: anew.   |
 * |     |                                                            | A required one after UNREADABLE or NOT_FOR_PHONE: offered   |
 * |     |                                                            | again after OK, loaded only after a tap. A file that passes |
 * |     |                                                            | every check after all: the refusal is forgotten             |
 */

/** A release the app may install: its [version], and the [sha256] the owner entered. [required]: the app is too old to go on. */
data class UpdateOffer(val version: String, val sha256: String, val required: Boolean = false)

/** What a start answer says about updates: the release the app may install, today's line with the page's address, the address alone. */
data class UpdateNews(val offer: UpdateOffer?, val line: String?, val address: String?)

/** What Android reads from an app: its package name, versionCode and the SHA-256 (hex) of each signing certificate. */
data class ApkFacts(val packageName: String, val versionCode: Long, val signers: Set<String>)

/** Where the update stands. [keeps]: the downloaded file stays for the next try. */
enum class UpdateStep(val keeps: Boolean = true) {
    OFFER, ALLOW, ASK_DATA, DOWNLOADING, WAITING, CHECKING, SENDING, UNSENT, HANDED, ASKED,
    LOST, SERVER, TOO_MANY, REDIRECTED, UNSAFE, CLOCK, NO_ROOM, CANCELLED, BLOCKED, FAILED,
    GONE(false), TOO_BIG(false), DAMAGED(false), NOT_THE_RELEASE(false), UNREADABLE(false), OTHER_APP(false), OTHER_KEY(false), NOT_NEWER(false), NOT_FOR_PHONE(false),
}

object SelfUpdate {
    /** The file on the app's own server (API.md, "The download page"): public, GET, with range requests. */
    const val PATH = "/app-download/app.apk"

    /** ponytail: test builds are about 291 MB, the release about 162 MB; raise it if a build ever grows past it. */
    const val MAX_BYTES = 500_000_000L

    /** U34: how long Android may take to answer after it got the file. */
    const val ANSWER_MS = 180_000L

    /** U10: only a request that brought this many bytes starts the waits again, so a bad link cannot use up the page's limit. */
    const val PROGRESS = 1_000_000L

    /** U10: the waits before each next try. */
    val RETRY_MS = longArrayOf(2_000, 4_000, 8_000, 15_000, 30_000)

    /** U20: how long sending may take before the person is asked, and how often it is looked at. */
    const val SEND_WAIT_MS = 60_000L
    const val SEND_LOOK_MS = 1_000L

    /** The steps after which the app goes on by itself while the person has not stopped it. */
    val BY_ITSELF = setOf(
        UpdateStep.OFFER, UpdateStep.ALLOW, UpdateStep.ASK_DATA, UpdateStep.LOST, UpdateStep.SERVER, UpdateStep.TOO_MANY,
        UpdateStep.REDIRECTED, UpdateStep.TOO_BIG,
    )

    /**
     * U41: the refusals that are remembered. OTHER_APP, OTHER_KEY and NOT_NEWER follow from the file itself; behind UNREADABLE
     * and NOT_FOR_PHONE there may also be a passing problem of the phone ([forGood]). OTHER_KEY is also said when Android read
     * the file but no certificates of it ([problem]); it counts as following from the file all the same. Not NOT_THE_RELEASE
     * or DAMAGED: there the file that came was not the one the owner entered.
     */
    val FOR_GOOD = setOf(UpdateStep.UNREADABLE, UpdateStep.OTHER_APP, UpdateStep.OTHER_KEY, UpdateStep.NOT_NEWER, UpdateStep.NOT_FOR_PHONE)

    /** U41: what keeps a release from being offered again. The page of a [required] one has no other way on: there only what follows from the file. */
    fun forGood(required: Boolean): Set<UpdateStep> = if (required) FOR_GOOD - setOf(UpdateStep.UNREADABLE, UpdateStep.NOT_FOR_PHONE) else FOR_GOOD

    /** How long the app rests before it asks again by itself: the page allows one address 300 requests an hour. */
    fun restMs(step: UpdateStep): Long = when (step) {
        UpdateStep.LOST, UpdateStep.SERVER, UpdateStep.TOO_MANY, UpdateStep.REDIRECTED, UpdateStep.TOO_BIG -> 600_000L
        else -> 0L
    }

    fun news(answer: Map<String, Any?>, appVersion: String, server: String): UpdateNews {
        fun text(name: String) = answer[name] as? String
        val latest = text("latest_app_version")
        val url = text("app_download_url")
        return UpdateNews(
            offer(appVersion, latest, text("latest_app_sha256"), text("minimum_app_version"), server),
            SignIn.updateNotice(appVersion, latest, url, server), SignIn.downloadAddress(url, server),
        )
    }

    private val SHA256 = Regex("[0-9a-f]{64}")
    private val RANGE = Regex("bytes (\\d{1,15})-(\\d{1,15})/(\\d{1,15})")

    /** U1 to U4: the start answer's fields as sent; null: nothing the app may install by itself. */
    fun offer(appVersion: String, latest: String?, sha256: String?, minimum: String?, server: String): UpdateOffer? {
        val version = latest?.trim()?.takeIf { it.length <= 40 } ?: return null
        val sum = sha256?.trim()?.lowercase()?.takeIf(SHA256::matches) ?: return null
        // A test build is updated by a test build only, and a release by a release.
        if (("-test" in appVersion) != ("-test" in version)) return null
        if (!server.startsWith("https://") || !SignIn.newerRelease(appVersion, version)) return null
        return UpdateOffer(version, sum, SignIn.mustUpdate(appVersion, minimum))
    }

    /** U8: what is still to come, Android's own copy while it installs, and room for the phone itself. */
    fun spaceNeeded(left: Long, total: Long): Long = left + total + FaceAddon.HEADROOM

    /**
     * The whole file's size from an answer of [status] to a request from [from] bytes on, or null when the answer does not
     * say it or is not the range asked for (U13). A 200 is the whole file from its start.
     */
    fun total(status: Int, contentRange: String?, contentLength: Long, from: Long): Long? {
        if (status == 200) return contentLength.takeIf { it > 0 }
        val (first, last, size) = RANGE.matchEntire(contentRange.orEmpty())?.destructured?.toList()?.map(String::toLong) ?: return null
        return size.takeIf { first == from && last == size - 1 }
    }

    /** U12: a refusal of the file. */
    fun refused(status: Int): UpdateStep = when (status) {
        in 300..399 -> UpdateStep.REDIRECTED
        404 -> UpdateStep.GONE
        429 -> UpdateStep.TOO_MANY
        else -> UpdateStep.SERVER
    }

    /**
     * U15 to U19: null when the file may be handed to Android. [sha256] is the file's own; a file with another one is
     * never given to Android's reader ([read]; null: Android could not read it). Every signer must be the installed
     * app's, no more and no fewer.
     */
    fun problem(sha256: String, offer: UpdateOffer, installed: ApkFacts, read: () -> ApkFacts?): UpdateStep? {
        if (sha256 != offer.sha256) return UpdateStep.NOT_THE_RELEASE
        val file = read() ?: return UpdateStep.UNREADABLE
        return when {
            file.packageName != installed.packageName -> UpdateStep.OTHER_APP
            file.signers.isEmpty() || file.signers != installed.signers -> UpdateStep.OTHER_KEY
            file.versionCode <= installed.versionCode -> UpdateStep.NOT_NEWER
            else -> null
        }
    }
}

/** The buttons of the update's screens. */
enum class UpdateTap(val label: String) {
    NOW("Update now"), LATER("Later"), SETTING("Open the phone's setting"), STOP("Stop"), WIFI("Wait for Wi-Fi"),
    MOBILE("Use mobile data"), GO_ON("Go on now"), AGAIN("Try again"), OK("OK"), WAIT("Wait"), ANDROID("Go on"),
}

/** One situation's sentences and buttons, the main button first. */
data class UpdateSaid(val lines: List<String>, val taps: List<UpdateTap> = emptyList()) {
    constructor(line: String, vararg taps: UpdateTap) : this(listOf(line), taps.toList())
}

/** The owner's agreed table (#225, 24 December 2026; changed on #572, 25 December 2026), word for word: a sentence changes only with a new yes. */
object UpdateWords {
    const val NOT_READY = "This version of the app is too old, and the new one is not ready yet. Please ask your admin."
    const val UPDATED = "The app is updated. Your sign-in and your work are still here."
    const val CANNOT_SWITCH = "If you cannot switch it on, ask your admin."
    const val BROWSER = "Or download it in your phone's browser:"

    private const val WORKS = " The app works as before."
    private const val NOT_OURS = "so it was deleted. Nothing was changed. Please tell your admin."

    private fun mb(bytes: Long) = bytes / 1_000_000
    private fun mbUp(bytes: Long) = (bytes + 999_999) / 1_000_000

    /**
     * [done], [total], [waiting] as the step gives them. [settingOpened]: the person was at the phone's setting already.
     * [again]: Android failed more than once; then the page's [address] is offered too.
     */
    fun said(
        step: UpdateStep, done: Long = 0, total: Long = 0, waiting: Int = 0, required: Boolean = false,
        settingOpened: Boolean = false, again: Boolean = false, address: String? = null,
    ): UpdateSaid = when (step) {
        UpdateStep.OFFER ->
            if (required) UpdateSaid("This version of the app is too old. Update it to go on. Your sign-in and your work stay on this phone.", UpdateTap.NOW)
            else UpdateSaid("A new version of the app is ready. The update keeps your sign-in and your work.", UpdateTap.NOW, UpdateTap.LATER)
        UpdateStep.ALLOW -> UpdateSaid(
            listOfNotNull(
                "Your phone must allow this app to install its own updates. You do this once. In the page that opens, switch on \"Allow from this source\". Then come back here.",
                CANNOT_SWITCH.takeIf { settingOpened },
            ),
            listOfNotNull(UpdateTap.SETTING, UpdateTap.LATER.takeUnless { required }),
        )
        UpdateStep.DOWNLOADING -> UpdateSaid("Downloading the new version: ${mb(done)} of ${mbUp(total)} MB. You can go on working. Keep the app open.", UpdateTap.STOP)
        UpdateStep.ASK_DATA -> UpdateSaid("You are on mobile data. The update still needs ${mbUp(total - done)} MB. Wait for Wi-Fi, or download it now.", UpdateTap.WIFI, UpdateTap.MOBILE)
        UpdateStep.WAITING -> WAITING
        // Nothing of the file's size is known before the first answer: no numbers to say.
        UpdateStep.LOST ->
            if (total <= 0) WAITING
            else UpdateSaid("The download is not finished: ${mb(done)} of ${mbUp(total)} MB are here. It goes on by itself when the app is open and has signal.", UpdateTap.GO_ON)
        UpdateStep.NO_ROOM -> UpdateSaid("The update needs ${mbUp(total)} MB of free space. Delete old videos, photos or apps, then tap Try again.", UpdateTap.AGAIN)
        UpdateStep.TOO_MANY -> UpdateSaid("Many phones are updating now. The app tries again later by itself.")
        UpdateStep.SERVER, UpdateStep.REDIRECTED, UpdateStep.TOO_BIG -> UpdateSaid("The new version cannot be downloaded right now. The app tries again later by itself.")
        UpdateStep.GONE -> UpdateSaid("This new version is not offered any more. Nothing was changed.", UpdateTap.OK)
        UpdateStep.UNSAFE -> UpdateSaid("The new version was not downloaded, because the connection is not safe. Try again later, or tell your admin.", UpdateTap.AGAIN)
        UpdateStep.CLOCK -> UpdateSaid(CLOCK_WRONG, UpdateTap.AGAIN)
        UpdateStep.CHECKING, UpdateStep.HANDED -> UpdateSaid("Checking the new version.")
        UpdateStep.SENDING -> UpdateSaid("First sending your saved work: $waiting left.")
        UpdateStep.UNSENT -> UpdateSaid(
            if (waiting == 1) "At least 1 thing on this phone is not sent yet. It stays on this phone after the update."
            else "At least $waiting things on this phone are not sent yet. They stay on this phone after the update.",
            UpdateTap.NOW, UpdateTap.WAIT,
        )
        UpdateStep.ASKED -> UpdateSaid("Android asks you now. Tap Update (or Install). The app closes for a moment: open it again and use your fingerprint.", UpdateTap.ANDROID)
        UpdateStep.CANCELLED -> UpdateSaid(listOf("The update was not installed." + if (required) "" else WORKS), listOfNotNull(UpdateTap.AGAIN, UpdateTap.LATER.takeUnless { required }))
        UpdateStep.BLOCKED -> UpdateSaid("This phone does not allow the update. Please tell your admin." + if (required) "" else WORKS, UpdateTap.AGAIN)
        UpdateStep.FAILED -> UpdateSaid(
            listOf("Android could not install the update. Nothing was changed.") + if (again && address != null) listOf(BROWSER, address) else emptyList(),
            listOf(UpdateTap.AGAIN),
        )
        UpdateStep.DAMAGED -> UpdateSaid("The download was damaged and was deleted. Nothing was changed.", UpdateTap.AGAIN)
        UpdateStep.NOT_THE_RELEASE -> UpdateSaid("The file is not the right new version, so it was deleted. Nothing was changed.", UpdateTap.AGAIN)
        UpdateStep.OTHER_APP, UpdateStep.OTHER_KEY, UpdateStep.UNREADABLE -> UpdateSaid("The file is not our app, $NOT_OURS", UpdateTap.OK)
        UpdateStep.NOT_NEWER -> UpdateSaid("The file is not newer than your app, $NOT_OURS", UpdateTap.OK)
        UpdateStep.NOT_FOR_PHONE -> UpdateSaid("The new version does not work on this phone. Please tell your admin.", UpdateTap.OK)
    }

    private val WAITING = UpdateSaid("Waiting for signal. The download goes on by itself.", UpdateTap.STOP)
}
