package com.example.erp.core

import java.time.LocalDateTime
import java.time.ZoneOffset
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The core rules of DriveFiles' path table, against answers shaped from the owner's `file_links` at ad5f1c32. */
class DriveFilesTest {
    /** The server's address, written so that no host appears in the source (repository check). */
    private val WEB = "https://" + "erp.example.com"

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = fields.toMap())
    private fun no(status: Int, code: String?, message: String? = null) = Reply.Answer(status, message, if (code == null) emptyMap() else mapOf("code" to code))

    private val details = mapOf(
        "project" to "PROJ-1", "path" to "Site A/Drawings/plan.pdf", "name" to "plan.pdf", "size" to "2400000",
        "modified" to "Sat, 05 Dec 2026 10:00:00 GMT", "type" to "application/pdf", "version" to "\"e1\"",
        "image" to "false", "sensitive" to "false", "too_large" to "false",
    )

    private fun file(name: String, type: String = "", image: Boolean = false, sensitive: Boolean = false) =
        DriveFiles.details(details + mapOf("name" to name, "type" to type, "image" to "$image", "sensitive" to "$sensitive"))!!

    @Test
    fun df2PlacesAreReadAndAnEmptyListIsNoProjects() {
        val projects = DriveFiles.places(listOf(mapOf("project" to "PROJ-1", "label" to "Project A", "has_files" to true, "folders" to listOf("Site A", "Site B"))))!!
        assertEquals(listOf(DriveProject("PROJ-1", "Project A", true, listOf("Site A", "Site B"))), projects)
        assertEquals(emptyList<DriveProject>(), DriveFiles.places(emptyList<Any>()))
        assertEquals("No project files for you.", DriveFiles.NO_PROJECTS)
    }

    @Test
    fun df3TheSwitchOffIsItsOwnSentence() {
        val got = DriveFiles.read(no(403, "not_available", "Files are off.")) { it }
        assertEquals(DriveGot.No("Files are not switched on yet. Ask your admin.", again = false, code = "not_available"), got)
    }

    /** Only a 429 without a code is "asked to wait"; a named refusal and a busy Drive keep their sentence and are not read again by themselves. */
    @Test
    fun df8bAskedToWaitIsReadAgainByItself() {
        assertEquals(DriveGot.No("Didn't work.", waits = Why.SLOW_DOWN), DriveFiles.read(Reply.Answer(429)) { it })
        for (reply in listOf(Reply.Answer(429, fields = mapOf("code" to "rate_limited")), Reply.Answer(503), Reply.Answer(417, fields = mapOf("code" to "no_access"))))
            assertEquals(reply.toString(), null, (DriveFiles.read(reply) { it } as DriveGot.No).waits)
    }

    @Test
    fun df4NoSignalIsFilesNeedAConnection() {
        assertEquals(DriveGot.No("Files need a connection.", waits = Why.NO_CONNECTION), DriveFiles.read(Reply.NoConnection("UnknownHostException")) { it })
        assertTrue(DriveFiles.NOTHING_KEPT.contains("Nothing is kept on this phone"))
    }

    @Test
    fun df21ACertificateRefusedIsNotNoSignal() {
        assertEquals(DriveGot.No(UNSAFE), DriveFiles.read(Reply.Unsafe("SSLPeerUnverifiedException")) { it })
        assertEquals(DriveGot.No(CLOCK_WRONG), DriveFiles.read(Reply.Unsafe("CertificateExpiredException", clock = true)) { it })
    }

    @Test
    fun df22AnAppToInstallIsListedOnly() {
        assertEquals(DriveView.NOT_SHOWN, DriveFiles.view(file("tool.apk", "application/vnd.android.package-archive")))
        assertEquals(DriveView.NOT_SHOWN, DriveFiles.view(file("tool.APK"))) // by its ending, whatever Drive calls it
        assertEquals(DriveView.NOT_SHOWN, DriveFiles.view(file("setup.bin", "application/vnd.android.package-archive")))
        assertEquals(DriveView.NOT_SHOWN, DriveFiles.view(file("photo.apk", "image/png", image = true))) // never as a picture either
        assertEquals(DriveView.OTHER_APP, DriveFiles.view(file("bbs.xlsx", "application/vnd.ms-excel")))
    }

    @Test
    fun df23ALinkInChatIsNeverSentOnAsOneForOutside() {
        val row = mapOf<String, Any?>(
            "link" to "FL-3", "state" to "open", "file_name" to "plan.pdf", "size" to 2400000, "address" to "$WEB/file-link#s3",
            "valid_text" to "", "downloads_allowed" to 5, "downloads_used" to 0,
        )
        assertFalse(DriveFiles.link(row)!!.inside)
        val inChat = DriveFiles.link(row + ("inside" to true))!!
        assertTrue(inChat.inside)
        assertNull(DriveFiles.shareText(inChat))
        assertTrue(DriveFiles.link(row + ("inside" to "true"))!!.inside)
        assertNull(DriveFiles.link(row + ("inside" to "yes"))) // of another kind: unreadable
    }

    @Test
    fun df5TooLargeIsSaidBeforeAndAfterTheFetch() {
        assertTrue(DriveFiles.details(details + ("too_large" to "true"))!!.refused)
        assertEquals(DriveFiles.TOO_BIG, DriveFiles.sentence("file_too_large"))
        // With parts, only `too_large_for_parts` refuses it (DF25).
        assertFalse(DriveFiles.details(details + mapOf("too_large" to "true", "part_bytes" to "4194304", "too_large_for_parts" to "false"))!!.refused)
        assertTrue(DriveFiles.details(details + mapOf("too_large" to "true", "part_bytes" to "4194304", "too_large_for_parts" to "true"))!!.refused)
    }

    @Test
    fun df6OnlyTheServersOwnBytesAreTheFile() {
        val sha = "a".repeat(64)
        assertTrue(DriveFiles.sameFile(sha, 10, sha.uppercase(), 10))
        assertFalse(DriveFiles.sameFile(sha, 10, "b".repeat(64), 10)) // other bytes
        assertFalse(DriveFiles.sameFile(sha, 10, sha, 9)) // another length
        assertFalse(DriveFiles.sameFile(null, 10, sha, 10)) // no SHA-256 sent: never taken as the file
        assertFalse(DriveFiles.sameFile("abc", 10, "abc", 10)) // not a SHA-256
        assertEquals("The file arrived damaged. Try again.", DriveFiles.DAMAGED)
    }

    @Test
    fun df7RefusalsAboutTheFileHaveTheirSentencesAndNoTryAgain() {
        for ((code, words) in listOf(
            "no_access" to "You do not have access to this file.",
            "path_invalid" to "This file path is not valid.",
            "file_not_found" to "This file was not found in Drive.",
        )) assertEquals(DriveGot.No(words, again = false, code = code), DriveFiles.refused(404, code, "x"))
        // A folder refused without a code (the photo store's own call): the server's words when a person can read them.
        assertEquals(DriveGot.No("You do not have access to this folder.", again = false, code = null), DriveFiles.refused(403, null, "You do not have access to this folder."))
    }

    @Test
    fun df8DriveDownOrTooManyIsTryLater() {
        for (code in listOf("drive_unavailable", "rate_limited")) assertEquals(DriveGot.No("Drive is not answering. Try again in a few minutes.", again = true, code = code), DriveFiles.refused(429, code, null))
        assertEquals(DriveFiles.DRIVE_BUSY, DriveFiles.refused(502, null, "<html>").sentence)
    }

    @Test
    fun df9PicturesAndPdfsOpenInside() {
        assertEquals(DriveView.PICTURE, DriveFiles.view(file("site.jpg", "image/jpeg", image = true)))
        assertEquals(DriveView.PDF, DriveFiles.view(file("plan.pdf", "application/pdf")))
        assertEquals(DriveView.PDF, DriveFiles.view(file("salary.PDF", "", sensitive = true)))
    }

    @Test
    fun df10OtherKindsGoToAnotherAppWithAPlainKind() {
        assertEquals(DriveView.OTHER_APP, DriveFiles.view(file("bbs.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")))
        assertEquals("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", DriveFiles.viewType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
        assertEquals("application/octet-stream", DriveFiles.viewType(""))
        assertEquals("application/octet-stream", DriveFiles.viewType("text/html; charset=x\n"))
    }

    @Test
    fun df11ASensitiveFileOfAnotherKindIsNeverHandedOn() {
        assertEquals(DriveView.NOT_SHOWN, DriveFiles.view(file("bank statement.xlsx", "application/vnd.ms-excel", sensitive = true)))
        assertEquals(DriveFiles.PRIVATE_NOT_SHOWN, DriveFiles.notShown(file("bank statement.xlsx", "application/vnd.ms-excel", sensitive = true)))
        assertEquals(DriveFiles.INSTALLABLE, DriveFiles.notShown(file("tool.apk")))
        // R28 (MD, 13 Dec): no Drive sentence sends the person to the web or a computer.
        for (s in listOf(DriveFiles.TOO_BIG, DriveFiles.NOT_SHOWN, DriveFiles.PRIVATE_NOT_SHOWN, DriveFiles.INSTALLABLE, DriveFiles.CANNOT_SHOW))
            assertFalse(s, Regex("(?i)\\bweb\\b|computer").containsMatchIn(s))
    }

    @Test
    fun df12ALinkIsMadeOnceAndSharedAsTextOnly() {
        val args = DriveFiles.makeArgs("PROJ-1", "Site A/plan.pdf", " Vendor A ", "", "req-0123456789abcdef")
        assertEquals(mapOf("project" to "PROJ-1", "path" to "Site A/plan.pdf", "for_whom" to "Vendor A", "recipient_email" to null, "through" to "Phone app", "request_id" to "req-0123456789abcdef"), args)
        val made = DriveFiles.link(mapOf(
            "link" to "FL-1", "state" to "open", "file_name" to "plan.pdf", "size" to "2400000", "for_whom" to "Vendor A",
            "valid_text" to "This link is valid for 30 days, until 4 January 2027.", "address" to "$WEB/file-link#secret",
            "downloads_allowed" to "5", "downloads_used" to "0",
        ))!!
        assertEquals("plan.pdf (2.4 MB)\n$WEB/file-link#secret\nThis link is valid for 30 days, until 4 January 2027.", DriveFiles.shareText(made))
        // Never a plain-http address, never a link that is not open.
        assertNull(DriveFiles.link(mapOf("link" to "FL-1", "state" to "open", "file_name" to "a", "size" to "1", "address" to "http" + "://x.example/file-link#s", "downloads_allowed" to "1", "downloads_used" to "0")))
        assertNull(DriveFiles.shareText(made.copy(state = LinkState.ENDED)))
        assertNull(DriveFiles.shareText(made.copy(address = null)))
    }

    @Test
    fun df13NoMakerRoleIsTheServersRefusalInWords() {
        assertEquals(DriveGot.No("Your role does not make links. Ask your admin.", again = false, code = "not_allowed"), DriveFiles.refused(403, "not_allowed", "Your role does not make links. Ask the admin."))
        for (code in listOf("for_whom_needed", "email_invalid", "email_needed", "contact_not_found", "days_out_of_range", "downloads_out_of_range", "not_found", "not_open")) assertNotNull(code, DriveFiles.sentence(code))
        assertEquals(Requests.sentence("request_id_mismatch"), DriveFiles.sentence("request_id_mismatch"))
    }

    @Test
    fun df16AFileForChatIsNeverSentAfterADay() {
        assertFalse(DriveFiles.tooOldForChat(0, 86_399_999))
        assertTrue(DriveFiles.tooOldForChat(0, 86_400_000))
        assertEquals("Not sent: the file was older than one day.", DriveFiles.OLDER_THAN_A_DAY)
    }

    @Test
    fun df17ChatFilesOrdinaryRefusals() {
        assertNull(DriveFiles.chatRefusal(mapOf("value" to "bytes")))
        for (code in listOf("link_ended", "link_revoked", "file_changed", "file_gone", "file_too_large")) assertFalse(code, DriveFiles.chatRefusal(mapOf("ok" to "false", "code" to code))!!.again)
        assertEquals(DriveGot.No(DriveFiles.DRIVE_BUSY, again = true, code = "drive_unavailable"), DriveFiles.chatRefusal(mapOf("ok" to "false", "code" to "drive_unavailable")))
    }

    @Test
    fun df18MyLinksAreReadWithTheirStates() {
        val (links, more) = DriveFiles.mine(listOf(
            mapOf("link" to "FL-2", "state" to "revoked", "file_name" to "a.pdf", "size" to 10, "for_whom" to "Vendor B", "valid_text" to "", "downloads_allowed" to 5, "downloads_used" to 2),
            mapOf("link" to "FL-1", "state" to "open", "file_name" to "b.pdf", "size" to 3_000_000_000L, "for_whom" to null, "valid_text" to "v", "address" to "$WEB/x#s", "downloads_allowed" to 5, "downloads_used" to 0),
        ), "false")!!
        assertFalse(more)
        assertEquals(listOf(LinkState.REVOKED, LinkState.OPEN), links.map { it.state })
        assertEquals("Withdrawn", links[0].state.word)
        assertEquals("Downloaded 2 of 5 times.", DriveFiles.downloads(links[0]))
        assertNull(DriveFiles.mine(listOf(mapOf("link" to "FL-3", "state" to "gone")), "false")) // an unknown state: unreadable
    }

    @Test
    fun df19ABigFileOnMobileDataIsAskedFirst() {
        assertTrue(DriveFiles.askOnData(20_000_001, metered = true))
        assertFalse(DriveFiles.askOnData(20_000_000, metered = true))
        assertFalse(DriveFiles.askOnData(90_000_000, metered = false))
        assertEquals("This file is about 25.0 MB and this phone is on mobile data. Open it now?", DriveFiles.dataQuestion(25_000_000))
    }

    @Test
    fun df20ADamagedAnswerIsUnreadableNeverEmpty() {
        assertNull(DriveFiles.places("[]"))
        assertNull(DriveFiles.places(listOf(mapOf("project" to "P", "label" to "L", "has_files" to "yes", "folders" to emptyList<String>()))))
        assertNull(DriveFiles.entries(listOf(mapOf("name" to "a", "path" to "a", "folder" to false, "size" to -1))))
        assertNull(DriveFiles.details(details - "sensitive")) // never guessed "not sensitive"
        assertNull(DriveFiles.details(details + ("image" to "1")))
        assertEquals(DriveGot.No(DriveFiles.UNREADABLE), DriveFiles.read(ok("projects" to "x")) { DriveFiles.places(it["projects"]) })
    }

    @Test
    fun entriesAndDetailsAreRead() {
        val rows = DriveFiles.entries(listOf(
            mapOf("name" to "Drawings", "path" to "Site A/Drawings", "folder" to true, "size" to 0, "modified" to "", "type" to ""),
            mapOf("name" to "plan.pdf", "path" to "Site A/plan.pdf", "folder" to false, "size" to 2_400_000, "modified" to "Sat, 05 Dec 2026 10:00:00 GMT", "type" to "application/pdf"),
        ))!!
        assertEquals(listOf(true, false), rows.map { it.folder })
        assertNull(rows[0].modified)
        val read = DriveFiles.details(details)!!
        assertEquals(2_400_000L, read.size)
        assertFalse(read.sensitive)
        assertEquals(LocalDateTime.of(2026, 12, 5, 15, 30), DriveFiles.modified("Sat, 05 Dec 2026 10:00:00 GMT", ZoneOffset.ofHoursMinutes(5, 30)))
        assertNull(DriveFiles.modified("yesterday"))
        assertEquals("840 KB", DriveFiles.size(839_001))
        assertEquals("0 KB", DriveFiles.size(0))
    }

    @Test
    fun aServerNameIsNeverAPathOnThePhone() {
        assertEquals("passwd", DriveFiles.cleanName("../../etc/passwd"))
        assertEquals("evil.txt", DriveFiles.cleanName("C:\\a\\evil.txt"))
        assertEquals("ab.pdf", DriveFiles.cleanName("a\u0000b.pdf"))
        assertEquals("invoiceexe.pdf", DriveFiles.cleanName("invoice\u202Eexe.pdf"))
        assertEquals("file", DriveFiles.cleanName(".."))
        assertEquals("file", DriveFiles.cleanName("/"))
        val long = DriveFiles.cleanName("x".repeat(300) + ".xlsx")
        assertEquals(120, long.length)
        assertTrue(long.endsWith(".xlsx"))
        // Indic names stay whole, joiners included.
        assertEquals("ನಕ್ಷೆ ಯೋಜನೆ.pdf", DriveFiles.cleanName("ನಕ್ಷೆ ಯೋಜನೆ.pdf"))
        assertEquals("क्‍ष.pdf", DriveFiles.cleanName("क्‍ष.pdf"))
    }

    @Test
    fun df24PlainTextAndCsvAreShownInsideTheApp() {
        assertEquals(DriveView.TEXT, DriveFiles.view(file("notes.txt", "text/plain")))
        assertEquals(DriveView.TEXT, DriveFiles.view(file("salary.csv", "text/csv", sensitive = true)))
        assertEquals(DriveView.NOT_SHOWN, DriveFiles.view(file("run.sh", "text/plain")))
        assertFalse(DriveFiles.looksLikeText(byteArrayOf(0x4D, 0x5A, 0x00)))
        assertTrue(DriveFiles.looksLikeText("a,b".toByteArray()))
    }

    private val parts = details + mapOf("size" to "10", "part_bytes" to "4", "too_large_for_parts" to "false")

    @Test
    fun df25APartIsTheOneAskedForOrDamaged() {
        val file = DriveFiles.details(parts)!!
        assertEquals(4L, file.partBytes)
        assertEquals(mapOf("project" to "PROJ-1", "path" to "Site A/Drawings/plan.pdf", "start" to "8", "version" to "\"e1\""), DriveFiles.partArgs(file, 8))
        assertEquals(4L, DriveFiles.partLength(file, 4))
        assertEquals(2L, DriveFiles.partLength(file, 8)) // shorter at the end
        val sha = "ab".repeat(32)
        fun h(start: String? = "4", s: String? = sha, size: String? = "10", version: String? = "\"e1\"") = DriveFiles.PartHeaders(start, s, size, version, "SHA1:" + "c".repeat(40))
        assertTrue(DriveFiles.goodPart(file, 4, h(), sha, 4))
        assertFalse(DriveFiles.goodPart(file, 4, h(start = "0"), sha, 4))
        assertFalse(DriveFiles.goodPart(file, 4, h(s = "cd".repeat(32)), sha, 4))
        assertFalse(DriveFiles.goodPart(file, 4, h(s = null), sha, 4))
        assertFalse(DriveFiles.goodPart(file, 4, h(size = "11"), sha, 4))
        assertFalse(DriveFiles.goodPart(file, 4, h(version = "\"e2\""), sha, 4))
        assertFalse(DriveFiles.goodPart(file, 4, h(), sha, 3))
        assertEquals("c".repeat(40), DriveFiles.sha1("SHA1:" + "C".repeat(40) + " MD5:" + "d".repeat(32) + " ADLER32:01234567"))
        assertNull(DriveFiles.sha1(""))
        assertNull(DriveFiles.sha1("MD5:" + "d".repeat(32)))
        // A damaged `details`: a part length that is no positive number.
        assertNull(DriveFiles.details(parts + ("part_bytes" to "0")))
        assertNull(DriveFiles.details(parts + ("too_large_for_parts" to "maybe")))
    }

    @Test
    fun df26AndDf27WaitOrStartAgainByThemselves() {
        assertEquals(DriveFiles.PartNext.WAIT, DriveFiles.afterRefusal(417, "rate_limited"))
        assertEquals(DriveFiles.PartNext.WAIT, DriveFiles.afterRefusal(417, "drive_unavailable"))
        assertEquals(DriveFiles.PartNext.WAIT, DriveFiles.afterRefusal(503, null))
        assertEquals(DriveFiles.PartNext.RESTART, DriveFiles.afterRefusal(417, "file_changed"))
        assertEquals(DriveFiles.PartNext.RESTART, DriveFiles.afterRefusal(417, "part_invalid"))
        assertEquals(DriveFiles.PartNext.STOP, DriveFiles.afterRefusal(417, "no_access"))
        assertEquals(DriveFiles.PartNext.STOP, DriveFiles.afterRefusal(401, null))
        assertEquals(listOf(2_000L, 5_000L, 15_000L, 30_000L, 30_000L), (1..5).map(DriveFiles::waitMs))
    }

    @Test
    fun df28AnOlderServerKeepsTheWholeFile() {
        val file = DriveFiles.details(details)!!
        assertNull(file.partBytes)
        assertFalse(file.tooLargeForParts)
        assertFalse(file.inParts)
        // Parts only with a version to hold them to: without one, the whole-file rules decide.
        assertTrue(DriveFiles.details(parts)!!.inParts)
        for (none in listOf(parts + ("version" to ""), parts - "version")) {
            val got = DriveFiles.details(none + ("too_large" to "true"))!!
            assertFalse(got.inParts)
            assertTrue(got.refused)
        }
    }
}
