package com.example.erp.app

import android.provider.Settings
import android.view.MotionEvent
import android.view.View
import com.example.erp.core.FenceShape
import com.example.erp.core.Palettes
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** The map's own rules that need no map engine: which layers show, and that a corner changes on the flat view only. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class MapLibreFenceMapTest {
    @Test
    fun aTouchOnATiltedMapTurnsItFlatAndChangesNoCorner() {
        val done = mutableListOf<String>()
        for (tilt in listOf(0.0, 0.5, 1.0, 20.0, 45.0, 60.0)) MapLibreFenceMap.onFlat(tilt, { done += "flat first at $tilt" }) { done += "corner at $tilt" }
        assertEquals(listOf("corner at 0.0", "corner at 0.5", "flat first at 1.0", "flat first at 20.0", "flat first at 45.0", "flat first at 60.0"), done)
    }

    /** The engine never got the first finger while it held a corner; with the second it gets a DOWN at the first one's place. */
    @Test
    fun theMapGetsTheFirstFingerWithTheSecond() {
        val got = mutableListOf<List<Number>>()
        val view = object : View(RuntimeEnvironment.getApplication()) {
            override fun onTouchEvent(e: MotionEvent) = true.also { got += listOf(e.actionMasked, e.pointerCount, e.getPointerId(0), e.x, e.y, e.downTime) }
        }
        val fingers = arrayOf(0, 1).map { n -> MotionEvent.PointerProperties().apply { id = n; toolType = MotionEvent.TOOL_TYPE_FINGER } }.toTypedArray()
        val places = arrayOf(100f to 200f, 300f to 400f).map { (at, down) -> MotionEvent.PointerCoords().apply { x = at; y = down; pressure = 1f; size = 1f } }.toTypedArray()
        val second = MotionEvent.obtain(5L, 90L, MotionEvent.ACTION_POINTER_DOWN or (1 shl MotionEvent.ACTION_POINTER_INDEX_SHIFT), 2, fingers, places, 0, 0, 1f, 1f, 0, 0, 0, 0)
        MapLibreFenceMap.handOver(view, second)
        assertEquals(listOf(listOf<Number>(MotionEvent.ACTION_DOWN, 1, 0, 100f, 200f, 5L)), got)
    }

    @Test
    fun theNorthButtonIsNeededOnlyOnATurnedMap() {
        for (north in listOf(0f, 0.5f, 359.5f, 360f, -0.5f)) assertFalse("$north", MapLibreFenceMap.isTurned(north))
        for (turned in listOf(2f, 37f, 180f, 300f, 358f, -90f)) assertTrue("$turned", MapLibreFenceMap.isTurned(turned))
    }

    @Test
    fun buildingsArePlainOutlinesOnTheFlatMapAndBlocksOnlyWhenTilted() {
        fun on(photo: Boolean, flat: Boolean) = MapLibreFenceMap.layersOn(photo, if (flat) 0f else 1f).filterValues { it }.keys
        for (flat in listOf(true, false)) assertEquals("the photo alone", setOf("site"), on(photo = true, flat = flat))
        assertTrue(on(photo = false, flat = true).containsAll(listOf("ground", "road", "block-edge", "outlines")))
        assertFalse("no roof leans over the ground on the flat map", "blocks" in on(photo = false, flat = true))
        assertTrue("blocks" in on(photo = false, flat = false))
        assertFalse("outlines" in on(photo = false, flat = false))
        for (flat in listOf(true, false)) assertFalse("site" in on(photo = false, flat = flat))
    }

    /** Between 2D and 3D neither the outlines nor the blocks come or go in one step; the flat view stays the outlines alone. */
    @Test
    fun theOutlinesTurnIntoBlocksWithTheTilt() {
        for (tilt in listOf(0.0, 0.5, 1.0)) assertEquals("$tilt", 0f, MapLibreFenceMap.risen(tilt), 0f)
        for (tilt in listOf(15.0, 45.0, 60.0)) assertEquals("$tilt", 1f, MapLibreFenceMap.risen(tilt), 0f)
        assertEquals(0.5f, MapLibreFenceMap.risen(8.0), 0.001f)
        val between = MapLibreFenceMap.layersOn(photo = false, risen = 0.5f)
        for (layer in listOf("outlines", "blocks")) assertEquals(layer, true, between[layer])
        for (layer in listOf("outlines", "blocks")) assertEquals("$layer over the photo", false, MapLibreFenceMap.layersOn(photo = true, risen = 0.5f)[layer])
    }

    @Test
    fun theMapTurnsAtOnceWhenThePhoneRemovesAnimations() {
        val context = RuntimeEnvironment.getApplication()
        val done = mutableListOf<String>()
        for (scale in listOf(1f, 0.5f, 0f)) {
            Settings.Global.putFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, scale)
            MapLibreFenceMap.turn(context, jump = { done += "at once at $scale" }, glide = { done += "glides at $scale" })
        }
        assertEquals(listOf("glides at 1.0", "glides at 0.5", "at once at 0.0"), done)
    }

    /** What the source "mark" gets (tests/test_mobile_native.py holds that it gets the marked building's outline): its outer edge; none: nothing. */
    @Test
    fun theMarkedBuildingIsDrawnByItsOuterEdge() {
        fun features(corners: List<FenceShape.Corner>) = JSONObject(MapLibreFenceMap.shape(corners)).getJSONArray("features")
        assertEquals(0, features(emptyList()).length())
        val ring = features(listOf(FenceShape.Corner(20.0, 10.0), FenceShape.Corner(20.0, 10.1), FenceShape.Corner(20.1, 10.1))).getJSONObject(0).getJSONObject("geometry").getJSONArray("coordinates").getJSONArray(0)
        assertEquals("closed", 4, ring.length())
        assertEquals("longitude first", 10.1, ring.getJSONArray(1).getDouble(0), 0.0)
        assertEquals(20.0, ring.getJSONArray(1).getDouble(1), 0.0)
    }

    /** What is drawn comes after the blocks (so over them when tilted, seen on an emulator) and is never switched off. */
    @Test
    fun theFenceIsDrawnOverTheBlocksAndNeverSwitchedOff() {
        val fence = listOf("band", "band-casing", "band-edge", "area", "casing", "line", "line-wrong", "picked", "corner")
        for (look in Palettes.all) {
            val style = MapLibreFenceMap.styleJson(java.io.File("site.pmtiles"), look)
            // The engine refuses a filter that mixes the older "$type" form with expressions, and draws the layer nowhere: the fence's
            // own line, its problem line and the ring of a picked corner were missing on phones.
            assertFalse(look.name, "\$type" in style)
            val order = JSONObject(style).getJSONArray("layers").let { all -> (0 until all.length()).map { all.getJSONObject(it).getString("id") } }
            assertTrue("${look.name}: the marked building's edge over the buildings, under the fence", order.indexOf("mark") in order.indexOf("blocks")..order.indexOf("band"))
            fun paint(id: String) = JSONObject(style).getJSONArray("layers").getJSONObject(order.indexOf(id)).getJSONObject("paint")
            fun source(id: String) = JSONObject(style).getJSONArray("layers").getJSONObject(order.indexOf(id)).getString("source")
            assertEquals("only the tilted blocks are smaller", listOf("blocks-apart", "blocks", "blocks", "mark"), listOf("blocks", "outlines", "block-edge", "mark").map(::source))
            assertTrue("every layer has its source", JSONObject(style).getJSONObject("sources").has("blocks-apart"))
            fun wide(id: String) = paint(id).getDouble("line-width")
            if (look == Palettes.OUTDOOR) assertEquals("black outdoors", "#000000", paint("mark").getString("line-color"))
            assertTrue("${look.name}: twice as thick as any building's own edge (3, outdoors 4)", wide("mark") >= if (look == Palettes.OUTDOOR) 8.0 else 6.0)
            for (id in fence) assertTrue("${look.name}: $id", order.indexOf(id) > order.indexOf("blocks"))
        }
        for (photo in listOf(true, false)) for (flat in listOf(true, false)) assertTrue(MapLibreFenceMap.layersOn(photo, if (flat) 0f else 1f).keys.none { it in fence })
    }
}
