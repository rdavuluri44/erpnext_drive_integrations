package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in FaceAddon.kt (A rows). Answers shaped as the connection hands them on. */
class FaceAddonTest {
    private val sum = "a".repeat(64)
    private val other = "b".repeat(64)

    private fun row(name: String, size: Any? = 10, sha: Any? = sum, kind: Any? = "face", version: Any? = "1", required: Any? = true): Map<String, Any?> =
        mapOf("name" to name, "kind" to kind, "version" to version, "size" to size, "sha256" to sha, "required" to required)

    private val engineRows = FaceAddon.ENGINE.map { row(it) }

    /** The JSON reader the app hands in: here the lists are already plain values, keyed by their text. */
    private fun answer(rows: List<Map<String, Any?>>, facePart: String? = "true"): Pair<Map<String, String?>, (String) -> Any?> =
        mapOf("face_part" to facePart, "files" to "FILES") to { t: String -> if (t == "FILES") rows else null }

    private fun manifest(rows: List<Map<String, Any?>>, facePart: String? = "true"): AddonManifest? =
        answer(rows, facePart).let { (f, j) -> FaceAddon.manifest(f, j) }

    @Test
    fun a1_aRightManifestIsReadInTheServersOrder() {
        val m = manifest(engineRows + row("LICENSE.minifasnet", kind = "notice", required = false) + row("af_heart.bin", size = 5L, kind = "voice"))!!
        assertTrue(m.facePart)
        assertEquals(FaceAddon.ENGINE + "LICENSE.minifasnet" + "af_heart.bin", m.files.map { it.name })
        assertEquals(AddonFile("af_heart.bin", "voice", "1", 5, sum, true), m.files.last())
        assertEquals("a whole number written as a double is a size", 10L, manifest(listOf(row("x.bin", size = 10.0)))!!.files.single().size)
    }

    @Test
    fun a2_aDamagedManifestIsUnreadable() {
        val bad = listOf(
            row("x.bin", size = 0), row("x.bin", size = -1), row("x.bin", size = 1.5), row("x.bin", size = "10"),
            row("x.bin", sha = "A".repeat(64)), row("x.bin", sha = "a".repeat(63)), row("x.bin", sha = null),
            row("../x.bin"), row("a/b"), row("manifest.json"), row("kept.json"), row("x.bin.part"), row(".."), row(""), row("x".repeat(121)),
            row("x.bin", kind = "model"), row("x.bin", version = null), row("x.bin", required = "true"),
        )
        for (b in bad) assertNull(b.toString(), manifest(listOf(b)))
        assertNull("the same name twice", manifest(listOf(row("x.bin"), row("x.bin"))))
        assertNull("face_part missing", manifest(engineRows, facePart = null))
        assertNull("face_part not a yes or no", manifest(engineRows, facePart = "1"))
        assertNull("files not a list", FaceAddon.manifest(mapOf("face_part" to "true", "files" to "x")) { null })
        assertNull("files missing", FaceAddon.manifest(mapOf("face_part" to "true")) { emptyList<Any>() })
        assertEquals(AddonPlan.Unreadable, FaceAddon.plan(null, emptyMap(), { 0 }, emptyMap()))
    }

    @Test
    fun a3_aRoleWithoutFaceWorkDownloadsNothing() {
        assertEquals(AddonPlan.NotForYou, FaceAddon.plan(manifest(listOf(row("af_heart.bin", kind = "voice")), facePart = "false"), mapOf("x" to sum), { 0 }, emptyMap()))
    }

    @Test
    fun a4_aListWithoutAnEngineFileIsUnusable() {
        val plan = FaceAddon.plan(manifest(engineRows.drop(1)), emptyMap(), { 0 }, emptyMap())
        assertTrue(plan is AddonPlan.Unusable && plan.sentence.contains(FaceAddon.ENGINE.first()) && plan.sentence.endsWith("Ask your admin."))
    }

    @Test
    fun a5_aSumOtherThanTheAppsPinStopsAnEngineFileAndLeavesOutAVoiceFile() {
        val plan = FaceAddon.plan(manifest(engineRows), emptyMap(), { 0 }, mapOf("strangers.bin" to other))
        assertTrue(plan is AddonPlan.Unusable && plan.sentence.endsWith("Update the app."))
        assertTrue("the same sum as the pin is fine", FaceAddon.plan(manifest(engineRows), emptyMap(), { 0 }, mapOf("strangers.bin" to sum)) is AddonPlan.Fetch)
        val voice = FaceAddon.plan(manifest(engineRows + row("af_heart.bin", kind = "voice") + row("face_landmarker.task")), emptyMap(), { 0 }, mapOf("af_heart.bin" to other), skip = setOf("face_landmarker.task")) as AddonPlan.Fetch
        assertEquals(FaceAddon.ENGINE, voice.fetch.map { it.name })
        assertEquals(50L, voice.total)
    }

