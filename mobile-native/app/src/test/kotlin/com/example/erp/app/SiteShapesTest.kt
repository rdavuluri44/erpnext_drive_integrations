package com.example.erp.app

import com.example.erp.core.FenceShape
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.GZIPOutputStream
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The outlines in a site's map file (`make_site_map.py`, write_pmtiles): read when they are good; a file without them, cut
 * off, too large or with a wrong header gives none, never an error. All places are made up.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SiteShapesTest {
    companion object {
        const val SQUARE = "[[[10.001,20.001],[10.002,20.001],[10.002,20.002],[10.001,20.001]]]"
        val ONE = details(outline(SQUARE))

        fun outline(places: String, properties: String = "{}", type: String = "Polygon") =
            """{"type":"Feature","properties":$properties,"geometry":{"type":"$type","coordinates":$places}}"""

        /** The details as the map-maker writes them: other fields before and after the outlines. */
        fun details(vararg features: String) =
            """{"name":"site map","attribution":"x","buildings":{"type":"FeatureCollection","features":[${features.joinToString(",")}]},"terrain_source":null}"""

        private fun gzip(bytes: ByteArray) = ByteArrayOutputStream().also { out -> GZIPOutputStream(out).use { it.write(bytes) } }.toByteArray()

        /** A PMTiles v3 file with [details] and no tiles; [at], [length] and [packing] as the header says them. */
        fun file(details: String, packed: ByteArray = gzip(details.toByteArray()), at: Long = 130, length: Long = packed.size.toLong(), packing: Byte = 2): ByteArray =
            ByteBuffer.allocate(130 + packed.size + 5).order(ByteOrder.LITTLE_ENDIAN)
                .put("PMTiles".toByteArray()).put(3).putLong(24, at).putLong(32, length).put(97, packing).also { it.position(130) }.put(packed).array()
    }

    private fun blocks(file: ByteArray) = JSONObject(SiteShapes.read(file)!!.buildings!!).features()
    private fun JSONObject.features() = getJSONArray("features").let { all -> (0 until all.length()).map(all::getJSONObject) }
    private fun JSONObject.height() = getJSONObject("properties").getDouble("height")

    /** One of three shades from the outline itself: the same at every opening, and each used about as often. */
    @Test
    fun eachBuildingKeepsItsShade() {
        val row = (0 until 60).map { i -> outline("[[[${i / 1000.0},20.0],[${(i + 1) / 1000.0},20.0],[${(i + 1) / 1000.0},20.1],[${i / 1000.0},20.0]]]") }.toTypedArray()
        fun shades() = blocks(file(details(*row))).map { it.getJSONObject("properties").getInt("shade") }
        assertEquals(shades(), shades())
        assertEquals(setOf(0, 1, 2), shades().toSet())
        assertTrue("most neighbours differ: ${shades()}", shades().zipWithNext().count { (one, next) -> one != next } > 30)
    }

    /** Places in metres east and north of a made-up point, as a file has them. */
    private fun metres(vararg rings: List<Pair<Double, Double>>) = rings.joinToString(",", "[", "]") { ring ->
        (ring + ring.first()).joinToString(",", "[", "]") { (x, y) -> "[${10 + x / (111_195 * cos(Math.toRadians(20.0)))},${20 + y / 111_195}]" }
    }

    private fun JSONObject.rings() = getJSONObject("geometry").getJSONArray("coordinates").let { all ->
        (0 until all.length()).map { r -> all.getJSONArray(r).let { ring -> (0 until ring.length()).map { ring.getJSONArray(it).let { at -> (at.getDouble(0) - 10) * 111_195 * cos(Math.toRadians(20.0)) to (at.getDouble(1) - 20) * 111_195 } } } }
    }

    private fun turned(ring: List<Pair<Double, Double>>, degrees: Double) = Math.toRadians(degrees).let { t -> ring.map { (x, y) -> x * cos(t) - y * sin(t) to x * sin(t) + y * cos(t) } }

    /** The tilted view's own copy: a gap between neighbours, whichever way they stand; the true outline is written as it was read. */
    @Test
    fun aBlockStandsALittleInsideItsOutlineAndTheOutlineStaysTrue() {
        fun box(x: Double, wide: Double, deep: Double) = listOf(x to 0.0, x + wide to 0.0, x + wide to deep, x to deep)
        for (degrees in listOf(0.0, 30.0, 45.0)) {
            val row = listOf(metres(turned(box(0.0, 5.0, 15.0), degrees)), metres(turned(box(5.0, 5.0, 15.0), degrees)))
            val got = SiteShapes.read(file(details(*row.map { outline(it) }.toTypedArray())))!!
            val kept = JSONObject(got.buildings!!).features()
            for ((i, one) in row.withIndex()) assertEquals(org.json.JSONArray(one).toString(), kept[i].getJSONObject("geometry").getJSONArray("coordinates").toString())
            val (left, right) = JSONObject(got.blocks!!).features().map { turned(it.rings()[0], -degrees) }
            assertEquals("the gap at $degrees", 0.6, right.minOf { it.first } - left.maxOf { it.first }, 0.03)
            assertEquals("the ends at $degrees", 0.53, left.minOf { it.second }, 0.03)
        }
    }

    /** P379 takes the true outline for the fence's corners, never the smaller block; both also when the file names its buildings twice. */
    @Test
    fun theFencesCornersAreTheTrueOutlineAndNotTheBlock() {
        val house = listOf(0.0 to 0.0, 10.0 to 0.0, 10.0 to 20.0, 0.0 to 20.0)
        val one = outline(metres(house))
        val other = outline(metres(house.map { (x, y) -> x + 500 to y }))
        val got = SiteShapes.read(file("""{"buildings":{"features":[$other,$other]},"buildings":{"features":[$one]}}"""))!!
        val corners = got.outlines.single().corners
        assertEquals(4, corners.size)
        assertEquals("the true size", 200.0, FenceShape.areaM2(corners), 0.5)
        val block = JSONObject(got.blocks!!).features().single().rings()[0]
        assertEquals("the block's", 10 - 2 * 0.53, block.maxOf { it.first } - block.minOf { it.first }, 0.03)
        assertEquals("drawn flat: the true one", 10.0, JSONObject(got.buildings!!).features().single().rings()[0].let { r -> r.maxOf { it.first } - r.minOf { it.first } }, 0.03)
        val gone = SiteShapes.read(file("""{"buildings":{"features":[$one]},"buildings":{"features":[]},"water":{"features":[$one]}}"""))!!
        assertNull(gone.buildings)
        assertNull(gone.blocks)
        assertEquals(0, gone.outlines.size)
    }

    /** As fine and as flat as a damaged file can have them: still as many places, no number that is none. */
    @Test
    fun aThinOrFlatOutlineGivesABlockWithoutAnError() {
        fun block(places: String) = JSONObject(SiteShapes.read(file(details(outline(places))))!!.blocks!!).features().single().rings()[0]
        val thin = block("[[[10.0,20.0],[10.0002,20.0],[10.0002,20.000001],[10.0,20.000001],[10.0,20.0]]]")
        assertEquals(5, thin.size)
        assertTrue("0.1 m thin, not empty: $thin", thin.maxOf { it.second } - thin.minOf { it.second } > 0.08)
        assertFalse(FenceShape.crosses(thin.dropLast(1).map { (x, y) -> FenceShape.Corner(20 + y / 111_195, 10 + x / 100_000) }))
        assertEquals("one place", 4, block("[[[10,20],[10,20],[10,20],[10,20]]]").size)
        assertEquals("one line", 4, block("[[[10,20],[10.001,20],[10.002,20],[10,20]]]").size)
    }

    @Test
    fun aSmallShedKeepsItsShapeAndNoBlockCrossesItself() {
        fun block(vararg rings: List<Pair<Double, Double>>) = JSONObject(SiteShapes.read(file(details(outline(metres(*rings)))))!!.blocks!!).features().single().rings()
        val shed = listOf(0.0 to 0.0, 2.0 to 0.0, 2.0 to 3.0, 0.0 to 3.0)
        val small = block(shed)[0]
        assertEquals("12 % less wide", 1.76, small.maxOf { it.first } - small.minOf { it.first }, 0.03)
        assertEquals("12 % less deep", 2.64, small.maxOf { it.second } - small.minOf { it.second }, 0.03)
        val bent = listOf(0.0 to 0.0, 20.0 to 0.0, 20.0 to 4.0, 4.0 to 4.0, 4.0 to 30.0, 0.0 to 30.0)
        val comb = listOf(0.0 to 0.0, 9.0 to 0.0, 9.0 to 9.0, 6.0 to 9.0, 6.0 to 0.2, 3.0 to 0.2, 3.0 to 9.0, 0.0 to 9.0)
        for (shape in listOf(shed, bent, turned(bent, 25.0), comb, turned(comb, 70.0))) {
            val got = block(shape)[0]
            assertEquals(shape.size + 1, got.size)
            assertEquals("closed", got.first(), got.last())
            assertFalse("$shape", FenceShape.crosses(got.dropLast(1).map { (x, y) -> FenceShape.Corner(20 + y / 111_195, 10 + x / 100_000) }))
            for ((was, now) in shape.zip(got)) assertTrue("$was to $now", hypot(was.first - now.first, was.second - now.second) <= 0.77)
        }
        // A yard stays inside, with walls around it.
        val (outer, yard) = block(listOf(0.0 to 0.0, 12.0 to 0.0, 12.0 to 12.0, 0.0 to 12.0), listOf(3.0 to 3.0, 3.0 to 9.0, 9.0 to 9.0, 9.0 to 3.0))
        assertTrue("$outer $yard", yard.minOf { it.first } - outer.minOf { it.first } > 2.4 && outer.maxOf { it.second } - yard.maxOf { it.second } > 2.4)
    }

    @Test
    fun theBuildingsAreReadWithTheirHeights() {
        val got = blocks(file(details(outline(SQUARE, """{"height_m":12.5}"""), outline(SQUARE), outline(SQUARE, """{"height_m":null}"""), outline(SQUARE, """{"height_m":-1}"""))))
        assertEquals("the known one, else by the size", listOf(12.5, 9.5, 9.5, 9.5), got.map { it.height() })
        val ring = got[0].getJSONObject("geometry").getJSONArray("coordinates").getJSONArray(0)
        assertEquals(4, ring.length())
        assertEquals(10.002, ring.getJSONArray(1).getDouble(0), 0.0)
        assertEquals(20.001, ring.getJSONArray(1).getDouble(1), 0.0)
        assertEquals("not packed", 1, blocks(file(ONE, ONE.toByteArray(), packing = 1)).size)
    }

    /** Three steps by the ground, a yard left out; a known height always wins. Both copies of a building have the same one. */
    @Test
    fun aHeightThatIsNotKnownIsGuessedFromTheSize() {
        fun box(wide: Double, deep: Double, at: Double = 0.0) = listOf(at to at, at + wide to at, at + wide to at + deep, at to at + deep)
        val sizes = listOf(metres(box(5.0, 11.9)) to 4.0, metres(box(5.0, 12.1)) to 6.5, metres(box(10.0, 24.9)) to 6.5, metres(box(10.0, 25.1)) to 9.5, metres(box(200.0, 100.0)) to 9.5, metres(box(20.0, 20.0), box(15.0, 15.0, 2.0)) to 6.5)
        val got = SiteShapes.read(file(details(*sizes.map { outline(it.first) }.toTypedArray(), outline(metres(box(5.0, 5.0)), """{"height_m":31}"""))))!!
        for (all in listOf(got.buildings, got.blocks)) assertEquals(sizes.map { it.second } + 31.0, JSONObject(all!!).features().map { it.height() })
    }

    @Test
    fun aShapeThatIsNoOutlineIsLeftOutAndTheOthersStay() {
        val odd = listOf(
            outline("[10.0,20.0]", type = "Point"), outline("[[[10.0,20.0],[10.1,20.0]]]"), outline("[]"), outline("null"), outline("[[[10,95],[11,95],[11,96],[10,95]]]"),
            outline("[[[\"a\",1],[1,1],[1,2],[1,1]]]"), outline("[[[[[[1]]]]]]"), "7", "{}", """{"geometry":[]}""",
        )
        assertEquals(1, blocks(file(details(*odd.toTypedArray(), outline(SQUARE)))).size)
        assertNull(SiteShapes.read(file(details(*odd.toTypedArray()))))
    }

    /** P379: the same buildings as numbers: the outer edge and the open yards; what is not drawn cannot be used either. */
    @Test
    fun theOutlinesAreGivenAsNumbersToo() {
        val yard = "[[10.0014,20.0014],[10.0016,20.0014],[10.0016,20.0016],[10.0014,20.0014]]"
        val odd = arrayOf(outline("[]"), outline("null"), outline("[[[10.0,20.0],[10.1,20.0]]]"), outline("[[[10,95],[11,95],[11,96],[10,95]]]"), outline("${SQUARE.dropLast(1)},[[1,2]]]"), "7")
        val got = SiteShapes.read(file(details(*odd, outline(SQUARE), outline("${SQUARE.dropLast(1)},$yard]"))))!!
        assertEquals(blocks(file(details(*odd, outline(SQUARE), outline("${SQUARE.dropLast(1)},$yard]")))).size, got.outlines.size)
        assertEquals(listOf(0, 1), got.outlines.map { it.yards.size })
        assertEquals(listOf(FenceShape.Corner(20.001, 10.001), FenceShape.Corner(20.001, 10.002), FenceShape.Corner(20.002, 10.002), FenceShape.Corner(20.001, 10.001)), got.outlines[0].outline)
        // Named twice: only the last ones are drawn, so only they can be used.
        val twice = SiteShapes.read(file("""{"buildings":{"features":[${outline(SQUARE)},${outline(SQUARE)}]},"buildings":{"features":[${outline(SQUARE)}]}}"""))!!
        assertEquals(1, twice.outlines.size)
        assertEquals("no buildings", 0, SiteShapes.read(file("""{"water":{"features":[${outline(SQUARE)}]}}"""))!!.outlines.size)
    }

    @Test
    fun roadsWaterAndGreenAreasAreEachOptional() {
        fun part(name: String, vararg features: String) = """"$name":{"type":"FeatureCollection","features":[${features.joinToString(",")}]}"""
        val way = "[[10.0,20.0],[10.1,20.0]]"
        fun road(kind: String) = outline(way, """{"class":"$kind"}""", "LineString")
        val roads = part("roads", road("major"), road("minor"), road("path"), road("motorway\\\""), outline(way, type = "LineString"), outline("[[10.0,20.0]]", type = "LineString"), outline(SQUARE))
        val all = SiteShapes.read(file("{$roads,${part("water", outline(SQUARE), outline(way, type = "LineString"))},${part("green", outline(SQUARE))},${part("buildings", outline(SQUARE))}}"))!!
        assertEquals(listOf("major", "minor", "path", "minor", "minor"), JSONObject(all.roads!!).features().map { it.getJSONObject("properties").getString("class") })
        for (one in listOf(all.water, all.green, all.buildings)) assertEquals(1, JSONObject(one!!).features().size)
        val only = SiteShapes.read(file("{$roads,\"water\":7}"))!!
        assertNotNull(only.roads)
        for (none in listOf(only.water, only.green, only.buildings)) assertNull(none)
    }

    @Test
    fun aFileWithoutBuildingsHasNone() {
        for (none in listOf(details(), "{}", """{"buildings":null}""", """{"buildings":[]}""", """{"buildings":{"features":7}}""", "[]", "7")) assertNull(none, SiteShapes.read(file(none)))
    }

    @Test
    fun aDamagedFileGivesNoneAndNeverAnError() {
        val good = file(ONE)
        assertNotNull(SiteShapes.read(good))
        val packed = gzip(ONE.toByteArray())
        assertNull("cut off inside the details", SiteShapes.read(file(ONE, length = packed.size / 2L)))
        assertNull("the file itself cut off", SiteShapes.read(good.copyOf(140)))
        for (size in listOf(0, 7, 126, 127)) assertNull("$size bytes", SiteShapes.read(good.copyOf(size)))
        assertNull("not gzip", SiteShapes.read(file(ONE, ONE.toByteArray())))
        assertNull("an unknown packing", SiteShapes.read(file(ONE, packing = 4)))
        assertNull("not JSON to the end", SiteShapes.read(file(ONE.dropLast(1))))
        assertNull("something behind the JSON", SiteShapes.read(file("$ONE x")))
        assertNull("another version", SiteShapes.read(good.copyOf().also { it[7] = 2 }))
        assertNull("another file", SiteShapes.read(good.copyOf().also { it[0] = 0 }))
    }

    @Test
    fun wrongPlacesInTheHeaderGiveNone() {
        for ((at, length) in listOf(-1L to 10L, 0L to 10L, 126L to 10L, 130L to 0L, 130L to -5L, 130L to 1_000_000L, 1_000_000L to 10L, Long.MAX_VALUE to 10L, 130L to Long.MAX_VALUE, Long.MIN_VALUE to Long.MIN_VALUE)) {
            assertNull("$at, $length", SiteShapes.read(file(ONE, at = at, length = length)))
        }
    }

    /** Tiny lists take far more memory than their text; one square is 14 (4 places of 3, and 2 lists around them) and its block's 4 places 12 more, its height one more. */
    @Test
    fun moreNumbersThanAnOutlineNeedsAreNotKept() {
        val two = file(details(outline(SQUARE), outline(SQUARE)))
        assertNotNull(SiteShapes.read(two, perShape = 26, inAll = 52))
        assertNull("one shape too large", SiteShapes.read(two, perShape = 25, inAll = 52))
        assertNull("too many in all", SiteShapes.read(two, perShape = 26, inAll = 51))
        assertNull("empty lists count", SiteShapes.read(file(details(outline("[${"[],".repeat(50)}[]]"), outline(SQUARE))), perShape = 50, inAll = 1000))
        assertNull("the real limit for one shape", SiteShapes.read(file(details(outline("[${"[],".repeat(100_000)}[]]"), outline(SQUARE)))))
    }

    @Test
    fun moreThanTheServerAllowsIsNotUnpacked() {
        val room = SiteShapes.MAX_DETAILS - ONE.length
        assertEquals("exactly the limit", 1, blocks(file(ONE + " ".repeat(room))).size)
        assertNull("one byte more", SiteShapes.read(file(ONE + " ".repeat(room + 1))))
        assertNull("a small file that unpacks to 64 MB", SiteShapes.read(file("{", gzip(ByteArray(64 shl 20) { ' '.code.toByte() }))))
    }
}
