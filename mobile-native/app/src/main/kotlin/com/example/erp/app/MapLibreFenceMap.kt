package com.example.erp.app

import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PointF
import android.provider.Settings
import android.view.MotionEvent
import android.view.View
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas as Drawn
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.FlowColumn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.erp.core.Area
import com.example.erp.core.Building
import com.example.erp.core.Drawing
import com.example.erp.core.DrawnFence
import com.example.erp.core.FenceShape
import com.example.erp.core.MapLook
import com.example.erp.core.MapTouch
import com.example.erp.core.Palette
import com.example.erp.core.PlaceRead
import com.example.erp.core.Spot
import org.json.JSONArray
import org.json.JSONObject
import org.maplibre.android.MapLibre
import org.maplibre.android.camera.CameraPosition
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import org.maplibre.android.style.layers.Property
import org.maplibre.android.style.layers.PropertyFactory
import org.maplibre.android.style.sources.GeoJsonSource

/**
 * The fence map on MapLibre Native (b144; BSD-2, the OpenGL ES build): the site's own map file from the server (a
 * raster PMTiles file, opened from the page's plain copy, so the engine fetches nothing), or, sharp at every zoom, the
 * site's buildings from the same file as blocks on a plain ground, over its roads, water and green areas ([SiteShapes]); on it the fence drawn by our own
 * code in the designer's M2 styling (spec 13, section 1): the line cased in white (night: the dark page), a light fill,
 * the extra-room band with a dashed edge, a dashed red line while the shape has a problem, 32 dp corner discs (36 dp
 * outdoors) in 48 dp touch boxes, the picked corner ringed. A tap adds a corner; a corner dragged moves; a corner tapped
 * is picked and comes to the middle, under the page's cross (the page then offers "Delete corner N" and "Move"). Corners change on the flat view only: there a building is its plain
 * outline on the ground, tilted it is a block, and a touch on its roof would land metres behind it. 52 dp zoom, tilt and "Where am I" buttons: no pinch
 * with gloves. Two fingers turn the map; then a button turns it back to north. The phone's place is a small blue dot in a white disc with a blue rim, and a thin blue ring for how exact it is; the
 * site's saved point is a pin in a round card, its radius a circle of dots. The building at the cross has a thick edge (P379).
 * Left out: corner numbers and place names on the map (an offline map carries no font; the page counts the corners).
 */
internal object MapLibreFenceMap : FenceMap {
    /** MapLibre draws with OpenGL ES 3.0. */
    override fun ready(context: Context): Boolean =
        (context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager)?.deviceConfigurationInfo?.reqGlEsVersion?.let { it >= 0x30000 } == true

    private fun hex(rgb: Long) = "#" + (rgb or 0x1000000L).toString(16).takeLast(6)
    private fun rgba(rgb: Long, alpha: Double) = "rgba(${rgb shr 16 and 0xFF},${rgb shr 8 and 0xFF},${rgb and 0xFF},$alpha)"
    private fun dashes(vararg n: Double) = JSONArray().also { a -> n.forEach { a.put(it) } }
    // Expressions only: the engine drops a layer whose filter mixes them with the older "$type" form (the fence's own line, 24 Dec 2026).
    private fun only(type: String) = JSONArray().put("==").put(JSONArray().put("geometry-type")).put(type)
    private fun notPoint() = JSONArray().put("!=").put(JSONArray().put("geometry-type")).put("Point")
    private fun flag(name: String, value: Boolean) = JSONArray().put(if (value) "==" else "!=").put(JSONArray().put("get").put(name)).put(true)
    private fun all(vararg f: JSONArray) = JSONArray().put("all").also { a -> f.forEach { a.put(it) } }
    private fun layer(id: String, type: String, source: String, paint: JSONObject, filter: JSONArray? = null) =
        JSONObject().put("id", id).put("type", type).put("source", source).put("paint", paint).also { if (filter != null) it.put("filter", filter) }

    /** The layers of the drawn view, shown instead of the picture ("site"); the buildings themselves in [layersOn]. */
    private val drawn = setOf("ground", "green", "green-edge", "water", "water-edge", "road-edge", "road", "path", "block-edge")

    /** The layers to switch, and whether each is on: the picture; or the drawn view, its buildings plain, as blocks, or in between ([risen]). */
    internal fun layersOn(photo: Boolean, risen: Float): Map<String, Boolean> =
        drawn.associateWith { !photo } + mapOf("site" to photo, "outlines" to (!photo && risen < 1), "blocks" to (!photo && risen > 0))

    /** Under this tilt (degrees) the map counts as flat: a touch is then within a hand's width of where it shows. */
    private const val FLAT = 1.0
    internal fun isFlat(tilt: Double) = tilt < FLAT

