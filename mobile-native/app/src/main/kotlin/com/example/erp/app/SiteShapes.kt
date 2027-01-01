package com.example.erp.app

import android.util.JsonReader
import android.util.JsonToken
import com.example.erp.core.Building
import com.example.erp.core.FenceShape
import java.io.ByteArrayInputStream
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.GZIPInputStream
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.round

/**
 * What a site's map file carries to draw beside its picture, in the file's own details (P298,
 * `tools/site_map/make_site_map.py`: PMTiles v3, gzip JSON): the building outlines, and the roads, water and green areas when
 * the map-maker gives them (`buildings`, `roads`, `water`, `green`). Each is GeoJSON written again by us from the places that
 * were read, null when there are none. A building has a `height` in metres: the known one (`height_m`), else
 * [guessed] from its size, and a `shade` (0, 1 or 2). A road has a `class`: major, path, else minor.
 *
 * [blocks] are the same buildings for the tilted drawing only, each a little smaller ([apart]), so that a gap shows between
 * neighbours wall to wall. The true outlines stay in [buildings]: the flat map and a block's edge on the ground. [outlines]:
 * the true ones as numbers, for "Use this building" (P379).
 */
class SiteShapes private constructor(val buildings: String?, val blocks: String?, val roads: String?, val water: String?, val green: String?, val outlines: List<Building>) {
    companion object {
        /** The most the details may unpack to (the server's site_map.MAX_DETAILS); nothing past it is unpacked. */
        const val MAX_DETAILS = 8 shl 20

        private const val HEADER = 127
        private const val MAX_HEIGHT_M = 1000.0
        private const val MAX_NESTING = 4

        /** The most a wall of a block is drawn inside its outline: 12 % of the half width, and 0.53 m (at a corner both ways: 0.75 m). */
        private const val APART = 0.12
        private const val APART_M = 0.53
        private const val DEGREE_M = 111_195.0

        /**
         * The most numbers and lists read for one shape, and for all of a file's: a few MB of tiny lists would fill the memory. A
         * building's places count twice, for its block too: [MAX_DETAILS] of nothing but places with six decimals are 2.2 million. One
         * building may so have about 16,600 places.
         */
        private const val MAX_SHAPE = 100_000
        private const val MAX_ALL = 2_500_000
        private val KINDS = setOf("buildings", "roads", "water", "green")

        /**
         * The shapes of the map [file]; null when it has none, or its details are missing, damaged or too large: the page
         * then shows the picture only. A single shape that is not a real outline is left out. Call it off the main thread.
         */
        fun read(file: ByteArray): SiteShapes? = read(file, MAX_SHAPE, MAX_ALL)

        internal fun read(file: ByteArray, perShape: Int, inAll: Int): SiteShapes? = try {
            details(file)?.let { shapes(JsonReader(it.reader()), Count(perShape, inAll)) }
        } catch (e: IOException) {
            null // cut off, not gzip, not JSON, or more than is taken
        } catch (e: IllegalStateException) {
            null // JSON of another shape
        } catch (e: NumberFormatException) {
            null
        }

        private fun details(file: ByteArray): InputStream? {
            if (file.size < HEADER || !"PMTiles\u0003".toByteArray().contentEquals(file.copyOf(8))) return null
            val header = ByteBuffer.wrap(file).order(ByteOrder.LITTLE_ENDIAN)
            val at = header.getLong(24)
            val length = header.getLong(32)
            if (at < HEADER || length !in 1L..MAX_DETAILS || at > file.size - length) return null
            val packed = ByteArrayInputStream(file, at.toInt(), length.toInt())
            return when (file[97].toInt()) {
                1 -> packed
                2 -> AtMost(GZIPInputStream(packed), MAX_DETAILS)
                else -> null
            }
        }

        private fun shapes(json: JsonReader, count: Count): SiteShapes? {
            val found = mutableMapOf<String, String?>()
            val outlines = mutableListOf<Building>()
            json.fields { name -> if (name in KINDS) json.collection(name, count, outlines).let { (all, blocks) -> found[name] = all; if (name == "buildings") found["blocks"] = blocks } else json.skipValue() }
            if (json.peek() != JsonToken.END_DOCUMENT || found.values.all { it == null }) return null
            return SiteShapes(found["buildings"], found["blocks"], found["roads"], found["water"], found["green"], outlines)
        }

        /** Every field of an object ([each] reads its value); anything else is stepped over. */
        private inline fun JsonReader.fields(each: (String) -> Unit) {
            if (peek() != JsonToken.BEGIN_OBJECT) return skipValue()
            beginObject()
            while (hasNext()) each(nextName())
            endObject()
        }

        /** The shapes of one [kind] and, for buildings, the blocks that stand on them; null when there are none. */
        private fun JsonReader.collection(kind: String, count: Count, outlines: MutableList<Building>): Pair<String?, String?> {
            if (kind == "buildings") outlines.clear() // named twice in a damaged file: only the last ones are drawn
            val out = StringBuilder()
            val blocks = StringBuilder()
            fun StringBuilder.add(one: String) = append(if (isEmpty()) "" else ",").append(one)
            fun StringBuilder.all() = if (isEmpty()) null else """{"type":"FeatureCollection","features":[$this]}"""
            fields { name ->
                if (name == "features" && peek() == JsonToken.BEGIN_ARRAY) {
                    beginArray()
                    while (hasNext()) feature(kind, count, outlines)?.let { (shape, block) -> out.add(shape); if (block != null) blocks.add(block) }
                    endArray()
                } else skipValue()
            }
            return out.all() to blocks.all()
        }

        private fun JsonReader.feature(kind: String, count: Count, outlines: MutableList<Building>): Pair<String, String?>? {
            count.newShape()
            var type: String? = null
            var places: Any? = null
            var height: Double? = null
            var road: String? = null
            fields { part ->
                when (part) {
                    "geometry" -> fields { name -> if (name == "type") type = text() else if (name == "coordinates") places = numbers(count) else skipValue() }
                    "properties" -> fields { name -> if (name == "height_m") height = numbers(count) as? Double else if (name == "class") road = text() else skipValue() }
                    else -> skipValue()
                }
            }
            val wanted = if (kind == "roads") "LineString" else "Polygon"
            val drawn = places.takeIf { type == wanted }?.let { if (kind == "roads") line(it, 2) else polygon(it) } ?: return null
            val building = if (kind == "buildings") rings(places).let { Building(it.first(), it.drop(1)) }.also { outlines += it } else null
            val properties = when (kind) {
                "buildings" -> """"height":${height?.takeIf { it > 0 && it <= MAX_HEIGHT_M } ?: guessed(building!!)},"shade":${shade(drawn)}"""
                "roads" -> """"class":"${road?.takeIf { it == "major" || it == "path" } ?: "minor"}""""
                else -> ""
            }
            fun written(coordinates: String) = """{"type":"Feature","properties":{$properties},"geometry":{"type":"$wanted","coordinates":$coordinates}}"""
            return written(drawn) to building?.let { written(apart(it, count)) }
        }

        /** A height in metres by the ground a building stands on, yards left out: only where none is known. The page says so under "Map data". */
        private fun guessed(building: Building): Double {
            val m2 = FenceShape.areaM2(building.outline) - building.yards.sumOf { FenceShape.areaM2(it) }
            return if (m2 < 60) 4.0 else if (m2 < 250) 6.5 else 9.5
        }

        /** 0, 1 or 2, from the outline itself, so the same at every opening; mixed, as outlines side by side read almost the same. */
        private fun shade(outline: String) = (outline.hashCode() * -0x61C8864F ushr 16) % 3

        /**
         * The outline of [building] a little smaller: along its longest side and across it, each point nearer to the middle by the
         * same share. Straight lines stay straight, so an outline that does not cross itself still does not, and a yard
         * inside stays inside. Its numbers count like those that were read. Only for the drawing: never a place to stand on.
         */
        private fun apart(building: Building, count: Count): String {
            val (lat, lon) = building.outline[0]
            val wide = DEGREE_M * cos(Math.toRadians(lat))
            val flat = (listOf(building.outline) + building.yards).map { ring -> ring.map { (it.longitude - lon) * wide to (it.latitude - lat) * DEGREE_M } }
            val (a, b) = flat[0].zipWithNext().maxBy { (a, b) -> hypot(b.first - a.first, b.second - a.second) }
            val long = hypot(b.first - a.first, b.second - a.second).takeIf { it > 0 } ?: 1.0
            val c = (b.first - a.first) / long
            val s = (b.second - a.second) / long
            val turned = flat.map { ring -> ring.map { (x, y) -> x * c + y * s to y * c - x * s } }
            fun nearer(all: List<Double>): (Double) -> Double {
                val half = (all.max() - all.min()) / 2
                val middle = all.min() + half
                val by = 1 - min(APART, APART_M / half)
                return { middle + (it - middle) * by }
            }
            val along = nearer(turned[0].map { it.first })
            val across = nearer(turned[0].map { it.second })
            return turned.joinToString(",", "[", "]") { ring ->
                ring.joinToString(",", "[", "]") { (u, v) ->
                    repeat(3) { count.one() }
                    val (x, y) = along(u) to across(v)
                    "[${seven(lon + (x * c - y * s) / wide)},${seven(lat + (x * s + y * c) / DEGREE_M)}]"
                }
            }
        }

        /** Seven decimals of a degree: a centimetre, ten times finer than the file and as fine as the map engine draws. */
        private fun seven(degrees: Double) = round(degrees * 1e7) / 1e7

        private fun JsonReader.text(): String? = if (peek() == JsonToken.STRING) nextString() else null.also { skipValue() }

        /** A number, or lists of them as deep as an outline goes; anything else is null. */
        private fun JsonReader.numbers(count: Count, depth: Int = 0): Any? {
            count.one()
            return when {
                peek() == JsonToken.NUMBER -> nextDouble()
                peek() == JsonToken.BEGIN_ARRAY && depth < MAX_NESTING -> {
                    beginArray()
                    val all = mutableListOf<Any?>()
                    while (hasNext()) all += numbers(count, depth + 1)
                    endArray()
                    all
                }
                else -> null.also { skipValue() }
            }
        }

        private fun polygon(rings: Any): String? =
            (rings as? List<*>)?.takeIf { it.isNotEmpty() }?.map { line(it, 4) ?: return null }?.joinToString(",", "[", "]")

        /** The rings of an outline that [polygon] took. */
        private fun rings(places: Any?): List<List<FenceShape.Corner>> = (places as List<*>).map { ring ->
            (ring as List<*>).map { at -> (at as List<*>).let { FenceShape.Corner(it[1] as Double, it[0] as Double) } }
        }

        private fun line(places: Any?, least: Int): String? =
            (places as? List<*>)?.takeIf { it.size >= least }?.map { place(it) ?: return null }?.joinToString(",", "[", "]")

        private fun place(at: Any?): String? {
            val (lon, lat) = (at as? List<*>)?.takeIf { it.size >= 2 } ?: return null
            return if (lon is Double && lat is Double && lon in -180.0..180.0 && lat in -85.0..85.0) "[$lon,$lat]" else null
        }
    }

    /** Every number and list read, for one shape and in all; past either limit the reading ends in an error. */
    private class Count(private val perShape: Int, private val inAll: Int) {
        private var shape = 0
        private var all = 0

        fun newShape() {
            shape = 0
        }

        fun one() {
            if (++shape > perShape || ++all > inAll) throw IOException("more than $perShape in a shape or $inAll in all")
        }
    }

    /** A stream that ends in an error past [most] bytes: a small packed file can hold gigabytes. */
    private class AtMost(from: InputStream, private val most: Int) : FilterInputStream(from) {
        private var count = 0L

        override fun read(): Int = super.read().also { if (it >= 0) counted(1) }
        override fun read(b: ByteArray, off: Int, len: Int): Int = super.read(b, off, len).also { if (it > 0) counted(it) }

        private fun counted(n: Int) {
            count += n
            if (count > most) throw IOException("larger than $most bytes")
        }
    }
}
