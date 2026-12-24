package com.example.erp.app

import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.Context
import android.graphics.PointF
import android.view.MotionEvent
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.erp.core.Drawing
import com.example.erp.core.FenceShape
import com.example.erp.core.Palette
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
import org.maplibre.android.style.sources.GeoJsonSource

/**
 * The fence map on MapLibre Native (b144; BSD-2, the OpenGL ES build): the site's own map file from the server (a
 * raster PMTiles file, opened from the page's plain copy, so the engine fetches nothing), and the fence drawn by our own
 * code in the designer's M2 styling (spec 13, section 1): the line cased in white (night: the dark page), a light fill,
 * the extra-room band with a dashed edge, a dashed red line while the shape has a problem, 32 dp corner discs (36 dp
 * outdoors) in 48 dp touch boxes, the picked corner ringed. A tap adds a corner; a corner dragged moves; a corner tapped
 * is picked (the page then offers "Delete corner N"). 52 dp zoom, tilt and "Where am I" buttons: no pinch with gloves.
 * Left out: corner numbers on the map (an offline map carries no font; the page counts them) and grey 3D buildings
 * (the server's file holds the picture only for now).
 */
internal object MapLibreFenceMap : FenceMap {
    /** MapLibre draws with OpenGL ES 3.0. */
    override fun ready(context: Context): Boolean =
        (context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager)?.deviceConfigurationInfo?.reqGlEsVersion?.let { it >= 0x30000 } == true

    private fun hex(rgb: Long) = "#" + (rgb or 0x1000000L).toString(16).takeLast(6)
    private fun rgba(rgb: Long, alpha: Double) = "rgba(${rgb shr 16 and 0xFF},${rgb shr 8 and 0xFF},${rgb and 0xFF},$alpha)"
    private fun dashes(vararg n: Double) = JSONArray().also { a -> n.forEach { a.put(it) } }
    private fun only(type: String) = JSONArray().put("==").put("\$type").put(type)
    private fun notPoint() = JSONArray().put("!=").put("\$type").put("Point")
    private fun flag(name: String, value: Boolean) = JSONArray().put(if (value) "==" else "!=").put(JSONArray().put("get").put(name)).put(true)
    private fun all(vararg f: JSONArray) = JSONArray().put("all").also { a -> f.forEach { a.put(it) } }
    private fun layer(id: String, type: String, source: String, paint: JSONObject, filter: JSONArray? = null) =
        JSONObject().put("id", id).put("type", type).put("source", source).put("paint", paint).also { if (filter != null) it.put("filter", filter) }