    @Test
    fun a6_aFileKeptWithTheSameSumIsNotFetchedAgain() {
        val kept = FaceAddon.ENGINE.associateWith { sum }
        assertEquals(AddonPlan.Ready(emptySet()), FaceAddon.plan(manifest(engineRows), kept, { 0 }, emptyMap()))
        val plan = FaceAddon.plan(manifest(engineRows + row("af_heart.bin", kind = "voice")), kept, { 0 }, emptyMap()) as AddonPlan.Fetch
        assertEquals(listOf("af_heart.bin"), plan.fetch.map { it.name })
    }

    @Test
    fun a7_aKeptFileWithAnotherSumOrNoLongerListedIsStale() {
        val kept = mapOf(FaceAddon.ENGINE[0] to other, "old.bin" to sum, FaceAddon.ENGINE[1] to sum)
        val plan = FaceAddon.plan(manifest(engineRows), kept, { 0 }, emptyMap()) as AddonPlan.Fetch
        assertEquals(setOf(FaceAddon.ENGINE[0], "old.bin"), plan.stale)
        assertFalse(plan.fetch.any { it.name == FaceAddon.ENGINE[1] })
        // Also when nothing is left to fetch: a file the server no longer lists goes.
        assertEquals(AddonPlan.Ready(setOf("old.bin")), FaceAddon.plan(manifest(engineRows), FaceAddon.ENGINE.associateWith { sum } + ("old.bin" to sum), { 0 }, emptyMap()))
    }

    @Test
    fun a8_spaceIsCheckedWithRoomToSpare() {
        val plan = FaceAddon.plan(manifest(engineRows.map { it + ("size" to 100_000_000) }), emptyMap(), { if (it == FaceAddon.ENGINE[0]) 40_000_000 else 0 }, emptyMap()) as AddonPlan.Fetch
        assertEquals("part files count as done", 460_000_000L, plan.left)
        assertEquals(500_000_000L, plan.total)
        assertTrue(FaceAddon.enoughSpace(560_000_000, plan.left))
        assertFalse(FaceAddon.enoughSpace(559_999_999, plan.left))
        assertEquals(
            "The face files need 560 MB of free space. This phone has 120 MB free. Free some space (old videos, photos or apps), then tap Try again.",
            FaceAddon.noSpace(plan.left, 120_500_000),
        )
    }

    @Test
    fun a9_mobileDataSaysTheSize() {
        assertEquals(
            "This phone is on mobile data. The face files use about 321 MB of data. They download by themselves on Wi-Fi, or tap Download on mobile data.",
            FaceAddon.mobileData(320_000_001),
        )
    }

    @Test
    fun a10_a11_a12_aPartFileContinuesIsCheckedOrStartsAgain() {
        assertEquals(PartFile.FROM_START, FaceAddon.part(0, 10))
        assertEquals(PartFile.CONTINUE, FaceAddon.part(4, 10))
        assertEquals("bytes=4-", FaceAddon.range(4))
        assertNull(FaceAddon.range(0))
        assertEquals(PartFile.CHECK_ONLY, FaceAddon.part(10, 10))
        assertEquals(PartFile.DELETE_FIRST, FaceAddon.part(11, 10))
    }

    @Test
    fun a13_to_a16_onlyTheExactRangeIsAdded() {
        assertEquals(FilePiece.ADD, FaceAddon.piece(206, "bytes 4-9/10", 4, 10))
        assertEquals(FilePiece.START_AGAIN, FaceAddon.piece(200, null, 4, 10))
        assertEquals(FilePiece.START_AGAIN, FaceAddon.piece(206, "bytes 0-9/10", 0, 10))
        assertEquals(FilePiece.DAMAGED, FaceAddon.piece(206, "bytes 5-9/10", 4, 10))
        assertEquals(FilePiece.DAMAGED, FaceAddon.piece(206, "bytes 4-9/11", 4, 10))
        assertEquals(FilePiece.DAMAGED, FaceAddon.piece(206, null, 4, 10))
        assertEquals(FilePiece.RANGE_REFUSED, FaceAddon.piece(416, null, 4, 10))
        assertEquals(FilePiece.DAMAGED, FaceAddon.piece(302, null, 4, 10))
    }

    @Test
    fun a17_a18_theSentencesOfAFailedFile() {
        assertTrue(FaceAddon.DAMAGED.contains("deleted and is never used"))
        assertEquals(FaceAddon.GONE, FaceAddon.refusal(404, "file_not_found"))
        assertEquals(FaceAddon.GONE, FaceAddon.refusal(417, "file_not_found"))
        assertEquals(FaceAddon.NOT_FOR_YOU, FaceAddon.refusal(403, "not_allowed"))
    }

    @Test
    fun a19_progressInMegabytes() {
        assertEquals("Downloading the face files: 12 of 30 MB", FaceAddon.progress(12_999_999, 29_000_001))
        assertEquals("Downloading the face files: 0 of 1 MB", FaceAddon.progress(0, 1))
    }

    @Test
    fun textFieldsAreReadExactly() {
        assertEquals(true, FaceAddon.flag("true"))
        assertNull(FaceAddon.flag("True"))
        assertEquals(12L, FaceAddon.count("12"))
        assertNull(FaceAddon.count("-1"))
        assertNull(FaceAddon.count("1.0"))
        assertNull(FaceAddon.count(""))
    }
}
