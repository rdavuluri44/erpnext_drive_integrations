package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The rules of the path table in SelfUpdate.kt (U rows); the rest of the rows are in the app's AppUpdateTest. */
class SelfUpdateTest {
    private val server = "https" + "://erp.example.com"
    private val sum = "a".repeat(64)
    private val key = "c".repeat(64)
    private val ours = ApkFacts("com.example.erp.next", 10001, setOf(key))
    private val newer = ours.copy(versionCode = 10002)
    private val release = UpdateOffer("1.0.2", sum)

    private fun offer(app: String = "1.0.1", latest: String? = "1.0.2", sha: String? = sum, minimum: String? = "0.0.0", at: String = server) =
        SelfUpdate.offer(app, latest, sha, minimum, at)

    private fun problem(file: ApkFacts?, installed: ApkFacts, sha256: String, offer: UpdateOffer) = SelfUpdate.problem(sha256, offer, installed) { file }

    @Test
    fun u1_aNewerReleaseIsOfferedAndRequiredBelowTheMinimum() {
        assertEquals(release, offer())
        assertEquals("spaces and capitals are the same sum", release, offer(latest = " 1.0.2 ", sha = " ${sum.uppercase()} "))
        assertEquals(release.copy(required = true), offer(minimum = "1.0.2"))
        assertEquals("a mistyped minimum locks nobody out", release, offer(minimum = "soon"))
        // Test builds of one release are told apart by their number.
        assertEquals("1.0.0-test.100513263", offer(app = "1.0.0-test.100512930", latest = "1.0.0-test.100513263")?.version)
    }

    @Test
    fun u2_nothingNewerIsNotOffered() {
        for (latest in listOf("1.0.1", "1.0.0", null, "", "latest", "1.0", "1.0.2+" + "a".repeat(40))) assertNull("$latest", offer(latest = latest))
        assertNull(offer(app = "1.0.0-test.100513263", latest = "1.0.0-test.100512930"))
    }

    @Test
    fun u38_aTestBuildAndAReleaseNeverReplaceEachOther() {
        assertNull("a release is not offered a test build", offer(app = "1.0.1", latest = "1.0.2-test.100513263"))
        assertNull("a test build is not offered a release", offer(app = "1.0.1-test.100513263", latest = "1.0.2"))
        assertEquals("1.0.2-test.5", offer(app = "1.0.1-test.4", latest = "1.0.2-test.5")?.version)
    }

    @Test
    fun u3_withoutTheOwnersSha256NothingIsOffered() {
        for (sha in listOf(null, "", "a".repeat(63), "a".repeat(65), "g".repeat(64))) assertNull("$sha", offer(sha = sha))
    }

    @Test
    fun u4_aServerThatIsNotEncryptedOffersNothing() {
        assertNull(offer(at = "http" + "://erp.example.com"))
        assertNull(offer(at = ""))
    }

    @Test
    fun u8_theSpaceCountsAndroidsOwnCopy() {
        assertEquals(162_000_000L * 2 + FaceAddon.HEADROOM, SelfUpdate.spaceNeeded(162_000_000, 162_000_000))
        assertEquals("what is here already is not counted twice", 62_000_000L + 162_000_000 + FaceAddon.HEADROOM, SelfUpdate.spaceNeeded(62_000_000, 162_000_000))
    }

    @Test
    fun u12_aRefusalOfTheFile() {
        for (status in listOf(301, 302, 307)) assertEquals(UpdateStep.REDIRECTED, SelfUpdate.refused(status))
        assertEquals(UpdateStep.GONE, SelfUpdate.refused(404))
        assertEquals(UpdateStep.TOO_MANY, SelfUpdate.refused(429))
        for (status in listOf(400, 401, 403, 500, 502, 503)) assertEquals(UpdateStep.SERVER, SelfUpdate.refused(status))
    }

    @Test
    fun u13_onlyTheRangeAskedForToTheEndOfTheFileCounts() {
        assertEquals(10L, SelfUpdate.total(200, null, 10, 4))
        assertNull("no size said", SelfUpdate.total(200, null, -1, 0))
        assertEquals(10L, SelfUpdate.total(206, "bytes 4-9/10", 6, 4))
        for (range in listOf("bytes 5-9/10", "bytes 4-8/10", "bytes 4-9/11", "bytes 4-9/*", "4-9/10", null, "bytes 4-9/1" + "0".repeat(20))) {
            assertNull("$range", SelfUpdate.total(206, range, 6, 4))
        }
    }

