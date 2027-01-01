package com.example.erp.core

import java.math.BigDecimal
import java.math.RoundingMode
import java.util.Locale
import kotlin.math.abs
import kotlin.math.cos

/*
 * A fence drawn on the map (b144, plan draw-fence-on-map-2026-12-19): an extra choice beside the walked fence. The
 * person taps the corners of the place on the site's own map (MapLibre, behind the app's FenceMap); the app takes each corner's latitude and longitude, checks
 * the shape as the server checks a walked boundary ([FenceShape], the server's site_boundary.validate ported), signs it
 * once with the phone key (its own first line, `unformat-drawn-zone-v1`) and sends it to `site_zones.propose_drawn`.
 * The server takes a drawn fence only when `bootstrap` has `drawn_zones` (P298); otherwise the screen offers the walk.
 * A drawn zone counts for attendance only once it is approved and confirmed on site (the server's `counts`).
 *
 * Path table (one test per row in DrawnFenceTest, named by its number):
 *
 * | #   | Case                                                       | Result                                                     |
 * |-----|------------------------------------------------------------|------------------------------------------------------------|
 * | F1  | a tap on the map                                           | a corner at the tap's place (7 decimals), at the end       |
 * | F2  | a corner moved                                             | that corner at its new place, the others as they were      |
 * | F3  | undo                                                       | the drawing before the last change (add, move or close); a |
 * |     |                                                            | closed shape with nothing before it opens again            |
 * | F4  | close with fewer than 3 corners                            | refused in words, the drawing stays open                   |
 * | F5  | close with two sides crossing                              | refused in words, the drawing stays open                   |
 * | F6  | close with an area below the smallest or above the largest | refused in words (above: the limit in hectares), the       |
 * |     |                                                            | drawing stays open; the server's refusal in the same words |
 * | F7  | close with more corners than a fence may have; a tap past  | refused in words; no corner added past the limit           |
 * |     | the limit                                                  |                                                            |
 * | F8  | close with a good shape                                    | closed; a tap or a move then changes nothing until undo    |
 * | F9  | the area                                                   | the shoelace area on a local flat map, as the server; m²   |
 * |     |                                                            | below 10,000, hectares above                               |
 * | F10 | `bootstrap` `drawn_zones` (the capability)                 | its limits read; missing, not an object or a number        |
 * |     |                                                            | missing or not above 0: not offered (the walk instead)     |
 * | F11 | the signed fence                                           | `{user, site, request_id, label, source: "drawn", points:  |
 * |     |                                                            | [[seq, latitude, longitude]], drawn_at}` as base64url      |
 * | F12 | the proposal's arguments                                   | site, label, request_id, points (JSON, in order), signed,  |
 * |     |                                                            | signature; `reason` only when typed                        |
 * | F13 | the answer                                                 | the zone's state in words (Zones.approveIt, answered);     |
 * |     |                                                            | `repeated` the same; a refusal in words; damaged: "could   |
 * |     |                                                            | not be read"                                               |
 * | F14 | no answer, unsafe, a server failure, `busy`, `in_progress` | the same signed proposal again by itself (same request_id)  |
 * |     | 429, 408, a 409 without a code, a 404 outside Frappe      |                                                            |
 * | F15 | a zone's `source` and `site_confirmed`                     | drawn, false: "Drawn on the map, not yet confirmed on      |
 * |     |                                                            | site"; true: "Fence confirmed on site"; not sent: nothing  |
 * |     |                                                            | said; with `needs_site_confirm` true: it does not count    |
 * |     |                                                            | until then                                                 |
 * | F17 | the site map's read (`site_map.site_map`, its `map`)       | ready with url (`/api/method/...` on the one server),      |
 * |     |                                                            | version, bounds [west, south, east, north], scene_date,    |
 * |     |                                                            | size_bytes, sha256, credit; anything missing or damaged:   |
 * |     |                                                            | not ready ("The site map is not ready yet.")               |
 * | F18 | the picture's credit                                       | the server's `credit`; none: "Contains modified Copernicus |
 * |     |                                                            | Sentinel data <year of scene_date or made_at>"; on the map |
 * |     |                                                            | that sentence out of the credit (none in it: the whole     |
 * |     |                                                            | credit), the whole text under "Map data"                   |
 * | F19 | the margin and the after-drawing line                      | `drawn_zones` `margin_m` said in metres; after saving:     |
 * |     |                                                            | [CONFIRM_ON_SITE]                                          |
 * | F20 | the phone's place on the map                             | a dot only for a real fix, exact to 1 km or better; else   |
 * |     |                                                            | one line that says what to do ([hereLine])                 |
 * | F21 | where the map opens                                        | the phone's place when it lies on the map, else the site's |
 * |     |                                                            | saved point, else the middle                               |
 * | F22 | the site's saved point and radius                          | from `bootstrap` `check_in_sites[]`, which has only the    |
 * |     |                                                            | sites where the person checks in; else no pin              |
 * | F16 | a walked boundary's points                                 | the same checks as F4-F7 ([FenceShape.problem]); the walk  |
 * |     |                                                            | screen does not use them before signing yet (cleanup)      |
 * | F23 | a finger on the map ([MapTouch])                           | a tap means the place where the finger came down; only a   |
 * |     |                                                            | corner off the middle is dragged, and none while one is    |
 * |     |                                                            | picked; let go outside the map in view, nothing moves; two |
 * |     |                                                            | fingers turn and zoom, and never change a corner           |
 * | F24 | which building is at the cross ([Building.near])           | the one the cross is on, else the nearest at most 10 m     |
 * |     |                                                            | from its edge; beside them, every one less than 1 m farther |
 * |     |                                                            | is equally near; in an open yard its edge is the nearest   |
 * | F25 | "Use this building" ([DrawnFence.noUse])                   | its outer edge as the corners, never simplified; none, two |
 * |     |                                                            | equally near, the same corners already, too many, too      |
 * |     |                                                            | small, too large, crossing or damaged: said, nothing       |
 * |     |                                                            | changes                                                    |
 * | F26 | the corners of a building in the drawing                   | instead of all corners; one undo brings those back         |
 */