    /** How far the plain outlines (0, the whole flat view) have turned into blocks (1): by the tilt alone, so also under two fingers. */
    internal fun risen(tilt: Double) = ((tilt - FLAT) / (15 - FLAT)).coerceIn(0.0, 1.0).toFloat()

    /** Between 2D and 3D the map glides ([glide]), or is there at once ([jump]) when the phone's own setting removes animations. */
    internal fun turn(context: Context, jump: () -> Unit, glide: () -> Unit) =
        if (Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f) jump() else glide()

    /** The page's button for the middle of the map: on the flat view it changes a corner ([change]); a tilted one turns flat instead. */
    internal fun onFlat(tilt: Double, flatten: () -> Unit, change: () -> Unit) = if (isFlat(tilt)) change() else flatten()

    /** A line's width that grows with the zoom: [far] at zoom 13 to [near] (a number, or one by the road's class) at [to]. */
    private fun growing(far: Any, near: Any, to: Int = 16, how: JSONArray = JSONArray().put("linear")) =
        JSONArray().put("interpolate").put(how).put(JSONArray().put("zoom")).put(13).put(far).put(to).put(near)

    /** A road's width on the ground, about 10 m for a major one and 5 m for the others, plus [edge] on both sides together. */
    private fun roadWidth(edge: Double): JSONArray {
        fun by(major: Double, minor: Double) = JSONArray().put("case").put(isRoad("major")).put(major + edge).put(minor + edge)
        return growing(by(1.5, 0.8), by(34.0, 17.0), to = 18, how = JSONArray().put("exponential").put(2))
    }

    /** One of the three [shades], by the number each building got from its own outline ([SiteShapes]): the same at every opening. */
    private fun shaded(shades: List<Long>): JSONArray {
        fun being(n: Int) = JSONArray().put("==").put(JSONArray().put("get").put("shade")).put(n)
        return JSONArray().put("case").put(being(0)).put(hex(shades[0])).put(being(2)).put(hex(shades[2])).put(hex(shades[1]))
    }

    /** Whether the north button is needed: turned by more than a degree. */
    internal fun isTurned(bearing: Float) = bearing.mod(360f) in 1f..359f

    /** A corner's drag kept the first finger from the map; with the second it gets it now, else two fingers would turn nothing. */
    internal fun handOver(view: View, e: MotionEvent) {
        val first = MotionEvent.obtain(e.downTime, e.eventTime, MotionEvent.ACTION_DOWN, e.getX(0), e.getY(0), e.metaState)
        view.onTouchEvent(first)
        first.recycle()
    }

    private fun isRoad(kind: String, yes: Boolean = true) = JSONArray().put(if (yes) "==" else "!=").put(JSONArray().put("get").put("class")).put(kind)