    @Test
    fun u15_anotherSha256IsRefusedWhateverElseIsRight() {
        assertNull(problem(newer, ours, sum, release))
        assertEquals(UpdateStep.NOT_THE_RELEASE, problem(newer, ours, "b".repeat(64), release))
        assertEquals("Android's reader never gets such a file", UpdateStep.NOT_THE_RELEASE, SelfUpdate.problem("b".repeat(64), release, ours) { error("read") })
    }

    @Test
    fun u16_aFileAndroidCannotReadIsRefused() = assertEquals(UpdateStep.UNREADABLE, problem(null, ours, sum, release))

    @Test
    fun u17_anotherPackageIsRefused() =
        assertEquals(UpdateStep.OTHER_APP, problem(newer.copy(packageName = "com.example.other"), ours, sum, release))

    @Test
    fun u18_everySignerMustBeTheInstalledAppsOwn() {
        val d = "d".repeat(64)
        fun check(file: Set<String>, app: Set<String>) = problem(newer.copy(signers = file), ours.copy(signers = app), sum, release)
        assertEquals("another", UpdateStep.OTHER_KEY, check(setOf(d), setOf(key)))
        assertEquals("one more", UpdateStep.OTHER_KEY, check(setOf(key, d), setOf(key)))
        assertEquals("one fewer", UpdateStep.OTHER_KEY, check(setOf(key), setOf(key, d)))
        assertEquals("none read", UpdateStep.OTHER_KEY, check(emptySet(), emptySet()))
        assertNull(check(setOf(d, key), setOf(key, d)))
    }

    @Test
    fun u19_aVersionCodeNotHigherIsRefused() {
        assertEquals(UpdateStep.NOT_NEWER, problem(ours, ours, sum, release))
        assertEquals(UpdateStep.NOT_NEWER, problem(ours.copy(versionCode = 10000), ours, sum, release))
    }

    @Test
    fun aFileThatFailedACheckNeverStays() {
        for (step in listOf(UpdateStep.NOT_THE_RELEASE, UpdateStep.UNREADABLE, UpdateStep.OTHER_APP, UpdateStep.OTHER_KEY, UpdateStep.NOT_NEWER, UpdateStep.DAMAGED)) assertFalse("$step", step.keeps)
        for (step in listOf(UpdateStep.LOST, UpdateStep.CANCELLED, UpdateStep.BLOCKED, UpdateStep.NO_ROOM, UpdateStep.ALLOW, UpdateStep.UNSENT)) assertTrue("$step", step.keeps)
    }

    /** U41: only what the same file would meet again; a file that was not the owner's says nothing about the release. */
    @Test
    fun u41_onlyWhatTheSameFileWouldMeetAgainIsForGood() {
        assertEquals(setOf(UpdateStep.UNREADABLE, UpdateStep.OTHER_APP, UpdateStep.OTHER_KEY, UpdateStep.NOT_NEWER, UpdateStep.NOT_FOR_PHONE), SelfUpdate.FOR_GOOD)
        assertTrue("nothing to go on with", SelfUpdate.FOR_GOOD.none { it.keeps || it in SelfUpdate.BY_ITSELF })
        assertEquals("not required", SelfUpdate.FOR_GOOD, SelfUpdate.forGood(required = false))
        assertEquals("required: only what follows from the file", setOf(UpdateStep.OTHER_APP, UpdateStep.OTHER_KEY, UpdateStep.NOT_NEWER), SelfUpdate.forGood(required = true))
    }

    @Test
    fun theStartAnswersNews() {
        val page = "$server/app-download"
        val answer = mapOf("latest_app_version" to "1.0.2", "latest_app_sha256" to sum, "minimum_app_version" to "1.0.2", "app_download_url" to page)
        val line = "A newer version of the app is ready (1.0.2). Download it in the phone's browser from $page"
        assertEquals(UpdateNews(release.copy(required = true), line, page), SelfUpdate.news(answer, "1.0.1", server))
        assertEquals("without the sum: today's line only", UpdateNews(null, line, page), SelfUpdate.news(answer - "latest_app_sha256", "1.0.1", server))
        assertEquals("another host's page is never shown", null, SelfUpdate.news(answer + ("app_download_url" to "https" + "://other.example.com/app-download"), "1.0.1", server).address)
        assertEquals("nothing newer", UpdateNews(null, null, page), SelfUpdate.news(answer, "1.0.2", server))
        assertEquals(UpdateNews(null, null, null), SelfUpdate.news(emptyMap(), "1.0.1", server))
    }