/** The shape rules of a fence, walked or drawn: the server's site_boundary.validate, so the phone says it first. */
object FenceShape {
    data class Corner(val latitude: Double, val longitude: Double)

    /** The server's limits (site_boundary.DEFAULTS); P298 sends the site's own in `drawn_zones`. [marginM]: F19. */
    data class Limits(val minAreaM2: Double, val maxAreaM2: Double, val maxPoints: Int, val marginM: Double? = null)

    val DEFAULT_LIMITS = Limits(100.0, 50_000_000.0, 500)

    const val TOO_FEW = "A fence needs at least 3 corners."
    const val CROSSES = "Sides cross. Move a corner."
    const val TOO_SMALL = "Too small. Draw around the whole place."
    const val TOO_LARGE = "The fence is larger than one site may be. Draw a smaller one, or split it into zones."

    /** F6 (owner, 22 December 2026, #476): a drawing over the largest drawn area; the server's site_boundary.DRAWN_TOO_LARGE. */
    fun drawnTooLarge(limitM2: Double) =
        "This drawing is larger than ${hectares(limitM2)}, the most that may be drawn on the map. Draw a smaller one, or walk the edge instead."

    /** A limit in whole hectares, else with at most two decimals, rounded down (the server's site_boundary.hectares). */
    fun hectares(m2: Double): String {
        val value = BigDecimal(m2.toString()).movePointLeft(4).setScale(2, RoundingMode.DOWN)
        val text = String.format(Locale.US, "%,.2f", value).trimEnd('0').trimEnd('.')
        return if (text == "1") "1 hectare" else "$text hectares"
    }

    fun tooMany(limit: Int) = "A fence may have at most $limit corners."

    internal const val EARTH_M = 6_371_000.0

    /** The corners on a local flat map around their middle, in metres (the server's `_projector`). */
    private fun flat(corners: List<Corner>): List<Pair<Double, Double>> {
        val lat0 = corners.sumOf { it.latitude } / corners.size
        val lon0 = corners.sumOf { it.longitude } / corners.size
        val k = cos(Math.toRadians(lat0))
        return corners.map { c ->
            val dLon = ((c.longitude - lon0 + 540) % 360) - 180
            Math.toRadians(dLon) * EARTH_M * k to Math.toRadians(c.latitude - lat0) * EARTH_M
        }
    }

    /** F9: the area in square metres. */
    fun areaM2(corners: List<Corner>): Double {
        if (corners.size < 3) return 0.0
        val xy = flat(corners)
        return abs(xy.indices.sumOf { i -> val (x1, y1) = xy[i]; val (x2, y2) = xy[(i + 1) % xy.size]; x1 * y2 - x2 * y1 }) / 2
    }

    /** F9: the area in words, as the map's line says it: "About 850 m²" or "About 2.4 hectares". */
    fun areaWords(m2: Double): String =
        "About " + if (m2 < 10_000) "${m2.toLong()} m²" else BigDecimal(m2 / 10_000).setScale(1, RoundingMode.HALF_UP).toPlainString() + " hectares"

    private fun orient(a: Pair<Double, Double>, b: Pair<Double, Double>, c: Pair<Double, Double>): Int {
        val v = (b.first - a.first) * (c.second - a.second) - (b.second - a.second) * (c.first - a.first)
        return if (abs(v) < 1e-9) 0 else if (v > 0) 1 else -1
    }

    private fun onSegment(a: Pair<Double, Double>, b: Pair<Double, Double>, c: Pair<Double, Double>) =
        minOf(a.first, b.first) - 1e-9 <= c.first && c.first <= maxOf(a.first, b.first) + 1e-9 &&
            minOf(a.second, b.second) - 1e-9 <= c.second && c.second <= maxOf(a.second, b.second) + 1e-9

    private fun cross(p1: Pair<Double, Double>, p2: Pair<Double, Double>, q1: Pair<Double, Double>, q2: Pair<Double, Double>): Boolean {
        val o1 = orient(p1, p2, q1)
        val o2 = orient(p1, p2, q2)
        val o3 = orient(q1, q2, p1)
        val o4 = orient(q1, q2, p2)
        if (o1 != o2 && o3 != o4) return true
        return (o1 == 0 && onSegment(p1, p2, q1)) || (o2 == 0 && onSegment(p1, p2, q2)) ||
            (o3 == 0 && onSegment(q1, q2, p1)) || (o4 == 0 && onSegment(q1, q2, p2))
    }

