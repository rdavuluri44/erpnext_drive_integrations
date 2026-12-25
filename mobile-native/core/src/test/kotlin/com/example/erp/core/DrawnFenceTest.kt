package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in DrawnFence.kt (F1-F16); made-up places only. */
class DrawnFenceTest {
    private val limits = FenceShape.DEFAULT_LIMITS
    private val lat = 12.97
    private val lon = 77.59

    /** A square of about 108 m by 111 m, corners in order. */
    private fun square(size: Double = 0.001) = Drawing()
        .add(lat, lon, limits).add(lat, lon + size, limits).add(lat + size, lon + size, limits).add(lat + size, lon, limits)

    @Test
    fun f1ATapAddsACornerAtItsPlace() {
        val d = Drawing().add(12.123456789, 77.987654321, limits)
        assertEquals(listOf(FenceShape.Corner(12.1234568, 77.9876543)), d.corners)
        assertEquals(2, d.add(1.0, 2.0, limits).corners.size)
        assertSame("a place that is not a number adds nothing", d, d.add(Double.NaN, 1.0, limits))
    }

    @Test
    fun f2AMovedCornerAlone() {
        val d = square().move(1, lat + 0.0002, lon + 0.0011)
        assertEquals(FenceShape.Corner(lat + 0.0002, lon + 0.0011), d.corners[1])
        assertEquals(square().corners.filterIndexed { i, _ -> i != 1 }, d.corners.filterIndexed { i, _ -> i != 1 })
        val s = square()
        assertSame("no such corner", s, s.move(9, 1.0, 1.0))
    }

    @Test
    fun f2aACornerTakenAwayAndAllCleared() {
        val d = square().remove(1)
        assertEquals(3, d.corners.size)
        assertEquals(square().corners[2], d.corners[1])
        assertEquals(4, d.undo().corners.size)
        assertTrue(square().clear().corners.isEmpty())
        assertEquals(4, square().clear().undo().corners.size)
    }

    @Test
    fun f19aTheMarginBand() {
        val ring = FenceShape.grown(square().corners, 40.0)
        assertTrue("larger", FenceShape.areaM2(ring) > square().areaM2)
        val moved = BoundaryWalk.metres(BoundaryWalk.Point(square().corners[0].latitude, square().corners[0].longitude, 1.0, ""), BoundaryWalk.Point(ring[0].latitude, ring[0].longitude, 1.0, ""))
        assertEquals(40.0, moved, 0.5)
    }

    @Test
    fun f3UndoGoesBackOneChange() {
        val three = Drawing().add(lat, lon, limits).add(lat, lon + 0.001, limits).add(lat + 0.001, lon, limits)
        assertEquals(2, three.undo().corners.size)
        assertEquals(three.corners, three.move(0, 1.0, 1.0).undo().corners)
        val (closed, problem) = square().close(limits)
        assertNull(problem)
        assertFalse("undo opens a closed fence again", closed.undo().closed)
        assertEquals("also one kept on the phone, with nothing before it", Drawing(closed.corners), Drawing(closed.corners, closed = true).undo())
        assertFalse(Drawing().canUndo)
    }

    @Test
    fun f4FewerThanThreeCorners() {
        val two = Drawing().add(lat, lon, limits).add(lat, lon + 0.001, limits)
        val (d, problem) = two.close(limits)
        assertEquals(FenceShape.TOO_FEW, problem)
        assertFalse(d.closed)
        assertEquals("a corner repeated in place counts once", FenceShape.TOO_FEW, two.add(lat, lon + 0.001, limits).close(limits).second)
    }

    @Test
    fun f5CrossingSides() {
        val bowtie = Drawing().add(lat, lon, limits).add(lat + 0.001, lon + 0.001, limits).add(lat, lon + 0.001, limits).add(lat + 0.001, lon, limits)
        val (d, problem) = bowtie.close(limits)
        assertEquals(FenceShape.CROSSES, problem)
        assertFalse(d.closed)
        assertFalse(FenceShape.crosses(square().corners))
    }