    /**
     * The style: the site's picture and the blocks (one of them shown, [show]), then the band, the fence and the corners
     * in the colours of [look]. The edge lies under the blocks, so a tilted block hides the edge behind it; the engine
     * draws every layer after the blocks on top of them. The sources of [given] are left out: they come with their shapes. Filled
     * later instead, the engine would call the still empty picture complete.
     */
    internal fun styleJson(file: java.io.File, look: Palette, given: Set<String> = emptySet()): String {
        val map = MapLook.of(look)
        val outdoor = look.name == "outdoor"
        val dark = look.name == "dark"
        val casing = hex(if (dark) look.ground else 0xFFFFFF)
        val line = if (outdoor) 4.0 else 3.0
        val mark = if (outdoor) 8.0 else 6.0
        val layers = JSONArray()
            .put(layer("site", "raster", "site", JSONObject()))
            .put(JSONObject().put("id", "ground").put("type", "background").put("paint", JSONObject().put("background-color", hex(map.ground))))
            .put(layer("green", "fill", "green", JSONObject().put("fill-color", hex(map.green))))
            .put(layer("green-edge", "line", "green", JSONObject().put("line-color", hex(map.greenEdge)).put("line-width", 1.0)))
            .put(layer("water", "fill", "water", JSONObject().put("fill-color", hex(map.water))))
            .put(layer("water-edge", "line", "water", JSONObject().put("line-color", hex(map.waterEdge)).put("line-width", 2.0)))
            .put(layer("road-edge", "line", "roads", JSONObject().put("line-color", hex(map.roadEdge)).put("line-width", roadWidth(2.0)), isRoad("path", false)))
            .put(layer("road", "line", "roads", JSONObject().put("line-color", hex(map.road)).put("line-width", roadWidth(0.0)), isRoad("path", false)))
            .put(layer("path", "line", "roads", JSONObject().put("line-color", hex(map.roadEdge)).put("line-width", 2.0).put("line-dasharray", dashes(3.0, 2.0)), isRoad("path")))
            .put(layer("block-edge", "line", "blocks", JSONObject().put("line-color", hex(map.blockEdge)).put("line-width", growing(0.5, if (outdoor) 4.0 else 3.0))))
            .put(layer("outlines", "fill", "blocks", JSONObject().put("fill-color", hex(map.block)).put("fill-opacity", map.blockAlpha).put("fill-opacity-transition", atOnce())))
            .put(
                layer(
                    "blocks", "fill-extrusion", "blocks-apart",
                    JSONObject().put("fill-extrusion-color", shaded(map.shades)).put("fill-extrusion-opacity", map.blockAlpha).put("fill-extrusion-opacity-transition", atOnce())
                        .put("fill-extrusion-height", JSONArray().put("get").put("height")),
                ),
            )
            .put(layer("mark-casing", "line", "mark", JSONObject().put("line-color", casing).put("line-width", mark + 4.0)))
            .put(layer("mark", "line", "mark", JSONObject().put("line-color", hex(look.text)).put("line-width", mark)))
            .put(layer("band", "fill", "band", JSONObject().put("fill-color", rgba(look.soft, if (outdoor) 0.52 else if (dark) 0.45 else 0.42))))
            .put(layer("band-casing", "line", "band", JSONObject().put("line-color", casing).put("line-width", if (outdoor) 5.0 else 4.0)))
            .put(
                layer(
                    "band-edge", "line", "band",
                    JSONObject().put("line-color", if (outdoor) "#000000" else if (dark) rgba(look.onVaultMuted, 0.8) else rgba(look.accent, 0.75))
                        .put("line-width", if (outdoor) 3.0 else 2.0).put("line-dasharray", if (outdoor) dashes(2.0, 2.0) else dashes(3.0, 3.0)),
                ),
            )
            .put(layer("area", "fill", "fence", JSONObject().put("fill-color", rgba(if (outdoor) look.soft else look.accent, if (outdoor) 0.26 else if (dark) 0.18 else 0.16)), only("Polygon")))
            .put(layer("saved-casing", "line", "saved", JSONObject().put("line-color", casing).put("line-width", 9.0).put("line-dasharray", dashes(0.0, 10.0 / 9)), only("Polygon")).put("layout", round()))
            .put(layer("saved-dots", "line", "saved", JSONObject().put("line-color", hex(look.text)).put("line-width", 5.0).put("line-dasharray", dashes(0.0, 2.0)), only("Polygon")).put("layout", round()))
            .put(layer("here-area", "fill", "here", JSONObject().put("fill-color", rgba(map.here, 0.12)), only("Polygon")))
            .put(layer("here-casing", "line", "here", JSONObject().put("line-color", casing).put("line-width", 4.0), only("Polygon")))
            .put(layer("here-ring", "line", "here", JSONObject().put("line-color", hex(map.here)).put("line-width", 2.0), only("Polygon")))
            .put(layer("casing", "line", "fence", JSONObject().put("line-color", casing).put("line-width", line + if (outdoor) 5.0 else 4.0), notPoint()))
            .put(layer("line", "line", "fence", JSONObject().put("line-color", hex(look.accent)).put("line-width", line), all(notPoint(), flag("wrong", false))))
            .put(
                layer(
                    "line-wrong", "line", "fence",
                    JSONObject().put("line-color", hex(look.bad)).put("line-width", line).put("line-dasharray", dashes(8 / line, 6 / line)),
                    all(notPoint(), flag("wrong", true)),
                ),
            )
            .put(layer("pin", "symbol", "saved", JSONObject(), only("Point")).put("layout", JSONObject().put("icon-image", "pin").put("icon-allow-overlap", true).put("icon-ignore-placement", true)))
            .put(
                layer(
                    "here-rim", "circle", "here",
                    JSONObject().put("circle-radius", 12.0).put("circle-color", casing).put("circle-stroke-color", hex(map.here)).put("circle-stroke-width", 2.0), only("Point"),
                ),
            )
            .put(layer("here-dot", "circle", "here", JSONObject().put("circle-radius", 7.0).put("circle-color", hex(map.here)), only("Point")))
            .put(
                layer(
                    "picked", "circle", "fence",
                    JSONObject().put("circle-radius", if (outdoor) 20.0 else 18.0).put("circle-color", hex(look.warnSoft))
                        .put("circle-stroke-color", hex(if (outdoor) 0x000000 else look.accent)).put("circle-stroke-width", 4.0),
                    all(only("Point"), flag("picked", true)),
                ),
            )
            .put(
                layer(
                    "corner", "circle", "fence",
                    JSONObject().put("circle-radius", if (outdoor) 15.0 else 13.0).put("circle-color", hex(look.accent)).put("circle-stroke-color", casing).put("circle-stroke-width", 3.0),
                    only("Point"),
                ),
            )
        val sources = JSONObject()
            .put("site", JSONObject().put("type", "raster").put("url", "pmtiles://file://" + file.absolutePath).put("tileSize", 256))
            .put("mark", JSONObject().put("type", "geojson").put("data", empty()))
            .put("band", JSONObject().put("type", "geojson").put("data", empty()))
            .put("saved", JSONObject().put("type", "geojson").put("data", empty()))
            .put("here", JSONObject().put("type", "geojson").put("data", empty()))
            .put("fence", JSONObject().put("type", "geojson").put("data", empty()))
        for (source in listOf("green", "water", "roads", "blocks", "blocks-apart") - given) sources.put(source, JSONObject().put("type", "geojson").put("data", empty()))
        return JSONObject().put("version", 8).put("light", light()).put("sources", sources).put("layers", layers).toString()
    }