    /** F5: two sides of the closed shape that are not neighbours touch or cross (the server's `self_intersects`). */
    fun crosses(corners: List<Corner>): Boolean {
        val xy = flat(corners)
        val n = xy.size
        for (i in 0 until n) for (j in i + 1 until n) {
            if (j == i + 1 || (i == 0 && j == n - 1)) continue
            if (cross(xy[i], xy[(i + 1) % n], xy[j], xy[(j + 1) % n])) return true
        }
        return false
    }

    /**
     * F19: the extra-room band around the shape for the map: each corner moved [metres] away from the shape's middle.
     * ponytail: not a true offset line (a long thin shape gets an uneven band); it only shows the room on the map.
     */
    fun grown(corners: List<Corner>, metres: Double): List<Corner> {
        if (corners.size < 3) return corners
        val lat0 = corners.sumOf { it.latitude } / corners.size
        val lon0 = corners.sumOf { it.longitude } / corners.size
        val k = cos(Math.toRadians(lat0))
        return corners.map { c ->
            val dx = (c.longitude - lon0) * k
            val dy = c.latitude - lat0
            val d = kotlin.math.sqrt(dx * dx + dy * dy)
            if (d == 0.0) c else {
                val add = Math.toDegrees(metres / EARTH_M)
                Corner(c.latitude + dy / d * add, c.longitude + dx / d * add / k)
            }
        }
    }

    /** A circle of [metres] around [at], as [n] corners. */
    fun circle(at: Corner, metres: Double, n: Int = 64): List<Corner> = (0 until n).map { i ->
        val turn = 2 * Math.PI * i / n
        val reach = Math.toDegrees(metres / EARTH_M)
        Corner(at.latitude + reach * cos(turn), at.longitude + reach * kotlin.math.sin(turn) / cos(Math.toRadians(at.latitude)))
    }

    /** The corners as the server keeps them: a corner repeated in place, and a last corner on the first, left out. */
    fun kept(corners: List<Corner>): List<Corner> {
        val out = mutableListOf<Corner>()
        for (c in corners) if (out.isEmpty() || !same(out.last(), c)) out += c
        if (out.size > 1 && same(out.first(), out.last())) out.removeAt(out.lastIndex)
        return out
    }

    private fun same(a: Corner, b: Corner) = abs(a.latitude - b.latitude) <= 1e-7 && abs(a.longitude - b.longitude) <= 1e-7

    enum class Wrong { FEW, MANY, CROSSING, SMALL, LARGE }

    /** F4-F7, F16: the first check of the shape that fails; null when the server would take it. */
    fun wrong(corners: List<Corner>, limits: Limits): Wrong? {
        val shape = kept(corners)
        return when {
            shape.size < 3 -> Wrong.FEW
            shape.size > limits.maxPoints -> Wrong.MANY
            crosses(shape) -> Wrong.CROSSING
            areaM2(shape) < limits.minAreaM2 -> Wrong.SMALL
            areaM2(shape) > limits.maxAreaM2 -> Wrong.LARGE
            else -> null
        }
    }

    /** [wrong] in words. [drawn]: on the map, not walked. */
    fun problem(corners: List<Corner>, limits: Limits, drawn: Boolean = false): String? = when (wrong(corners, limits)) {
        null -> null
        Wrong.FEW -> TOO_FEW
        Wrong.MANY -> tooMany(limits.maxPoints)
        Wrong.CROSSING -> CROSSES
        Wrong.SMALL -> TOO_SMALL
        Wrong.LARGE -> if (drawn) drawnTooLarge(limits.maxAreaM2) else TOO_LARGE
    }
}

/** P379: one building of the site's map: its outer edge [outline] as the file gives it, and the open [yards] inside. */
class Building(val outline: List<FenceShape.Corner>, val yards: List<List<FenceShape.Corner>> = emptyList()) {
    /** F25: the outer edge as the fence's corners, the closing one not twice. */
    val corners: List<FenceShape.Corner> get() = FenceShape.kept(outline.map { DrawnFence.corner(it.latitude, it.longitude) })

    // The box around it: a file holds thousands, and each is looked at whenever the map moves. Without a place it is near nothing.
    private val south = outline.minOfOrNull { it.latitude } ?: Double.NaN
    private val north = outline.maxOfOrNull { it.latitude } ?: Double.NaN
    private val west = outline.minOfOrNull { it.longitude } ?: Double.NaN
    private val east = outline.maxOfOrNull { it.longitude } ?: Double.NaN

    /** F24: metres from [at] to the nearest edge; 0 on the building itself. */
    private fun metresFrom(at: FenceShape.Corner): Double {
        val outer = ring(outline, at)
        val inner = yards.map { ring(it, at) }
        return if (outer.second && inner.none { it.second }) 0.0 else (inner + outer).minOf { it.first }
    }