    /** The style: the site's picture, then the band, the fence and the corners in the colours of [look]. */
    private fun styleJson(file: java.io.File, look: Palette): String {
        val outdoor = look.name == "outdoor"
        val dark = look.name == "dark"
        val casing = hex(if (dark) look.ground else 0xFFFFFF)
        val line = if (outdoor) 4.0 else 3.0
        val layers = JSONArray()
            .put(layer("site", "raster", "site", JSONObject()))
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
            .put(layer("casing", "line", "fence", JSONObject().put("line-color", casing).put("line-width", line + if (outdoor) 5.0 else 4.0), notPoint()))
            .put(layer("line", "line", "fence", JSONObject().put("line-color", hex(look.accent)).put("line-width", line), all(notPoint(), flag("wrong", false))))
            .put(
                layer(
                    "line-wrong", "line", "fence",
                    JSONObject().put("line-color", hex(look.bad)).put("line-width", line).put("line-dasharray", dashes(8 / line, 6 / line)),
                    all(notPoint(), flag("wrong", true)),
                ),
            )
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
            .put("band", JSONObject().put("type", "geojson").put("data", empty()))
            .put("fence", JSONObject().put("type", "geojson").put("data", empty()))
        return JSONObject().put("version", 8).put("sources", sources).put("layers", layers).toString()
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

    private fun band(margin: List<FenceShape.Corner>): String =
        if (margin.size < 3) empty().toString() else JSONObject().put("type", "FeatureCollection").put("features", JSONArray().put(feature("Polygon", JSONArray().put(ring(margin))))).toString()

    // The corner touch box calls performClick on a tap; every corner action is also a 48 dp button on the page.
    @SuppressLint("ClickableViewAccessibility")
    @Composable
    override fun Show(
        modifier: Modifier, site: SiteMapGot.Ready, start: FenceShape.Corner?, drawing: Drawing, margin: List<FenceShape.Corner>, wrong: Boolean, picked: Int?,
        onTap: (Double, Double) -> Unit, onMove: (Int, Double, Double) -> Unit, onPick: (Int) -> Unit,
    ) {
        val context = LocalContext.current
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        val look = Look.Palette
        val view = remember {
            MapLibre.getInstance(context.applicationContext)
            MapView(context).apply { onCreate(null) }
        }
        var map by remember { mutableStateOf<MapLibreMap?>(null) }
        var style by remember { mutableStateOf<Style?>(null) }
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
                if (lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) view.onPause()
                if (lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) view.onStop()
                view.onDestroy()
            }
        }
        LaunchedEffect(view) {
            view.getMapAsync { m ->
                m.uiSettings.isLogoEnabled = false
                m.uiSettings.isAttributionEnabled = false // the page shows the picture's credit itself, always
                m.uiSettings.isRotateGesturesEnabled = false
                m.addOnMapClickListener { at -> tap(at.latitude, at.longitude); true }
                map = m
            }
            // A corner's touch box (48 dp across): dragged, the corner moves; tapped, it is picked. Elsewhere the map
            // pans and a tap adds a corner.
            val handle = 24 * view.resources.displayMetrics.density
            var held = -1
            var down: PointF? = null
            var dragged = false
            view.setOnTouchListener { v, e ->
                val m = map ?: return@setOnTouchListener false
                fun at(i: Int) = m.projection.toScreenLocation(LatLng(shown.corners[i].latitude, shown.corners[i].longitude))
                when (e.actionMasked) {
                    MotionEvent.ACTION_DOWN -> {
                        val here = PointF(e.x, e.y)
                        held = if (shown.closed) -1 else shown.corners.indices.minByOrNull { dist(at(it), here) }?.takeIf { dist(at(it), here) <= handle } ?: -1
                        down = here
                        dragged = false
                        held >= 0
                    }
                    MotionEvent.ACTION_MOVE -> {
                        if (held < 0) return@setOnTouchListener false
                        if (dist(down ?: PointF(e.x, e.y), PointF(e.x, e.y)) > handle / 3) dragged = true
                        true
                    }
                    MotionEvent.ACTION_UP -> {
                        if (held < 0) return@setOnTouchListener false
                        val i = held
                        held = -1
                        v.performClick()
                        if (dragged) m.projection.fromScreenLocation(PointF(e.x, e.y)).let { move(i, it.latitude, it.longitude) } else pick(i)
                        true
                    }
                    MotionEvent.ACTION_CANCEL -> (held >= 0).also { held = -1 }
                    else -> held >= 0
                }
            }
        }
        LaunchedEffect(map, site.file, look) {
            val m = map ?: return@LaunchedEffect
            val box = LatLngBounds.from(site.map.north, site.map.east, site.map.south, site.map.west)
            m.setLatLngBoundsForCameraTarget(box)
            if (style == null) {
                val inside = start?.takeIf { box.contains(LatLng(it.latitude, it.longitude)) }
                m.cameraPosition = CameraPosition.Builder().target(inside?.let { LatLng(it.latitude, it.longitude) } ?: box.center).zoom(16.0).tilt(0.0).build()
            }
            style = null
            m.setStyle(Style.Builder().fromJson(styleJson(site.file, look))) { style = it }
        }
        LaunchedEffect(style, drawing, margin, wrong, picked) {
            val s = style ?: return@LaunchedEffect
            s.getSourceAs<GeoJsonSource>("fence")?.setGeoJson(fence(drawing, wrong, picked))
            s.getSourceAs<GeoJsonSource>("band")?.setGeoJson(band(margin))
        }
        Box(modifier) {
            AndroidView({ view }, Modifier.matchParentSize())
            // M2: 52 dp glove buttons on solid panels, 12 dp from the right edge, 10 dp apart.
            Column(Modifier.align(Alignment.CenterEnd).padding(end = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                MapButton(R.drawable.ic_zoom_in, "Zoom in") { map?.animateCamera(CameraUpdateFactory.zoomIn()) }
                MapButton(R.drawable.ic_zoom_out, "Zoom out") { map?.animateCamera(CameraUpdateFactory.zoomOut()) }
                MapButton(R.drawable.ic_tilt_3d, "Tilt or flat") { map?.let { m -> m.animateCamera(CameraUpdateFactory.tiltTo(if (m.cameraPosition.tilt > 1) 0.0 else 45.0)) } }
                start?.let { here -> MapButton(R.drawable.ic_my_location, "Where am I") { map?.animateCamera(CameraUpdateFactory.newLatLng(LatLng(here.latitude, here.longitude))) } }
            }
        }
    }

    private fun dist(a: PointF, b: PointF) = kotlin.math.hypot((a.x - b.x).toDouble(), (a.y - b.y).toDouble()).toFloat()
}

/** One 52 dp map button (spec M2): a solid panel with a border, its icon, its words read out. */
@Composable
private fun MapButton(icon: Int, words: String, onClick: () -> Unit) {
    Surface(
        onClick = onClick, modifier = Modifier.size(52.dp), shape = RoundedCornerShape(14.dp), color = Look.Surface,
        border = BorderStroke(Look.LineWidth, Look.Line), contentColor = Look.Ink,
    ) {
        Box(contentAlignment = Alignment.Center) { Icon(painterResource(icon), contentDescription = words, modifier = Modifier.size(24.dp)) }
    }
}