    @Test
    fun f6AreaOutsideTheLimits() {
        assertEquals(FenceShape.TOO_SMALL, square(0.00005).close(limits).second)
        val large = limits.copy(maxAreaM2 = 200_000.0)
        val words = "This drawing is larger than 20 hectares, the most that may be drawn on the map. Draw a smaller one, or walk the edge instead."
        assertEquals(words, square(0.1).close(large).second)
        assertEquals("a walked fence keeps its words", FenceShape.TOO_LARGE, FenceShape.problem(square(0.1).corners, large))
        // From the server, with its own number (the limit was lowered while the page was open); without one, no number is made up.
        fun answered(limit: String?) = DrawnFence.afterPropose(Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "area_too_large", "max_area_m2" to limit)))
        assertEquals(DrawnFence.Sent.Refused(words), answered("200000.0"))
        assertEquals(DrawnFence.Sent.Refused(FenceShape.drawnTooLarge(15_000.0)), answered("15000"))
        for (bad in listOf(null, "", "x", "0", "NaN")) assertEquals(bad, DrawnFence.Sent.Refused(DrawnFence.REFUSED), answered(bad))
        assertFalse(square(0.00005).close(limits).first.closed)
    }

    /** The server's own `hectares` is run on this list too (tests/test_site_zones.py). */
    @Test
    fun f6TheLimitInHectares() {
        for ((m2, words) in listOf(
            200_000.0 to "20 hectares",
            15_000.0 to "1.5 hectares",
            10_000.0 to "1 hectare",
            10_099.0 to "1 hectare",
            12_345.0 to "1.23 hectares",
            19_999.0 to "1.99 hectares",
            1_000_000.0 to "100 hectares",
            500_000_000.0 to "50,000 hectares",
        )) assertEquals(words, FenceShape.hectares(m2))
    }

    @Test
    fun f7MoreCornersThanAllowed() {
        val small = limits.copy(maxPoints = 3)
        val three = Drawing().add(lat, lon, small).add(lat, lon + 0.001, small).add(lat + 0.001, lon, small)
        // The one past the limit is taken, so that the page can say the limit; Undo leads back, and there is never a second.
        val four = three.add(lat + 0.001, lon + 0.001, small)
        assertEquals(FenceShape.tooMany(3), four.close(small).second)
        assertSame("no fifth corner", four, four.add(lat + 0.002, lon + 0.002, small))
        assertNull(four.undo().close(small).second)
        assertEquals(FenceShape.tooMany(3), FenceShape.problem(square().corners, small))
    }

    @Test
    fun f8AClosedFenceStaysAsItIs() {
        val (closed, problem) = square().close(limits)
        assertNull(problem)
        assertTrue(closed.closed)
        assertSame(closed, closed.add(1.0, 1.0, limits))
        assertSame(closed, closed.move(0, 1.0, 1.0))
        val loop = square().add(lat, lon, limits).close(limits).first
        assertEquals("a last corner on the first is left out", 4, loop.corners.size)
    }

    @Test
    fun f9TheArea() {
        val m2 = square().areaM2
        assertTrue("about 108 m by 111 m: $m2", m2 in 11_800.0..12_200.0)
        assertEquals("About 1.2 hectares", FenceShape.areaWords(m2))
        assertEquals("About 850 m²", FenceShape.areaWords(850.4))
        assertEquals(0.0, Drawing().add(lat, lon, limits).areaM2, 0.0)
    }

    @Test
    fun f10TheCapability() {
        val read = DrawnFence.limits(mapOf("min_area_m2" to 100.0, "max_area_m2" to "50000000", "max_points" to 500))
        assertEquals(FenceShape.Limits(100.0, 50_000_000.0, 500), read)
        assertNull(DrawnFence.limits(null))
        assertNull(DrawnFence.limits("true"))
        assertNull(DrawnFence.limits(mapOf("min_area_m2" to 100.0, "max_points" to 500)))
        assertNull(DrawnFence.limits(mapOf("min_area_m2" to 0, "max_area_m2" to 10, "max_points" to 500)))
        assertNull("largest below smallest", DrawnFence.limits(mapOf("min_area_m2" to 100, "max_area_m2" to 50, "max_points" to 500)))
        assertNull(DrawnFence.limits(mapOf("min_area_m2" to 100, "max_area_m2" to 500, "max_points" to 2)))
    }

    @Test
    fun f11TheSignedFence() {
        val corners = listOf(FenceShape.Corner(12.97, 77.59), FenceShape.Corner(12.97, 77.591), FenceShape.Corner(12.971, 77.591))
        val signed = DrawnFence.signed("admin@example.com", "SITE-A", "D-1", "Camp", corners, "2026-12-19 10:00:00")
        val json = String(java.util.Base64.getUrlDecoder().decode(signed), Charsets.UTF_8)
        assertEquals(
            "{\"user\":\"admin@example.com\",\"site\":\"SITE-A\",\"request_id\":\"D-1\",\"label\":\"Camp\",\"source\":\"drawn\"," +
                "\"points\":[[1,12.97,77.59],[2,12.97,77.591],[3,12.971,77.591]],\"drawn_at\":\"2026-12-19 10:00:00\"}",
            json,
        )
        assertFalse("no padding", '=' in signed)
        // One fingerprint for the fence and its approval (#225): today's fields, then the approval's.
        val approval = ZoneApproval("Camp", " Agreed on site ", 1_798_087_500_000, java.time.ZoneId.of("Asia/Kolkata"), 4)
        val both = String(java.util.Base64.getUrlDecoder().decode(DrawnFence.signed("admin@example.com", "SITE-A", "D-1", "Camp", corners, "2026-12-19 10:00:00", approval)), Charsets.UTF_8)
        assertEquals(json.dropLast(1) + ",\"reason\":\"Agreed on site\",\"signed_at\":\"2026-12-24T10:15:00+05:30\",\"clock_offset_s\":4}", both)
    }

    @Test
    fun f12TheArguments() {
        val corners = listOf(FenceShape.Corner(12.97, 77.59), FenceShape.Corner(12.97, 77.591))
        val args = DrawnFence.proposeArgs("SITE-A", "Camp", "D-1", corners, "S", "G", "")
        assertEquals(
            mapOf(
                "site" to "SITE-A", "label" to "Camp", "request_id" to "D-1",
                "points" to "[{\"latitude\":12.97,\"longitude\":77.59},{\"latitude\":12.97,\"longitude\":77.591}]", "signed" to "S", "signature" to "G",
            ),
            args,
        )
        assertEquals("Agreed on site", DrawnFence.proposeArgs("SITE-A", "Camp", "D-1", corners, "S", "G", "  Agreed on site ")["reason"])
    }

    @Test
    fun f13TheAnswer() {
        assertEquals(DrawnFence.Sent.Done("Saved. The zone waits for approval."), DrawnFence.afterPropose(Reply.Answer(200, fields = mapOf("ok" to "true", "status" to "Proposed"))))
        for (no in listOf("false", null)) assertEquals("$no", DrawnFence.Sent.Done("Saved. The zone waits for approval."), DrawnFence.afterPropose(Reply.Answer(200, fields = mapOf("ok" to "true", "status" to "Proposed", "may_decide" to no))))
        assertEquals("may approve it: where to do it", DrawnFence.Sent.Done(Zones.APPROVE_IT), DrawnFence.afterPropose(Reply.Answer(200, fields = mapOf("ok" to "true", "status" to "Proposed", "may_decide" to "true"))))
        assertEquals("in use: nothing left to approve", DrawnFence.Sent.Done("Saved. The zone is in use now."), DrawnFence.afterPropose(Reply.Answer(200, fields = mapOf("ok" to "true", "status" to "Approved", "may_decide" to "true"))))
        for (code in listOf("away_today", "key_suspended")) assertEquals(DrawnFence.Sent.Refused(Presence.refusal(code)!!), DrawnFence.afterPropose(Reply.Answer(401, fields = mapOf("ok" to "false", "code" to code))))
        assertEquals(DrawnFence.Sent.Done("Saved. The zone is in use now."), DrawnFence.afterPropose(Reply.Answer(200, fields = mapOf("ok" to "true", "status" to "Approved", "repeated" to "true"))))
        assertEquals(DrawnFence.Sent.Done(Zones.ANSWER_UNREADABLE), DrawnFence.afterPropose(Reply.Answer(200, fields = mapOf("ok" to "true"))))
        assertEquals(DrawnFence.Sent.Refused(FenceShape.CROSSES), DrawnFence.afterPropose(Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "boundary_crosses"))))
        assertEquals(DrawnFence.Sent.Refused(Zones.refusal("zone_label_taken")!!), DrawnFence.afterPropose(Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "zone_label_taken"))))
        // A drawn fence's refusals never speak of a walk.
        for (code in listOf("signature_needed", "signature_invalid", "signature_mismatch", "signature_unavailable", "token_cancelled", "token_used", "not_allowed", "point_invalid", "points_invalid", "request_id_mismatch", "request_id_needed", "token_invalid", "token_not_yours", "token_expired")) {
            assertFalse(code, DrawnFence.refusal(code).contains("walk"))
        }
        assertEquals(DrawnFence.Sent.Refused(DrawnFence.REFUSED), DrawnFence.afterPropose(Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "new_code"))))
        // The owner's agent's texts review (20 Dec 2026): A18, A19; token_used in fence words.
        assertEquals("This invitation has already been used. Ask the admin for a new one if more is needed.", DrawnFence.refusal("token_used"))
        assertEquals("The fence has more corners than a fence may have. Remove some corners.", DrawnFence.refusal("too_many_points"))
        assertEquals("This site is not known. Go back and open the site list again.", DrawnFence.refusal("site_unknown"))

        // P298's own codes have their own words, never the general refusal.
        for (code in listOf("point_invalid", "request_id_mismatch", "request_id_needed", "token_expired")) assertNotEquals(code, BoundaryWalk.REFUSED, DrawnFence.refusal(code))
    }

    private val touch = MapTouch(48f)
    private val here = FenceShape.Corner(12.9, 77.5)
    private val cross = Spot(360f, 600f)
    private val far = listOf(Spot(100f, 100f), Spot(600f, 900f))

    /** F23: the engine tells a tap late; the map may have moved, another finger may hold a corner by then. */
    @Test
    fun f23ALateTapMeansThePlaceWhereTheFingerCameDown() {
        assertFalse(touch.down(Spot(300f, 300f), here, true, far, null, cross))
        assertEquals(MapTouch.Act.Add(here), touch.tap())
        assertFalse("the map moves", touch.holds)
        // Before the word for that tap comes, the next finger takes a corner.
        assertTrue(touch.down(Spot(110f, 100f), FenceShape.Corner(1.0, 1.0), true, far, null, cross))
        assertEquals(MapTouch.Act.Add(here), touch.tap())
        touch.cancel()
        assertEquals("taken away by the phone", MapTouch.Act.Nothing, touch.up(flat = true, seen = true))
        assertFalse(touch.down(Spot(110f, 100f), here, false, far, null, cross))
        assertEquals("a tilted map turns flat first", MapTouch.Act.Flatten, touch.tap())
    }

    @Test
    fun f23ACornerIsDraggedOrPicked() {
        fun hold() = assertTrue(touch.down(Spot(610f, 890f), here, true, far, null, cross))
        hold()
        touch.move(Spot(612f, 892f))
        assertEquals("a shaking finger still taps", MapTouch.Act.Pick(1), touch.up(flat = true, seen = true))
        hold()
        touch.move(Spot(500f, 700f))
        assertEquals(MapTouch.Act.Drop(1), touch.up(flat = true, seen = true))
        assertEquals("once", MapTouch.Act.Nothing, touch.up(flat = true, seen = true))
        hold()
        touch.move(Spot(500f, 700f))
        assertEquals("tilted meanwhile", MapTouch.Act.Nothing, touch.up(flat = false, seen = true))
        hold()
        touch.move(Spot(500f, 1300f))
        assertEquals("let go under the dock or the credit", MapTouch.Act.Nothing, touch.up(flat = true, seen = false))
        val credit = Area(24f, 1100f, 560f, 1180f)
        assertTrue(Spot(100f, 1150f) in credit)
        assertFalse(Spot(600f, 1150f) in credit)
    }

    /** Where a person starts to move the map, no corner comes along; a tap there still picks it. */
    @Test
    fun f23TheCornerUnderTheCrossAndAPickedOneStayWhenTheMapIsMoved() {
        val added = far + Spot(370f, 610f)
        assertFalse("under the cross", touch.down(Spot(365f, 640f), here, true, added, null, cross))
        assertEquals(MapTouch.Act.Pick(2), touch.tap())
        assertFalse("one is picked", touch.down(Spot(100f, 100f), here, true, added, 2, cross))
        assertEquals(MapTouch.Act.Pick(0), touch.tap())
        touch.move(Spot(300f, 300f))
        assertEquals(MapTouch.Act.Nothing, touch.up(flat = true, seen = true))
        assertTrue("the others are dragged as before", touch.down(Spot(100f, 100f), here, true, added, null, cross))
    }

    /** Two fingers turn and zoom: a corner held by the first stays where it was, and nothing follows whichever is lifted first. */
    @Test
    fun f23ASecondFingerLetsTheCornerGo() {
        assertTrue(touch.down(Spot(100f, 100f), here, true, far, null, cross))
        touch.move(Spot(200f, 200f))
        assertTrue("the map does not know the first finger", touch.second())
        assertFalse("the map has both now", touch.holds)
        touch.move(Spot(300f, 300f))
        assertEquals(MapTouch.Act.Nothing, touch.up(flat = true, seen = true))
        assertEquals(MapTouch.Act.Nothing, touch.tap())
        assertFalse(touch.down(Spot(300f, 300f), here, true, far, null, cross))
        assertFalse("the map had it from the start", touch.second())
        assertEquals("not a corner where two fingers were", MapTouch.Act.Nothing, touch.tap())
        assertFalse(touch.down(Spot(300f, 300f), here, true, far, null, cross))
        assertEquals("one finger again", MapTouch.Act.Add(here), touch.tap())
    }

    /** On a turned map the screen's places are turned, the corners are not: tapped, dragged and measured the same. */
    @Test
    fun f23CornersAreRightOnATurnedMap() {
        val k = kotlin.math.cos(Math.toRadians(lat))
        val metres = 111_195.0
        for (turn in listOf(0.0, 37.0, 180.0, 300.0)) {
            val (c, s) = Math.toRadians(turn).let { kotlin.math.cos(it) to kotlin.math.sin(it) }
            // The map's middle on lat, lon under the cross; 2 px a metre; turned by [turn].
            fun spot(at: FenceShape.Corner): Spot {
                val (x, y) = (at.longitude - lon) * metres * k * 2 to (at.latitude - lat) * metres * 2
                return Spot((cross.x + x * c - y * s).toFloat(), (cross.y - (x * s + y * c)).toFloat())
            }
            fun place(at: Spot): FenceShape.Corner {
                val (u, v) = (at.x - cross.x).toDouble() to (cross.y - at.y).toDouble()
                return FenceShape.Corner(lat + (v * c - u * s) / 2 / metres, lon + (u * c + v * s) / 2 / metres / k)
            }
            val wanted = listOf(-100.0 to -100.0, 100.0 to -100.0, 100.0 to 100.0, -100.0 to 100.0).map { (x, y) -> FenceShape.Corner(lat + y / metres, lon + x / metres / k) }
            var drawing = Drawing()
            for (corner in wanted) {
                val finger = spot(corner)
                assertFalse(touch.down(finger, place(finger), true, drawing.corners.map(::spot), null, cross))
                val add = touch.tap() as MapTouch.Act.Add
                drawing = drawing.add(add.place.latitude, add.place.longitude, limits)
            }
            for ((want, got) in wanted.zip(drawing.corners)) {
                assertEquals("$turn", want.latitude, got.latitude, 2e-6)
                assertEquals("$turn", want.longitude, got.longitude, 2e-6)
            }
            assertEquals("$turn", 40_000.0, drawing.areaM2, 80.0)
            assertNull("$turn", drawing.close(limits).second)
            // The third corner dragged 50 m to the east.
            val to = spot(FenceShape.Corner(wanted[2].latitude, wanted[2].longitude + 50 / metres / k))
            assertTrue(touch.down(spot(wanted[2]), wanted[2], true, drawing.corners.map(::spot), null, cross))
            touch.move(to)
            val drop = touch.up(flat = true, seen = true) as MapTouch.Act.Drop
            val moved = place(to).let { drawing.move(drop.corner, it.latitude, it.longitude) }
            assertEquals("$turn", 45_000.0, moved.areaM2, 90.0)
        }
    }

    @Test
    fun f14ALostAnswerGoesAgain() {
        assertSame(DrawnFence.Sent.Again, DrawnFence.afterPropose(Reply.NoConnection("x", sent = true)))
        assertSame(DrawnFence.Sent.Again, DrawnFence.afterPropose(Reply.Answer(502)))
        assertSame(DrawnFence.Sent.Again, DrawnFence.afterPropose(Reply.Answer(409, fields = mapOf("code" to "busy"))))
        // The Opus review of fd78b039 (2): an unsafe connection and the server still on the first call keep the fence.
        assertSame(DrawnFence.Sent.Again, DrawnFence.afterPropose(Reply.Unsafe("the clock is wrong")))
        assertSame(DrawnFence.Sent.Again, DrawnFence.afterPropose(Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "in_progress"))))
        // The Opus review of 6e5997a0 (3): passing answers go again by themselves, never a refusal.
        for (passing in listOf(Reply.Answer(429), Reply.Answer(429, fields = mapOf("code" to "busy")), Reply.Answer(408), Reply.Answer(409), Reply.Answer(404))) {
            assertSame(passing.toString(), DrawnFence.Sent.Again, DrawnFence.afterPropose(passing))
        }
        assertTrue("Frappe's own 404 is a refusal", DrawnFence.afterPropose(Reply.Answer(404, fields = mapOf("ok" to "false"), frappe = true)) is DrawnFence.Sent.Refused)
    }

    @Test
    fun f15OnSiteConfirmation() {
        assertEquals(false to DrawnFence.DRAWN_UNCONFIRMED, DrawnFence.onSite("drawn", false))
        assertEquals(true to DrawnFence.DRAWN_CONFIRMED, DrawnFence.onSite("drawn", true))
        assertNull("the server does not say", DrawnFence.onSite("drawn", null))
        assertNull("walked", DrawnFence.onSite("walked", false))
        val row = mapOf(
            "name" to "FSZ-3", "zone_label" to "Yard", "shape" to "Polygon", "status" to "Approved", "points" to listOf(listOf(1, 2), listOf(3, 4), listOf(5, 6)),
            "proposed_by" to null, "proposed_on" to null, "decided_by" to null, "decided_on" to null, "source" to "drawn", "site_confirmed" to false, "needs_site_confirm" to false,
        )
        val fields = mapOf("site" to "SITE-A", "may_decide" to "true")
        val zone = Zones.site(fields, listOf(row))!!.zones.single()
        assertEquals(false to DrawnFence.DRAWN_UNCONFIRMED, zone.onSite)
        assertEquals("Drawn on the map, 3 corners", Zones.line(zone, LocalDateTime.of(2026, 12, 19, 10, 0)))
        // M3: with the server's area the approver reads how much it takes in.
        assertEquals("Drawn on the map, 3 corners, about 1.2 hectares", Zones.line(Zones.site(fields, listOf(row + ("area_m2" to 12000.0)))!!.zones.single(), LocalDateTime.of(2026, 12, 19, 10, 0)))
        assertNull("the server does not say", Zones.site(fields, listOf(row - "site_confirmed"))!!.zones.single().onSite)
        val p298 = row + mapOf("needs_site_confirm" to true, "counts" to false)
        assertEquals(false to DrawnFence.DRAWN_NOT_COUNTING, Zones.site(fields, listOf(p298))!!.zones.single().onSite)
        assertEquals(true to DrawnFence.DRAWN_CONFIRMED, Zones.site(fields, listOf(p298 + ("site_confirmed" to true)))!!.zones.single().onSite)
    }

    @Test
    fun f15aUnconfirmedDoesNotCountWhereTheServerSays() {
        assertEquals(false to DrawnFence.DRAWN_NOT_COUNTING, DrawnFence.onSite("drawn", false, notCounting = true))
        assertEquals(true to DrawnFence.DRAWN_CONFIRMED, DrawnFence.onSite("drawn", true, notCounting = true))
    }

    // The server's `map` as it sends it (site_map.site_map): bounds west, south, east, north.
    private val box = listOf(77.58, 12.96, 77.60, 12.98)
    private val mapFields: Map<String, Any?> = mapOf(
        "url" to "/api/method/x.site_map_file?site=SITE%20A&v=3", "version" to "3", "made_at" to "2026-12-01 06:00:00",
        "scene_date" to "2026-11-30", "size_bytes" to 4200000, "sha256" to "a".repeat(64), "credit" to null, "bounds" to box,
    )

    @Test
    fun f17TheSiteMap() {
        val map = DrawnFence.siteMap(mapFields)!!
        assertEquals("x.site_map_file", map.method)
        assertEquals(mapOf("site" to "SITE A", "v" to "3"), map.args)
        assertEquals(12.96, map.south, 0.0)
        assertEquals(77.58, map.west, 0.0)
        assertEquals(12.98, map.north, 0.0)
        assertEquals(77.60, map.east, 0.0)
        assertEquals(4_200_000L, map.sizeBytes)
        assertEquals(java.time.LocalDate.of(2026, 11, 30), map.photoDay)
        assertEquals("the map's day without a picture date", java.time.LocalDate.of(2026, 12, 1), DrawnFence.siteMap(mapFields - "scene_date")!!.photoDay)
        assertNull("not ready (`map` null)", DrawnFence.siteMap(null))
        assertNull("another host", DrawnFence.siteMap(mapFields + ("url" to "//elsewhere.example/a.pmtiles")))
        assertNull("not a server call", DrawnFence.siteMap(mapFields + ("url" to "/files/a.pmtiles")))
        assertNull("bounds turned round", DrawnFence.siteMap(mapFields + ("bounds" to listOf(77.60, 12.98, 77.58, 12.96))))
        assertNull("bounds as south, west, north, east (a longitude above 90 is no latitude)", DrawnFence.siteMap(mapFields + ("bounds" to listOf(-33.9, 151.1, -33.8, 151.3))))
        assertNull("no size", DrawnFence.siteMap(mapFields - "size_bytes"))
        assertNull("too big", DrawnFence.siteMap(mapFields + ("size_bytes" to DrawnFence.MAP_MAX_BYTES + 1)))
        assertNull("damaged sum", DrawnFence.siteMap(mapFields + ("sha256" to "xyz")))
        assertNull("damaged argument", DrawnFence.siteMap(mapFields + ("url" to "/api/method/x?site=%zz")))
    }

    @Test
    fun f18TheCredit() {
        assertEquals("Contains modified Copernicus Sentinel data 2026", DrawnFence.siteMap(mapFields)!!.credit)
        assertEquals("Contains modified Copernicus Sentinel data 2025, processed", DrawnFence.credit("Contains modified Copernicus Sentinel data 2025, processed", "2026"))
        assertEquals("Contains modified Copernicus Sentinel data", DrawnFence.credit(null, null))
    }

    /** On the map: one short line naming every source of the credit. The words are those tools/site_map/make_site_map.py writes. */
    @Test
    fun f18TheSentinelSentenceOfTheCreditOrTheWhole() {
        val sentence = "Contains modified Copernicus Sentinel data 2026"
        for (credit in listOf(sentence, "$sentence; Another source", "Another source; $sentence, processed")) assertEquals(sentence, DrawnFence.shortCredit(credit))
        for (other in listOf("Contains modified Copernicus Sentinel data", "Another picture", "")) assertEquals("shown whole", other, DrawnFence.shortCredit(other))
    }

    private val at = java.time.LocalDateTime.of(2026, 12, 24, 10, 0)

    @Test
    fun f20ThePhonesPlaceOnTheMap() {
        val map = DrawnFence.siteMap(mapFields)!!
        val middle = FenceShape.Corner((map.south + map.north) / 2, (map.west + map.east) / 2)
        fun fix(accuracy: Double, mock: Boolean = false, lat: Double = middle.latitude) = PlaceRead.Fix(lat, middle.longitude, accuracy, at, mock)
        assertEquals(fix(5.0), DrawnFence.here(fix(5.0)))
        for (none in listOf(null, PlaceRead.Missing(NoPlace.LOCATION_OFF), fix(5.0, mock = true), fix(100_000.0))) assertNull("$none", DrawnFence.here(none))
        assertNull(DrawnFence.hereLine(map, null, asked = false))
        assertEquals("Finding your location…", DrawnFence.hereLine(map, null, asked = true))
        for (asked in listOf(true, false)) {
            fun line(place: PlaceRead) = DrawnFence.hereLine(map, place, asked)
            assertNull(line(fix(5.0)))
            assertEquals("No location: the phone's location is switched off. It is read by itself once location is switched on.", line(PlaceRead.Missing(NoPlace.LOCATION_OFF)))
            assertEquals("No location: the app is not allowed to read it. Allow it for this app in the phone's settings.", line(PlaceRead.Missing(NoPlace.PERMISSION_REFUSED)))
            assertEquals("No location yet. Go outside or near a window, then try again.", line(PlaceRead.Missing(NoPlace.NO_FIX)))
            assertEquals("No location yet. Go outside or near a window, then try again.", line(fix(100_000.0)))
            assertEquals("Location not exact enough (about 80 m). Go outside or near a window.", line(fix(80.4)))
            assertEquals("This place comes from an app that makes up places, so it is not used.", line(fix(5.0, mock = true)))
        }
        for (why in NoPlace.entries) {
            val line = DrawnFence.hereLine(map, PlaceRead.Missing(why), asked = true, roughOnly = true)
            assertEquals("$why", why == NoPlace.PERMISSION_REFUSED, line == "The app may read only an approximate place. Allow the precise location for this app in the phone's settings.")
        }
        assertEquals("You are outside this map.", DrawnFence.hereLine(map, fix(5.0, lat = map.north + 1), asked = true))
        assertNull("said only when asked", DrawnFence.hereLine(map, fix(5.0, lat = map.north + 1), asked = false))
        // The ring around the dot: every corner at the accuracy's distance.
        for (c in FenceShape.circle(middle, 80.0)) assertEquals(80.0, Attendance.distanceM(middle.latitude, middle.longitude, c.latitude, c.longitude), 0.1)
    }

    @Test
    fun f21WhereTheMapOpens() {
        val map = DrawnFence.siteMap(mapFields)!!
        val middle = FenceShape.Corner((map.south + map.north) / 2, (map.west + map.east) / 2)
        val here = PlaceRead.Fix(map.south, map.west, 5.0, at)
        val saved = DrawnFence.SavedPoint(FenceShape.Corner(map.north, map.east), 150.0)
        val away = here.copy(latitude = map.south - 0.001)
        assertEquals(FenceShape.Corner(map.south, map.west), DrawnFence.opensAt(map, here, saved))
        assertEquals("outside the map", saved.at, DrawnFence.opensAt(map, away, saved))
        assertEquals("no place yet", saved.at, DrawnFence.opensAt(map, null, saved))
        assertEquals("a saved point outside the map too", middle, DrawnFence.opensAt(map, away, saved.copy(at = FenceShape.Corner(map.north + 1, map.east))))
        assertEquals("neither", middle, DrawnFence.opensAt(map, null, null))
    }

    @Test
    fun f22TheSitesSavedPoint() {
        fun row(name: String, latitude: Any?, longitude: Any?, radius: Any?) = mapOf("name" to name, "latitude" to latitude, "longitude" to longitude, "radius_m" to radius, "shifts" to emptyList<Any>())
        fun saved(vararg rows: Map<String, Any?>) = DrawnFence.saved(mapOf("check_in_sites" to rows.toList()), "SITE-A")
        val point = saved(row("SITE-B", 1.0, 2.0, 50), row("SITE-A", 10.5, 20.5, 150))!!
        assertEquals(DrawnFence.SavedPoint(FenceShape.Corner(10.5, 20.5), 150.0), point)
        assertEquals("The pin is the site's saved point. The dotted circle is its radius, 150 m.", DrawnFence.savedLine(point))
        assertNull("no radius", saved(row("SITE-A", 10.5, 20.5, 0))!!.radiusM)
        assertEquals("The pin is the site's saved point.", DrawnFence.savedLine(point.copy(radiusM = null)))
        assertNull("not a site the person checks in at", saved(row("SITE-B", 1.0, 2.0, 50)))
        assertNull("never set", saved(row("SITE-A", 0.0, 0.0, 0)))
        assertNull("no place", saved(row("SITE-A", null, 20.5, 150)))
        assertNull("not a place", saved(row("SITE-A", 95.0, 20.5, 150)))
        assertNull("nothing sent", DrawnFence.saved(emptyMap(), "SITE-A"))
    }

    @Test
    fun f19MarginAndConfirmLine() {
        val limits = DrawnFence.limits(mapOf("min_area_m2" to 100, "max_area_m2" to 500000, "max_points" to 50, "margin_m" to 40))!!
        assertEquals("Check-ins up to 40 m outside the line still count as inside.", DrawnFence.marginWords(limits))
        assertNull(DrawnFence.marginWords(FenceShape.DEFAULT_LIMITS))
        assertEquals("Drawn on the map. It counts for attendance only after it is approved and you or the project manager check in inside it once.", DrawnFence.CONFIRM_ON_SITE)
    }

    @Test
    fun f16AWalkedShapeHasTheSameChecks() {
        val walked = listOf(FenceShape.Corner(lat, lon), FenceShape.Corner(lat + 0.001, lon + 0.001), FenceShape.Corner(lat, lon + 0.001), FenceShape.Corner(lat + 0.001, lon))
        assertEquals(FenceShape.CROSSES, FenceShape.problem(walked, limits))
        assertNull(FenceShape.problem(square().corners, limits))
    }
}