    companion object {
        /** F24: this far from its edge a building still counts as at the cross. */
        const val AT_CROSS_M = 10.0

        /** F24: with the cross beside them, two that differ by less are equally near (our own number; to be tried on a phone). */
        const val SAME_M = 1.0

        /** F24: the building at the cross [at]; none: empty; several: equally near, or one drawn over the other. */
        fun near(all: List<Building>, at: FenceShape.Corner): List<Building> {
            val up = Math.toDegrees((AT_CROSS_M + 1) / FenceShape.EARTH_M)
            val aside = up / cos(Math.toRadians(at.latitude))
            val found = all.filter { at.latitude in it.south - up..it.north + up && at.longitude in it.west - aside..it.east + aside }
                .map { it to it.metresFrom(at) }.filter { it.second <= AT_CROSS_M }
            val nearest = found.minOfOrNull { it.second } ?: return emptyList()
            // On one building it is that one, however near the next wall is; both only where one is drawn over the other.
            return found.filter { if (nearest == 0.0) it.second == 0.0 else it.second - nearest < SAME_M }.map { it.first }
        }

        /** Metres from [at] to the line of the ring [corners], and whether [at] is inside it; on a flat map around [at]. */
        private fun ring(corners: List<FenceShape.Corner>, at: FenceShape.Corner): Pair<Double, Boolean> {
            val up = Math.toRadians(1.0) * FenceShape.EARTH_M
            val aside = up * cos(Math.toRadians(at.latitude))
            var metres = Double.MAX_VALUE
            var inside = false
            for (i in corners.indices) {
                val next = corners[(i + 1) % corners.size]
                val x = (corners[i].longitude - at.longitude) * aside
                val y = (corners[i].latitude - at.latitude) * up
                val dx = (next.longitude - at.longitude) * aside - x
                val dy = (next.latitude - at.latitude) * up - y
                val length = dx * dx + dy * dy
                val along = if (length == 0.0) 0.0 else (-(x * dx + y * dy) / length).coerceIn(0.0, 1.0)
                metres = minOf(metres, kotlin.math.hypot(x + along * dx, y + along * dy))
                if ((y > 0) != (y + dy > 0) && x - y * dx / dy > 0) inside = !inside
            }
            return metres to inside
        }
    }
}

/** One drawing on the map: its corners, closed or not, and what undo goes back to. Changes give a new drawing. */
data class Drawing(val corners: List<FenceShape.Corner> = emptyList(), val closed: Boolean = false, private val before: Drawing? = null) {
    /**
     * F1, F7: a tap adds a corner at its place; nothing once closed. One corner past the limit is taken, so that the shape's
     * problem says it ([FenceShape.tooMany]) and Undo leads back; never a second.
     */
    fun add(latitude: Double, longitude: Double, limits: FenceShape.Limits): Drawing =
        if (closed || corners.size > limits.maxPoints || !latitude.isFinite() || !longitude.isFinite()) this
        else Drawing(corners + DrawnFence.corner(latitude, longitude), false, this)

    /** F2: corner [index] moved to a new place; nothing once closed. */
    fun move(index: Int, latitude: Double, longitude: Double): Drawing =
        if (closed || index !in corners.indices || !latitude.isFinite() || !longitude.isFinite()) this
        else Drawing(corners.toMutableList().also { it[index] = DrawnFence.corner(latitude, longitude) }, false, this)

    /** F2: corner [index] taken away; nothing once closed. */
    fun remove(index: Int): Drawing =
        if (closed || index !in corners.indices) this else Drawing(corners.filterIndexed { i, _ -> i != index }, false, this)

    /** All corners taken away (undo brings them back). */
    fun clear(): Drawing = if (corners.isEmpty()) this else Drawing(emptyList(), false, this)

    /** F26: the corners of [building] instead of all there are; nothing once closed. */
    fun follow(building: Building): Drawing = if (closed) this else Drawing(building.corners, false, this)

    /** F3: back to the drawing before the last change; a closed shape with nothing before it (kept on the phone, then refused) opens again. */
    fun undo(): Drawing = before ?: if (closed) Drawing(corners) else this

    val canUndo: Boolean get() = before != null

    /** F4-F8: closed when the shape is good; otherwise the same drawing and the problem in words. */
    fun close(limits: FenceShape.Limits): Pair<Drawing, String?> =
        FenceShape.problem(corners, limits, drawn = true)?.let { this to it } ?: (Drawing(FenceShape.kept(corners), true, this) to null)

    val areaM2: Double get() = FenceShape.areaM2(FenceShape.kept(corners))
}

/** A point on the screen, in pixels from the map's top left corner. */
data class Spot(val x: Float, val y: Float) {
    fun to(other: Spot): Float = kotlin.math.hypot(x - other.x, y - other.y)
}

/** A part of the screen, in pixels as [Spot]. */
data class Area(val left: Float, val top: Float, val right: Float, val bottom: Float) {
    operator fun contains(spot: Spot): Boolean = spot.x in left..right && spot.y in top..bottom
}

/**
 * F23: one finger on the map, from coming down to what it means. The map engine tells a tap about 300 ms late, and by then the
 * map may have moved under it: the place and the corner are the ones where the finger came down. [reach]: a corner's touch box to each side.
 */
class MapTouch(private val reach: Float) {
    /** What the page then does. */
    sealed interface Act {
        data object Nothing : Act
        data object Flatten : Act
        data class Add(val place: FenceShape.Corner) : Act
        data class Pick(val corner: Int) : Act
        data class Drop(val corner: Int) : Act
    }

    private var start = Spot(0f, 0f)
    private var tapped: Act = Act.Nothing
    private var corner: Int? = null
    private var held = false
    private var dragged = false