    /** The owner's agreed table (#225, 24 December 2026; changed on #572, 25 December 2026), row by row, word for word. */
    @Test
    fun theSentencesAreTheAgreedOnes() {
        val mb = 1_000_000L
        val waiting = "Waiting for signal. The download goes on by itself." to listOf("Stop")
        fun row(said: UpdateSaid) = said.lines.joinToString(" ") to said.taps.map { it.label }
        fun row(step: UpdateStep, required: Boolean = false) = row(UpdateWords.said(step, 45 * mb, 162 * mb, 2, required))
        val table = mapOf(
            UpdateStep.OFFER to ("A new version of the app is ready. The update keeps your sign-in and your work." to listOf("Update now", "Later")),
            UpdateStep.ALLOW to ("Your phone must allow this app to install its own updates. You do this once. In the page that opens, switch on \"Allow from this source\". Then come back here." to listOf("Open the phone's setting", "Later")),
            UpdateStep.DOWNLOADING to ("Downloading the new version: 45 of 162 MB. You can go on working. Keep the app open." to listOf("Stop")),
            UpdateStep.WAITING to waiting,
            UpdateStep.LOST to ("The download is not finished: 45 of 162 MB are here. It goes on by itself when the app is open and has signal." to listOf("Go on now")),
            UpdateStep.TOO_MANY to ("Many phones are updating now. The app tries again later by itself." to emptyList()),
            UpdateStep.SERVER to ("The new version cannot be downloaded right now. The app tries again later by itself." to emptyList()),
            UpdateStep.GONE to ("This new version is not offered any more. Nothing was changed." to listOf("OK")),
            UpdateStep.UNSAFE to ("The new version was not downloaded, because the connection is not safe. Try again later, or tell your admin." to listOf("Try again")),
            UpdateStep.CLOCK to (CLOCK_WRONG to listOf("Try again")),
            UpdateStep.CHECKING to ("Checking the new version." to emptyList()),
            UpdateStep.SENDING to ("First sending your saved work: 2 left." to emptyList()),
            UpdateStep.UNSENT to ("At least 2 things on this phone are not sent yet. They stay on this phone after the update." to listOf("Update now", "Wait")),
            UpdateStep.ASKED to ("Android asks you now. Tap Update (or Install). The app closes for a moment: open it again and use your fingerprint." to listOf("Go on")),
            UpdateStep.CANCELLED to ("The update was not installed. The app works as before." to listOf("Try again", "Later")),
            UpdateStep.BLOCKED to ("This phone does not allow the update. Please tell your admin. The app works as before." to listOf("Try again")),
            UpdateStep.FAILED to ("Android could not install the update. Nothing was changed." to listOf("Try again")),
            UpdateStep.DAMAGED to ("The download was damaged and was deleted. Nothing was changed." to listOf("Try again")),
            UpdateStep.NOT_THE_RELEASE to ("The file is not the right new version, so it was deleted. Nothing was changed." to listOf("Try again")),
            UpdateStep.OTHER_APP to ("The file is not our app, so it was deleted. Nothing was changed. Please tell your admin." to listOf("OK")),
            UpdateStep.NOT_NEWER to ("The file is not newer than your app, so it was deleted. Nothing was changed. Please tell your admin." to listOf("OK")),
            UpdateStep.NOT_FOR_PHONE to ("The new version does not work on this phone. Please tell your admin." to listOf("OK")),
        )
        for ((step, said) in table) assertEquals("$step", said, row(step))
        // The same row for more than one step; no step without a row.
        val same = mapOf(
            UpdateStep.HANDED to UpdateStep.CHECKING, UpdateStep.OTHER_KEY to UpdateStep.OTHER_APP, UpdateStep.UNREADABLE to UpdateStep.OTHER_APP,
            UpdateStep.REDIRECTED to UpdateStep.SERVER, UpdateStep.TOO_BIG to UpdateStep.SERVER,
        )
        for ((step, as_) in same) assertEquals("$step", table[as_], row(step))
        assertEquals(UpdateStep.entries.toSet(), table.keys + same.keys + UpdateStep.ASK_DATA + UpdateStep.NO_ROOM)
        assertEquals("You are on mobile data. The update still needs 162 MB. Wait for Wi-Fi, or download it now." to listOf("Wait for Wi-Fi", "Use mobile data"), row(UpdateWords.said(UpdateStep.ASK_DATA, 0, 162 * mb)))
        assertEquals("only what is still to come", true, row(UpdateStep.ASK_DATA).first.contains("still needs 117 MB"))
        assertEquals("The update needs 424 MB of free space. Delete old videos, photos or apps, then tap Try again." to listOf("Try again"), row(UpdateWords.said(UpdateStep.NO_ROOM, total = SelfUpdate.spaceNeeded(162 * mb, 162 * mb))))
        // Required: no "Later" at first, and never "The app works as before".
        assertEquals("This version of the app is too old. Update it to go on. Your sign-in and your work stay on this phone." to listOf("Update now"), row(UpdateStep.OFFER, required = true))
        assertEquals("The update was not installed." to listOf("Try again"), row(UpdateStep.CANCELLED, required = true))
        for (step in UpdateStep.entries) assertFalse("$step: a required update is not put off", "Later" in row(step, required = true).second)
        assertEquals(listOf("Open the phone's setting"), row(UpdateStep.ALLOW, required = true).second)
        assertEquals("This phone does not allow the update. Please tell your admin.", row(UpdateStep.BLOCKED, required = true).first)
        assertEquals("This version of the app is too old, and the new one is not ready yet. Please ask your admin.", UpdateWords.NOT_READY)
        assertEquals("The app is updated. Your sign-in and your work are still here.", UpdateWords.UPDATED)
        // The phone's switch still off; a second failure; nothing known of the file yet.
        assertEquals("If you cannot switch it on, ask your admin.", UpdateWords.said(UpdateStep.ALLOW, settingOpened = true).lines.last())
        assertEquals(listOf("Android could not install the update. Nothing was changed.", "Or download it in your phone's browser:", "page"), UpdateWords.said(UpdateStep.FAILED, again = true, address = "page").lines)
        assertEquals(1, UpdateWords.said(UpdateStep.FAILED, again = true).lines.size)
        assertEquals(waiting, row(UpdateWords.said(UpdateStep.LOST)))
    }