    /** The file's own shapes by the source that draws them. */
    private fun given(site: SiteMapGot.Ready): Map<String, String> = site.shapes.let { all ->
        listOf("green" to all?.green, "water" to all?.water, "roads" to all?.roads, "blocks" to all?.buildings, "blocks-apart" to all?.blocks).mapNotNull { (source, shape) -> shape?.let { source to it } }.toMap()
    }

    /** One light from the south-west, high up, fixed to the ground: walls that face different ways differ, at every look at the map. */
    private fun light() = JSONObject().put("anchor", "map").put("color", "#ffffff").put("intensity", 0.5).put("position", JSONArray().put(1.15).put(210).put(30))

    /** The tilt itself moves these: the engine's own 0.3 s would trail behind it. */
    private fun atOnce() = JSONObject().put("duration", 0).put("delay", 0)

    private fun show(style: Style, layers: Map<String, Boolean>) {
        for ((id, on) in layers) style.getLayer(id)?.setProperties(PropertyFactory.visibility(if (on) Property.VISIBLE else Property.NONE))
    }

    private fun empty() = JSONObject().put("type", "FeatureCollection").put("features", JSONArray())

    private fun point(c: FenceShape.Corner) = JSONArray().put(c.longitude).put(c.latitude)

    private fun ring(corners: List<FenceShape.Corner>) = JSONArray().also { a -> (corners + corners.first()).forEach { a.put(point(it)) } }

    private fun feature(type: String, coordinates: Any, properties: JSONObject = JSONObject()) = JSONObject().put("type", "Feature").put("properties", properties)
        .put("geometry", JSONObject().put("type", type).put("coordinates", coordinates))

    /** The drawing as GeoJSON: the line (or the closed shape), marked wrong while it has a problem, and the corners. */
    private fun fence(drawing: Drawing, wrong: Boolean, picked: Int?): String {
        val features = JSONArray()
        val c = drawing.corners
        val marks = JSONObject().put("wrong", wrong)
        if (drawing.closed && c.size >= 3) features.put(feature("Polygon", JSONArray().put(ring(c)), marks))
        else if (c.size >= 2) features.put(feature("LineString", JSONArray().also { a -> c.forEach { a.put(point(it)) } }, marks))
        c.forEachIndexed { i, it -> features.put(feature("Point", point(it), JSONObject().put("picked", i == picked))) }
        return JSONObject().put("type", "FeatureCollection").put("features", features).toString()
    }

    /** One shape alone: the extra-room band, or the outer edge of the building at the cross. */
    internal fun shape(corners: List<FenceShape.Corner>): String =
        if (corners.size < 3) empty().toString() else JSONObject().put("type", "FeatureCollection").put("features", JSONArray().put(feature("Polygon", JSONArray().put(ring(corners))))).toString()

    private fun round() = JSONObject().put("line-cap", "round")