    /**
     * The finger came down at [finger], on [place]. True: it holds a corner and the map does not get the touch. Not the corner
     * under the cross in the [middle], and none while one is [picked]: there a person starts to move the map.
     */
    fun down(finger: Spot, place: FenceShape.Corner, flat: Boolean, corners: List<Spot>, picked: Int?, middle: Spot): Boolean {
        start = finger
        dragged = false
        corner = corners.indices.minByOrNull { corners[it].to(finger) }?.takeIf { flat && corners[it].to(finger) <= reach }
        held = picked == null && corner?.let { corners[it].to(middle) > reach } == true
        // A held corner's finger is not the engine's: a tap told late now is the one before it.
        if (!held) tapped = if (!flat) Act.Flatten else corner?.let { Act.Pick(it) } ?: Act.Add(place)
        return held
    }

    fun move(finger: Spot) {
        if (finger.to(start) > reach / 3) dragged = true
    }

    /** The finger let go of a held corner: nothing moves when the map was tilted meanwhile, or outside the map in view ([seen]). */
    fun up(flat: Boolean, seen: Boolean): Act {
        val at = corner
        if (!held || at == null) return Act.Nothing
        held = false
        return if (!flat) Act.Nothing else if (!dragged) Act.Pick(at) else if (seen) Act.Drop(at) else Act.Nothing
    }

    fun cancel() {
        held = false
    }

    val holds: Boolean get() = held

    /**
     * Another finger came down: from now until all are up and a new one comes down nothing is added, picked or moved, whichever
     * finger is lifted first. True: a corner was held, so the map does not know the first finger yet.
     */
    fun second(): Boolean = held.also {
        held = false
        tapped = Act.Nothing
    }

    /** The engine's late word that it was a tap: the last finger down that held no corner. */
    fun tap(): Act = tapped
}

object DrawnFence {
    /** P298: a drawn zone proposed in one signed call, kept once per `request_id`. */
    const val PROPOSE = "erpnext_drive_integrations.custom_hr.site_zones.propose_drawn"

    const val NOT_SET_UP = "The map is not set up on this phone yet. Walk the edge instead."
    const val NOT_ON_SERVER = "The company system cannot take a fence drawn on the map yet. Walk the edge instead."
    const val DRAWN_UNCONFIRMED = "Drawn on the map, not yet confirmed on site"
    const val DRAWN_CONFIRMED = "Fence confirmed on site"
    const val DRAWN_NOT_COUNTING = "Drawn on the map, not yet confirmed on site. It counts for attendance only after the person who drew it, or the project manager, checks in inside it."
    /** M1: the open app's waiting line while a signed fence waits to be sent. */
    const val WAITING = "A fence is waiting to be sent."

    /** M3: on the approve step of a drawn zone. */
    const val APPROVE_DRAWN = "Drawn on the map, not walked. Check that its area is right for the work place. It counts only after someone also confirms it on site."

    /** A20: a refusal this app has no own words for. */
    const val REFUSED = "The company system did not take the fence. Nothing was saved. Try again later, or ask the admin."

    const val SAVED_NOT_KNOWN = "The app cannot tell whether the fence was saved. Look at the site's zones before drawing it again."

    /** F1: a place on the map as a corner, to 7 decimals (the server keeps 8). */
    fun corner(latitude: Double, longitude: Double) = FenceShape.Corner(round7(latitude), round7(longitude))

    private fun round7(value: Double): Double = BigDecimal(value.toString()).setScale(7, RoundingMode.HALF_UP).toDouble()

    /** F10: `bootstrap`'s `drawn_zones` (plain values): the limits, or null (the server takes no drawn fence). */
    fun limits(capability: Any?): FenceShape.Limits? {
        val map = capability as? Map<*, *> ?: return null
        fun number(key: String): BigDecimal? = map[key]?.toString()?.trim()?.toBigDecimalOrNull()?.takeIf { it.signum() > 0 }
        val min = number("min_area_m2") ?: return null
        val max = number("max_area_m2")?.takeIf { it > min } ?: return null
        val points = number("max_points")?.toInt()?.takeIf { it >= 3 } ?: return null
        return FenceShape.Limits(min.toDouble(), max.toDouble(), points, number("margin_m")?.toDouble())
    }

    // ---- F17-F19: the site's own map (P298) and what is said around the drawing.

    /** P298: the site map's read (GET, `site`); its answer's `map` is null until the site has one. */
    const val SITE_MAP = "erpnext_drive_integrations.custom_hr.site_map.site_map"

    const val MAP_NOT_READY = "The site map is not ready yet. Walk the edge instead."
    const val CONFIRM_ON_SITE = "Counts after approval and one check-in inside by you or the project manager."
    const val ROUGH_OFF = "Can be 10–20 m off."
    const val ROUGH = "$ROUGH_OFF Leave extra room."

    // ---- F24-F26: "Use this building" (P379); the sentences word for word as agreed (owner, 24 December 2026, #225, 8029565549, 8030625296; the short ones 28 December 2026, 8145928105).

    const val USE_BUILDING = "Use this building"
    const val USE_HOW = "Or put the cross on a building."
    const val USE_YARD = "Inner yard included."
    const val USE_REPLACE = "Replace my corners"
    const val USE_KEEP = "Keep my corners"
    const val USE_ALREADY = "The fence already follows this building."
    const val USE_NONE = "No building here. Move the cross or tap the corners."
    const val USE_SEVERAL = "Two buildings here. Move the cross closer to one."
    const val USE_SMALL = "This building is too small for a fence. Nothing was changed. Draw the fence around the whole place."
    const val USE_DAMAGED = "The outline of this building cannot be used. Nothing was changed. Tap the corners yourself."
    const val USE_FLAT_NOW = "The map is flat now. Tap Use this building again."