    /** One thing has its own form, more have the number. (None is never asked about: `app` AppUpdateTest, U20.) */
    @Test
    fun u20_oneThingAndMoreThingsNotSentYet() {
        fun said(waiting: Int) = UpdateWords.said(UpdateStep.UNSENT, waiting = waiting).lines.single()
        assertEquals("At least 1 thing on this phone is not sent yet. It stays on this phone after the update.", said(1))
        for (n in listOf(2, 3, 21)) assertEquals("At least $n things on this phone are not sent yet. They stay on this phone after the update.", said(n))
    }

    /** The update has its own words for a connection that is not safe; everywhere else the agreed sentence stays. */
    @Test
    fun u14_onlyTheUpdateHasItsOwnWordsForAConnectionThatIsNotSafe() {
        val old = "This app cannot connect safely. Update the app."
        for (required in listOf(false, true)) assertFalse(old in UpdateWords.said(UpdateStep.UNSAFE, required = required).lines)
        val elsewhere = listOf(UNSAFE, Reply.Unsafe("SSLHandshakeException").sentence, Why.UNSAFE.sentence, SignInFailure.UNSAFE.sentence, MailTrouble.NOT_SAFE.sentence)
        assertEquals(List(elsewhere.size) { old }, elsewhere)
    }

    @Test
    fun u10_whatNeedsAPersonNeverGoesOnByItself() {
        assertEquals(
            setOf(UpdateStep.OFFER, UpdateStep.ALLOW, UpdateStep.ASK_DATA, UpdateStep.LOST, UpdateStep.SERVER, UpdateStep.TOO_MANY, UpdateStep.REDIRECTED, UpdateStep.TOO_BIG),
            SelfUpdate.BY_ITSELF,
        )
        assertTrue("a full or failing download page is left alone for ten minutes", SelfUpdate.restMs(UpdateStep.TOO_MANY) == 600_000L && SelfUpdate.restMs(UpdateStep.SERVER) == 600_000L && SelfUpdate.restMs(UpdateStep.LOST) == 600_000L)
    }
}