    /** The site's saved point as the map's picture "pin": the pin in a round card of 36 dp, in the look's own colours. */
    private fun pin(context: Context, look: Palette): Bitmap {
        val metrics = context.resources.displayMetrics
        fun px(dp: Int) = dp * metrics.density
        fun ink(rgb: Long) = (0xFF000000 or rgb).toInt()
        val bitmap = Bitmap.createBitmap(metrics, px(40).toInt(), px(40).toInt(), Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val middle = bitmap.width / 2f
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        canvas.drawCircle(middle, middle, px(18), paint.apply { color = ink(look.surface) })
        canvas.drawCircle(middle, middle, px(18), paint.apply { color = ink(look.text); style = Paint.Style.STROKE; strokeWidth = px(2) })
        ContextCompat.getDrawable(context, R.drawable.ic_site_pin)?.mutate()?.run {
            setTint(ink(look.text))
            val half = px(12)
            setBounds((middle - half).toInt(), (middle - half).toInt(), (middle + half).toInt(), (middle + half).toInt())
            draw(canvas)
        }
        return bitmap
    }

    /** A place and a circle of [metres] on the ground around it: the phone's with its accuracy, the site's with its radius. */
    private fun place(at: FenceShape.Corner?, metres: Double?): String {
        if (at == null) return empty().toString()
        val features = JSONArray().put(feature("Point", point(at)))
        if (metres != null && metres > 0) features.put(feature("Polygon", JSONArray().put(ring(FenceShape.circle(at, metres)))))
        return JSONObject().put("type", "FeatureCollection").put("features", features).toString()
    }

    // The corner touch box calls performClick on a tap; every corner action is also a 48 dp button on the page.
    @SuppressLint("ClickableViewAccessibility")
    @Composable
    override fun Show(
        modifier: Modifier, site: SiteMapGot.Ready, photo: Boolean, here: PlaceRead.Fix?, saved: DrawnFence.SavedPoint?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?, marked: Building?,
        middle: MapMiddle, onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit, onWhere: () -> Unit,
    ) {
        val context = LocalContext.current
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        val look = Look.Palette
        fun tilt(m: MapLibreMap, to: Double) = CameraUpdateFactory.tiltTo(to).let { turn(context, jump = { m.moveCamera(it) }, glide = { m.animateCamera(it) }) }
        val view = remember {
            MapLibre.getInstance(context.applicationContext)
            MapView(context).apply { onCreate(null) }
        }
        var map by remember { mutableStateOf<MapLibreMap?>(null) }
        var style by remember { mutableStateOf<Style?>(null) }
        var flat by remember { mutableStateOf(true) }
        var up by remember { mutableFloatStateOf(0f) }
        var bearing by remember { mutableFloatStateOf(middle.bearing.toFloat()) }
        val turned by remember { derivedStateOf { isTurned(bearing) } }
        var size by remember { mutableStateOf(IntSize.Zero) }
        // The person moved the map, drew on it, or it opened on the phone's place: it moves by itself no more.
        var settled by remember { mutableStateOf(false) }
        val phone = here?.let { FenceShape.Corner(it.latitude, it.longitude) }
        val onIt = DrawnFence.onMap(site.map, phone)
        val tap by rememberUpdatedState(onTap)
        val move by rememberUpdatedState(onMove)
        val pick by rememberUpdatedState(onPick)
        val shown by rememberUpdatedState(drawing)
        DisposableEffect(lifecycle, view) {
            val watch = LifecycleEventObserver { _, event ->
                when (event) {
                    Lifecycle.Event.ON_START -> view.onStart()
                    Lifecycle.Event.ON_RESUME -> view.onResume()
                    Lifecycle.Event.ON_PAUSE -> view.onPause()
                    Lifecycle.Event.ON_STOP -> view.onStop()
                    else -> Unit
                }
            }
            lifecycle.addObserver(watch)
            onDispose {
                lifecycle.removeObserver(watch)
                middle.gone()
                if (lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) view.onPause()
                if (lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) view.onStop()
                view.onDestroy()
            }
        }
        val ringed by rememberUpdatedState(picked)
        val touch = remember { MapTouch(24 * view.resources.displayMetrics.density) }
        fun act(m: MapLibreMap, what: MapTouch.Act, x: Float = 0f, y: Float = 0f) {
            if (!middle.drawn) return
            when (what) {
                MapTouch.Act.Nothing -> Unit
                MapTouch.Act.Flatten -> tilt(m, 0.0)
                is MapTouch.Act.Add -> tap(what.place.latitude, what.place.longitude)
                is MapTouch.Act.Pick -> pick(what.corner)
                is MapTouch.Act.Drop -> m.projection.fromScreenLocation(PointF(x, y)).let { move(what.corner, it.latitude, it.longitude) }
            }
        }
        // The camera's own target: the middle of the flat, open map, whatever its size.
        fun cross(m: MapLibreMap) {
            middle.cross = m.cameraPosition.target?.let { FenceShape.Corner(it.latitude, it.longitude) }
        }
        // The sources whose shapes are still being read; null: none handed over yet. [whole]: the last picture had everything.
        var waits by remember { mutableStateOf<Set<String>?>(null) }
        var whole by remember { mutableStateOf(false) }
        LaunchedEffect(view) {
            // Drawn completely once: a whole picture after all the file's shapes arrived in it (the engine reads them on the side).
            view.addOnSourceChangedListener { source ->
                waits?.takeIf { source in it }?.let {
                    waits = it - source
                    whole = false
                }
            }
            view.addOnDidFinishRenderingFrameListener { full, _, _ ->
                whole = full
                if (whole && waits?.isEmpty() == true) middle.drawn = true
            }
            view.getMapAsync { m ->
                if (view.isDestroyed) return@getMapAsync
                m.uiSettings.isLogoEnabled = false
                m.uiSettings.isAttributionEnabled = false // the page shows the picture's credit itself, always
                m.uiSettings.isRotateGesturesEnabled = true
                m.uiSettings.isCompassEnabled = false // the page has its own north button
                m.addOnCameraMoveListener {
                    flat = isFlat(m.cameraPosition.tilt)
                    up = risen(m.cameraPosition.tilt)
                    bearing = m.cameraPosition.bearing.toFloat()
                    middle.bearing = m.cameraPosition.bearing
                    cross(m)
                }
                m.addOnCameraIdleListener { cross(m) } // while it moves the engine tells the place of the frame before
                m.addOnCameraMoveStartedListener { why -> if (why == MapLibreMap.OnCameraMoveStartedListener.REASON_API_GESTURE) settled = true }
                m.addOnMapClickListener { _ ->
                    act(m, touch.tap())
                    true
                }
                middle.at = { use ->
                    settled = true
                    onFlat(m.cameraPosition.tilt, { tilt(m, 0.0) }) { m.projection.fromScreenLocation(PointF(view.width / 2f, view.height / 2f)).let { use(it.latitude, it.longitude) } }
                }
                middle.show = { corners ->
                    // Whole in the middle of the view, clear of the panels where the map is large enough. The room is the same on both
                    // sides and not kept by the camera, so the middle stays under the cross.
                    settled = true
                    val dp = view.resources.displayMetrics.density
                    val aside = minOf(88 * dp, view.width / 4f).toInt()
                    val above = minOf(maxOf(88 * dp, middle.covered + 28 * dp), view.height / 3f).toInt()
                    val box = LatLngBounds.Builder().includes(corners.map { LatLng(it.latitude, it.longitude) }).build()
                    val to = m.getCameraForLatLngBounds(box, intArrayOf(aside, above, aside, above), m.cameraPosition.bearing, 0.0)
                    if (to != null) to.target?.let { m.animateCamera(CameraUpdateFactory.newLatLngZoom(it, to.zoom)) }
                }
                map = m
            }
            // On the flat view, a corner's touch box (48 dp across): dragged, the corner moves; tapped, it is picked. Elsewhere the map
            // pans and a tap adds a corner. The rules are core [MapTouch]'s.
            view.setOnTouchListener { v, e ->
                val m = map ?: return@setOnTouchListener false
                val finger = Spot(e.x, e.y)
                when (e.actionMasked) {
                    MotionEvent.ACTION_DOWN -> {
                        settled = true
                        val corners = if (shown.closed) emptyList() else shown.corners.map { c -> m.projection.toScreenLocation(LatLng(c.latitude, c.longitude)).let { Spot(it.x, it.y) } }
                        val place = m.projection.fromScreenLocation(PointF(e.x, e.y)).let { FenceShape.Corner(it.latitude, it.longitude) }
                        touch.down(finger, place, isFlat(m.cameraPosition.tilt), corners, ringed, Spot(v.width / 2f, v.height / 2f))
                    }
                    MotionEvent.ACTION_MOVE -> touch.holds.also { touch.move(finger) }
                    MotionEvent.ACTION_UP -> {
                        if (!touch.holds) return@setOnTouchListener false
                        v.performClick()
                        val credit = middle.credit.let { Area(it.left, it.top, it.right, it.bottom) }
                        act(m, touch.up(isFlat(m.cameraPosition.tilt), finger in Area(0f, 0f, v.width.toFloat(), v.height.toFloat()) && finger !in credit), e.x, e.y)
                        true
                    }
                    MotionEvent.ACTION_POINTER_DOWN -> {
                        if (touch.second()) handOver(v, e)
                        false
                    }
                    MotionEvent.ACTION_CANCEL -> touch.holds.also { touch.cancel() }
                    else -> touch.holds
                }
            }
        }
        LaunchedEffect(map, site.file, look) {
            val m = map ?: return@LaunchedEffect
            val box = LatLngBounds.from(site.map.north, site.map.east, site.map.south, site.map.west)
            m.setLatLngBoundsForCameraTarget(box)
            if (style == null) {
                // On the last corner when there is a drawing already: the phone was turned, or a kept fence came back.
                val at = shown.corners.lastOrNull() ?: DrawnFence.opensAt(site.map, here, saved)
                m.cameraPosition = CameraPosition.Builder().target(LatLng(at.latitude, at.longitude)).zoom(16.0).tilt(0.0).bearing(middle.bearing).build()
                cross(m)
            }
            style = null
            m.setStyle(Style.Builder().fromJson(styleJson(site.file, look, given(site).keys)).withImage("pin", pin(context, look))) { style = it }
        }
        LaunchedEffect(style) {
            // Read by the engine off the main thread.
            val s = style ?: return@LaunchedEffect
            val shapes = given(site)
            waits = shapes.keys - "blocks-apart" // for the tilted view only: the first picture is flat
            for ((source, shape) in shapes) s.addSource(GeoJsonSource(source, shape))
            if (whole && shapes.isEmpty()) middle.drawn = true
        }
        LaunchedEffect(style, photo) {
            val s = style ?: return@LaunchedEffect
            val alpha = MapLook.of(look).blockAlpha.toFloat()
            // Read here, not by the page: it is not drawn again at every step of the move.
            snapshotFlow { up }.collect {
                if (!s.isFullyLoaded) return@collect // a new look is loading: touching the old style would stop the app
                s.getLayer("outlines")?.setProperties(PropertyFactory.fillOpacity(alpha * (1 - it)))
                s.getLayer("blocks")?.setProperties(PropertyFactory.fillExtrusionOpacity(alpha * it))
                show(s, layersOn(photo, it))
            }
        }
        LaunchedEffect(map, onIt) {
            // The first place found, when the map opened before it was known.
            val m = map
            if (m == null || !onIt || here == null || settled) return@LaunchedEffect
            settled = true
            if (shown.corners.isEmpty()) m.animateCamera(CameraUpdateFactory.newLatLng(LatLng(here.latitude, here.longitude)))
        }
        LaunchedEffect(map, picked) {
            val at = picked?.let { shown.corners.getOrNull(it) } ?: return@LaunchedEffect
            map?.animateCamera(CameraUpdateFactory.newLatLng(LatLng(at.latitude, at.longitude)))
        }
        LaunchedEffect(map, drawing.closed, size, if (drawing.closed) middle.covered else 0) {
            // The closed shape, whole, between the page's top row and the credit, also when the keyboard takes room. Back at the
            // drawing the room kept for that goes again: the middle of the map is under the cross.
            val m = map ?: return@LaunchedEffect
            val dp = view.resources.displayMetrics.density
            if (!drawing.closed) {
                if (m.cameraPosition.padding?.any { it != 0.0 } == true) m.moveCamera(CameraUpdateFactory.paddingTo(0.0, 0.0, 0.0, 0.0))
            } else {
                settled = true
                val top = 92 * dp
                val foot = middle.covered + 28 * dp
                if (size.height - top - foot < 48 * dp) return@LaunchedEffect // the keyboard is open: the shape comes back after it
                val shape = LatLngBounds.Builder().includes(drawing.corners.map { LatLng(it.latitude, it.longitude) }).build()
                m.animateCamera(CameraUpdateFactory.newLatLngBounds(shape, m.cameraPosition.bearing, m.cameraPosition.tilt, (32 * dp).toInt(), top.toInt(), (32 * dp).toInt(), foot.toInt()))
            }
        }
        LaunchedEffect(style, here) { style?.getSourceAs<GeoJsonSource>("here")?.setGeoJson(place(phone, here?.accuracyM)) }
        LaunchedEffect(style, saved) { style?.getSourceAs<GeoJsonSource>("saved")?.setGeoJson(place(saved?.at, saved?.radiusM)) }
        LaunchedEffect(style, drawing, margin, wrong, picked) {
            val s = style ?: return@LaunchedEffect
            s.getSourceAs<GeoJsonSource>("fence")?.setGeoJson(fence(drawing, wrong, picked))
            s.getSourceAs<GeoJsonSource>("band")?.setGeoJson(shape(margin))
        }
        LaunchedEffect(style, marked) { style?.getSourceAs<GeoJsonSource>("mark")?.setGeoJson(shape(marked?.outline.orEmpty())) }
        Box(modifier) {
            AndroidView({ view }, Modifier.matchParentSize().onSizeChanged { size = it })
            // None over a closed shape: it is shown whole, in what room the sheet leaves.
            if (!drawing.closed) MapButtons(
                with(LocalDensity.current) { size.height.toDp() }, flat, turned, { bearing },
                onIn = { settled = true; map?.animateCamera(CameraUpdateFactory.zoomIn()) },
                onOut = { settled = true; map?.animateCamera(CameraUpdateFactory.zoomOut()) },
                onTilt = { map?.let { m -> tilt(m, if (m.cameraPosition.tilt > 1) 0.0 else 45.0) } },
                onWhere = {
                    onWhere()
                    if (onIt && here != null) map?.animateCamera(CameraUpdateFactory.newLatLng(LatLng(here.latitude, here.longitude)))
                },
                onNorth = { settled = true; map?.animateCamera(CameraUpdateFactory.bearingTo(0.0)) },
            )
        }
    }

}

/** Under this height the five map buttons no longer stand in one column. */
private val FIVE = 376.dp

/** Under this height four do not. */
private val FOUR = 314.dp

/** Under this height five do not stand in two columns either. */
private val LOW = 252.dp

/** The strip at the right edge of a map this high that its buttons take, with 12 dp on each side: no panel of the page goes there. */
internal fun mapButtonsStrip(height: Dp): Dp = if (height >= FOUR) 76.dp else 138.dp

/** The same strip beside the site's name, right under the top row: there the north button may stand beside the others. */
internal fun mapNameStrip(height: Dp): Dp = if (height >= FIVE) 76.dp else 138.dp

/**
 * M2: 52 dp glove buttons on solid panels, 12 dp from the right edge, 10 dp apart, under the page's top row; on a low map in two
 * columns ([mapButtonsStrip]). The north button is there only while the map is [turned], and the others do not move for it: last in
 * the column, on a lower map beside its top, and on a very low one in the place of "3D".
 */
@Composable
internal fun BoxScope.MapButtons(height: Dp, flat: Boolean, turned: Boolean, bearing: () -> Float, onIn: () -> Unit, onOut: () -> Unit, onTilt: () -> Unit, onWhere: () -> Unit, onNorth: () -> Unit) {
    FlowColumn(Modifier.align(Alignment.CenterEnd).padding(top = 64.dp, end = 12.dp, bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        MapButton("Zoom in", R.drawable.ic_zoom_in, onClick = onIn)
        MapButton("Zoom out", R.drawable.ic_zoom_out, onClick = onOut)
        if (turned && height < LOW) NorthButton(bearing, onClick = onNorth) else MapButton("Tilt or flat", label = if (flat) "3D" else "2D", onClick = onTilt)
        MapButton("Where am I", R.drawable.ic_my_location, onClick = onWhere)
        if (height >= FIVE) Box(Modifier.size(52.dp)) { if (turned) NorthButton(bearing, onClick = onNorth) } else if (turned && height >= LOW && height < FOUR) NorthButton(bearing, onClick = onNorth)
    }
    if (turned && height >= FOUR && height < FIVE) NorthButton(bearing, Modifier.align(Alignment.TopEnd).padding(top = 64.dp, end = 74.dp), onNorth)
}

internal const val TO_NORTH = "Turn the map back to north"

/** The letter N, and around it the red tip that points north on the map as it is turned now, with a line at the south. */
@Composable
private fun NorthButton(bearing: () -> Float, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val tip = Look.Bad
    val tail = Look.Ink
    Box(modifier) {
        MapButton(TO_NORTH, label = "N", onClick = onClick)
        Drawn(Modifier.size(52.dp)) {
            rotate(-bearing()) {
                val x = center.x
                drawPath(Path().apply { moveTo(x, 3.dp.toPx()); lineTo(x + 7.dp.toPx(), 13.dp.toPx()); lineTo(x - 7.dp.toPx(), 13.dp.toPx()); close() }, tip)
                drawLine(tail, Offset(x, size.height - 4.dp.toPx()), Offset(x, size.height - 11.dp.toPx()), 3.dp.toPx())
            }
        }
    }
}

/** One 52 dp map button (spec M2): a solid panel with a border, its icon or its [label], its words read out. */
@Composable
internal fun MapButton(words: String, icon: Int? = null, shape: Shape = RoundedCornerShape(14.dp), label: String = "", onClick: () -> Unit) {
    Surface(
        onClick = onClick, modifier = Modifier.size(52.dp), shape = shape, color = Look.Surface,
        border = BorderStroke(Look.LineWidth, Look.Line), contentColor = Look.Ink,
    ) {
        Box(contentAlignment = Alignment.Center) {
            if (icon != null) Icon(painterResource(icon), contentDescription = words, modifier = Modifier.size(24.dp))
            else Text(label, Modifier.semantics { contentDescription = words }, style = MaterialTheme.typography.labelLarge)
        }
    }
}