    fun useFollows(corners: Int) = "$corners corners set. Check them."
    fun useQuestion(corners: Int) = "Replace your $corners ${if (corners == 1) "corner" else "corners"}?"
    fun useLarge(limitM2: Double) = "This building is larger than ${FenceShape.hectares(limitM2)}, the most that may be drawn on the map. Nothing was changed."
    fun useMany(limit: Int) = "This building has more than $limit corners, so it cannot be used. Nothing was changed. Tap the corners yourself."

    /** F25: why the tap changes nothing, in words, [near] being what is at the cross; null: its one building can be the fence. */
    fun noUse(near: List<Building>, drawing: Drawing, limits: FenceShape.Limits): String? {
        val corners = (near.singleOrNull() ?: return if (near.isEmpty()) USE_NONE else USE_SEVERAL).corners
        if (corners.isNotEmpty() && corners == drawing.corners) return USE_ALREADY
        return when (FenceShape.wrong(corners, limits)) {
            null -> null
            FenceShape.Wrong.FEW, FenceShape.Wrong.CROSSING -> USE_DAMAGED
            FenceShape.Wrong.MANY -> useMany(limits.maxPoints)
            FenceShape.Wrong.SMALL -> USE_SMALL
            FenceShape.Wrong.LARGE -> useLarge(limits.maxAreaM2)
        }
    }

    /** The largest site map the phone takes (a site's file is a few MB). */
    const val MAP_MAX_BYTES = 64L * 1024 * 1024

    /** F17: one site's map file: where to fetch it (a server call and its arguments), its version and area, its credit. */
    data class SiteMap(
        val method: String,
        val args: Map<String, String>,
        val version: String,
        val south: Double,
        val west: Double,
        val north: Double,
        val east: Double,
        val sizeBytes: Long,
        val sha256: String,
        val credit: String,
        /** M2: "Photo from 30-Nov-26" (`scene_date`, else `made_at`); null when the server sends no date. */
        val photoDay: java.time.LocalDate? = null,
    )

    /** F17: the read's `map` (the nested object); null: not ready, or anything missing or damaged. */
    fun siteMap(map: Any?): SiteMap? {
        val fields = (map as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
        fun text(key: String) = fields[key]?.toString()?.trim()?.takeIf { it.isNotEmpty() && it != "null" }
        val url = text("url") ?: return null
        val path = url.substringBefore('?')
        if (!path.startsWith("/api/method/")) return null
        val method = path.removePrefix("/api/method/").takeIf { Regex("[A-Za-z0-9_.]{1,200}").matches(it) } ?: return null
        val args = mutableMapOf<String, String>()
        for (pair in url.substringAfter('?', "").split('&').filter { it.isNotEmpty() }) {
            try {
                args[java.net.URLDecoder.decode(pair.substringBefore('='), "UTF-8")] = java.net.URLDecoder.decode(pair.substringAfter('=', ""), "UTF-8")
            } catch (e: IllegalArgumentException) {
                return null
            }
        }
        val version = text("version")?.takeIf { it.length <= 100 } ?: return null
        // The server's order, as PMTiles and MapLibre: west, south, east, north.
        val box = (fields["bounds"] as? List<*>)?.map { it?.toString()?.toDoubleOrNull() ?: return null }?.takeIf { it.size == 4 } ?: return null
        val (west, south, east, north) = box
        if (!(south in -90.0..90.0 && north in -90.0..90.0 && south < north && west in -180.0..180.0 && east in -180.0..180.0 && west < east)) return null
        val size = text("size_bytes")?.toBigDecimalOrNull()?.toLong()?.takeIf { it in 1..MAP_MAX_BYTES } ?: return null
        val sha = text("sha256")?.lowercase()?.takeIf { Regex("[0-9a-f]{64}").matches(it) } ?: return null
        val day = text("scene_date") ?: text("made_at")
        return SiteMap(method, args, version, south, west, north, east, size, sha, credit(text("credit"), day), Attendance.time(day)?.toLocalDate() ?: Attendance.day(day))
    }

    /** F18: the picture's credit, as the Copernicus licence asks; [day] the picture's date (or the map's). */
    fun credit(server: String?, day: String?): String = server?.trim()?.takeIf { it.isNotEmpty() }
        ?: ("Contains modified Copernicus Sentinel data" + (day?.trim()?.take(4)?.takeIf { y -> y.length == 4 && y.all(Char::isDigit) }?.let { " $it" } ?: ""))

    /**
     * F18 (owner, 24 December 2026, #225): what always stands on the map: the Sentinel sentence out of the credit itself, with
     * its year; the whole [credit] stands under "Map data". A credit without that sentence is shown whole.
     */
    fun shortCredit(credit: String): String = Regex("Contains modified Copernicus Sentinel data \\d{4}").find(credit)?.value ?: credit

    /** F19: the check-in margin around a drawn fence, in words; null when the server does not say. */
    fun marginWords(limits: FenceShape.Limits): String? =
        limits.marginM?.let { "Check-ins up to ${it.toInt()} m outside the line still count as inside." }

    /** F20: past this the phone does not know its place well enough for a dot (a fix without an accuracy reads as 100 km). */
    private const val HERE_ROUGH_M = 1_000.0

    /** F20: past this the line asks to go outside. For this hint only: the ring shows how exact the place is, the server judges it. */
    private const val HERE_WEAK_M = 50.0

    const val HERE_NOT_ALLOWED = "Allow it for this app in the phone's settings."
    const val HERE_ROUGH_ONLY = "The app may read only an approximate place. Allow the precise location for this app in the phone's settings."
    const val HERE_GO_OUTSIDE = "Go outside or near a window."
    const val HERE_OFF_MAP = "You are outside this map."

    /** F20: the fix the map shows as the phone's place: never a made-up one, never one without a useful accuracy. */
    fun here(place: PlaceRead?): PlaceRead.Fix? = (place as? PlaceRead.Fix)?.takeIf { !it.mock && it.accuracyM <= HERE_ROUGH_M }

    fun onMap(map: SiteMap, at: FenceShape.Corner?): Boolean = at != null && at.latitude in map.south..map.north && at.longitude in map.west..map.east

    /** F22: the site's saved point; [radiusM] null when it has none. */
    data class SavedPoint(val at: FenceShape.Corner, val radiusM: Double?)

    /** F22: [site]'s saved point in the start answer's `check_in_sites`; null when it is not there or was never set (0, 0). */
    fun saved(bootstrap: Map<String, Any?>, site: String): SavedPoint? {
        val fence = Attendance.checkInSites(bootstrap)?.firstOrNull { it.name == site }?.fence ?: return null
        val at = FenceShape.Corner(fence.latitude ?: return null, fence.longitude ?: return null)
        if (at.latitude !in -90.0..90.0 || at.longitude !in -180.0..180.0 || (at.latitude == 0.0 && at.longitude == 0.0)) return null
        return SavedPoint(at, fence.radiusM?.takeIf { it > 0 && it <= SAVED_MAX_M })
    }

    /** F22: a larger radius would not be seen on a site's map (a few km across). */
    private const val SAVED_MAX_M = 100_000.0

    fun savedLine(saved: SavedPoint): String =
        "The pin is the site's saved point." + saved.radiusM?.let { " The dotted circle is its radius, ${Math.round(it)} m." }.orEmpty()

    /** F21: where the map opens: the phone's place when it lies on the map, else the site's saved point, else the middle of the map. */
    fun opensAt(map: SiteMap, here: PlaceRead.Fix?, saved: SavedPoint?): FenceShape.Corner =
        listOf(here?.let { FenceShape.Corner(it.latitude, it.longitude) }, saved?.at).firstOrNull { onMap(map, it) }
            ?: FenceShape.Corner((map.south + map.north) / 2, (map.west + map.east) / 2)

    /** F20: the one line about the phone's place, or null when the dot says it all; [asked]: "Where am I" was tapped; [roughOnly]: the approximate place is allowed. */
    fun hereLine(map: SiteMap, place: PlaceRead?, asked: Boolean, roughOnly: Boolean = false): String? = when (place) {
        null -> Recovery.FINDING.takeIf { asked }
        is PlaceRead.Missing -> when (place.why) {
            NoPlace.LOCATION_OFF -> place.why.line + " " + Recovery.placeWaiting(PlaceNext.SOON, place)
            NoPlace.PERMISSION_REFUSED -> if (roughOnly) HERE_ROUGH_ONLY else place.why.line + " " + HERE_NOT_ALLOWED
            else -> place.why.line
        }
        is PlaceRead.Fix -> when {
            place.mock -> BoundaryWalk.MADE_UP
            here(place) == null -> NoPlace.NO_FIX.line
            place.accuracyM > HERE_WEAK_M -> "Location not exact enough (about ${Math.round(place.accuracyM)} m). " + HERE_GO_OUTSIDE
            asked && !onMap(map, FenceShape.Corner(place.latitude, place.longitude)) -> HERE_OFF_MAP
            else -> null
        }
    }

    private fun num(value: Double): String = BigDecimal(value.toString()).stripTrailingZeros().toPlainString()

    /**
     * F11: `signed`: base64url without padding of the UTF-8 JSON `{user, site, request_id, label, source: "drawn", points:
     * [[seq, latitude, longitude], ...], drawn_at}`, seq 1..n in drawing order. [drawing] is the one ID of this
     * proposal (the server keeps it once, so the same proposal sent again is never a second zone). With [approval] (Z14,
     * signed under its own first line) the fields of the zone's approval follow; its name is [label].
     */
    fun signed(user: String, site: String, drawing: String, label: String, corners: List<FenceShape.Corner>, drawnAt: String, approval: ZoneApproval? = null): String {
        val rows = corners.mapIndexed { i, c -> listOf(i + 1, c.latitude, c.longitude) }
        val json = Attendance.json(mapOf("user" to user, "site" to site, "request_id" to drawing, "label" to label, "source" to "drawn", "points" to rows, "drawn_at" to drawnAt) + approval?.fields.orEmpty())
        return java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(json.toByteArray(Charsets.UTF_8))
    }

    /** F12: the proposal's arguments (the server's names); the reason is signed only in an approval (Z14). */
    fun proposeArgs(site: String, label: String, drawing: String, corners: List<FenceShape.Corner>, signed: String, signature: String, reason: String): Map<String, String?> =
        mapOf(
            "site" to site, "label" to label, "request_id" to drawing,
            "points" to corners.joinToString(",", "[", "]") { "{\"latitude\":${num(it.latitude)},\"longitude\":${num(it.longitude)}}" },
            "signed" to signed, "signature" to signature,
        ) + Zones.reasonField(reason)

    /** What one answer to the proposal means (F13, F14). */
    sealed interface Sent {
        /** [confirm]: [CONFIRM_ON_SITE] is said too, unless the server says that the zone counts already or needs no check on site. */
        data class Done(val sentence: String, val confirm: Boolean = true) : Sent

        data class Refused(val sentence: String) : Sent

        /** No answer, a server failure or `busy`: the same proposal goes again by itself. */
        data object Again : Sent
    }

    fun afterPropose(reply: Reply): Sent = when {
        // The Opus review of fd78b039 (2): an unsafe connection or the server still on the first call keeps the signed
        // fence and sends it again by itself (as BackgroundSend keeps Unsafe); never a refusal that drops it.
        reply is Reply.Unsafe || reply is Reply.NoConnection -> Sent.Again
        reply is Reply.Answer && (reply.status in 500..599 || reply.fields["code"] in setOf("busy", "in_progress")) -> Sent.Again
        // The Opus review of 6e5997a0 (3), as Outbox OB10/OB11: too many calls, a timeout, a 409 without the server's code
        // and a 404 outside Frappe's own frame (a gateway during a deploy) are passing: sent again by itself.
        reply is Reply.Answer && (reply.status == 429 || reply.status == 408 || (reply.status == 409 && reply.fields["code"] == null) ||
            (reply.status == 404 && !reply.frappe)) -> Sent.Again
        reply is Reply.Answer && reply.status in 200..299 && reply.fields["ok"] != "false" ->
            Sent.Done(Zones.approveIt(reply.fields["status"], reply.fields["may_decide"]) ?: Zones.answered(reply.fields) ?: Zones.ANSWER_UNREADABLE,
                confirm = reply.fields["counts"] != "true" && reply.fields["needs_site_confirm"] != "false")
        // F6: the limit may be lower than when the page opened: the server's own number. Without it, the general refusal.
        reply is Reply.Answer && reply.fields["code"] == "area_too_large" ->
            Sent.Refused(reply.fields["max_area_m2"]?.toDoubleOrNull()?.takeIf { it.isFinite() && it > 0 }?.let(FenceShape::drawnTooLarge) ?: REFUSED)
        reply is Reply.Answer -> Sent.Refused(refusal(reply.fields["code"]))
        else -> Sent.Refused(REFUSED)
    }

    /** A refusal of the drawn fence in words: the shape's codes as the phone says them, then the walk's and the zones'. */
    fun refusal(code: String?): String = when (code) {
        "too_few_points" -> FenceShape.TOO_FEW
        "boundary_crosses" -> FenceShape.CROSSES
        "area_too_small" -> FenceShape.TOO_SMALL
        "too_many_points" -> "The fence has more corners than a fence may have. Remove some corners."
        "site_unknown" -> "This site is not known. Go back and open the site list again."
        "request_id_mismatch" -> "This fence was already sent with other corners. Look at the site's zones before drawing it again."
        "request_id_needed" -> "This app is too old to send a drawn fence. Update the app."
        "point_invalid", "points_invalid" -> "A corner could not be read. Tap Change shape, then save it again."
        "not_allowed" -> "Only the admin, or someone the admin invited, may draw a zone of this site."
        "token_invalid", "token_not_yours", "token_expired" -> "This invitation cannot be used. Ask the admin for a new one."
        // The walk's words that name a walk, said for a drawn fence.
        "signature_needed", "signature_invalid", "signature_mismatch" -> "The fence's signature was not accepted. Tap Change shape, then save it again."
        "signature_unavailable" -> "This phone's key is not set up on the company system for signing fences. Ask the admin."
        "token_cancelled" -> "The admin cancelled this invitation, so the fence cannot be saved."
        "token_used" -> "This invitation has already been used. Ask the admin for a new one if more is needed."
        else -> BoundaryWalk.sentence(code).takeIf { it != BoundaryWalk.REFUSED } ?: REFUSED
    }

    /**
     * F15: a zone's on-site line. [confirmed] null: the server does not say (nothing shown); [notCounting]: the server
     * says the zone does not count for attendance until confirmed on site.
     */
    fun onSite(source: String?, confirmed: Boolean?, notCounting: Boolean = false): Pair<Boolean, String>? = when {
        source != "drawn" || confirmed == null -> null
        confirmed -> true to DRAWN_CONFIRMED
        notCounting -> false to DRAWN_NOT_COUNTING
        else -> false to DRAWN_UNCONFIRMED
    }

    /** F15: [onSite] from a zone row as the server sends it (`source`, `site_confirmed`, `needs_site_confirm`; P298). */
    fun onSite(row: Map<*, *>): Pair<Boolean, String>? {
        fun yes(key: String) = row[key].let { it == true || it == "true" || it == 1 || it == "1" }
        val confirmed = if (row.containsKey("site_confirmed") && row["site_confirmed"] != null) yes("site_confirmed") else null
        return onSite(row["source"] as? String, confirmed, yes("needs_site_confirm"))
    }
}
